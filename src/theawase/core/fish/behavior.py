"""魚の行動決定層（物理層から分離）。

行動層の出力は文書 §4.2 のとおり「吸い込み開始の時刻」「保持時間」「事後動作（目標速度）」
「吐き出しの判断」に限り、物理状態は読むだけで書き換えない。実際の運動は物理層
（FishBody の推力限界・流体力・ハリス張力）が決めるので、行動層を差し替えても
ウキに出る動きの物理的な因果は保たれる。

吐き出しの規則（文書 §4.2）: 保持中はハザード率
    λ(t) = λ_0 + β_T max(0, T_t(t) − T_det)
で吐き出し判断が起き、上限 T_hold ~ LogNormal(ln T̃_h, σ_h) で必ず判断する。
判断から反応遅れ τ_r の後に吐出相（口を開いて逆流）へ移る。

既定の HeraBrain の状態遷移:
    CRUISE ─(匂い濃度 > 閾値)→ APPROACH ─(静止点に到達)→ INSPECT ─(品定め時間経過)→ STRIKE
    STRIKE ─(吸い込み完了: 捕捉)→ HOLD ─(ハザード or 上限時間 → 反応遅れ)→ SPIT → RETREAT → CRUISE
    STRIKE ─(捕捉失敗)→ RETREAT(短) → INSPECT（再吸い込み＝アタリ返しの素地）
    捕捉中にフッキング → FLEE
時間などの確率的なばらつきは、ワールドのシードから作った乱数生成器で再現可能にしている。
"""

from __future__ import annotations

import enum
import math
from dataclasses import dataclass
from typing import Protocol

import numpy as np

from theawase.core.params import BehaviorParams, HoldParams


@dataclass
class FishCommand:
    v_des: np.ndarray
    psi_des: float
    strike: bool = False
    spit: bool = False


@dataclass
class FishObservation:
    t: float
    pos: np.ndarray
    vel: np.ndarray
    psi: float
    mouth: np.ndarray
    target: np.ndarray | None  # 狙うエサの位置
    scent: float  # 口の位置での匂い濃度
    holding: bool  # エサを咥えているか
    held_tension: float  # 咥えたエサのハリス張力 [N]
    suction_busy: bool
    captured: bool  # 直近の吸い込みで捕捉したか
    hooked: bool
    home: np.ndarray


class FishBrain(Protocol):
    state_name: str

    def decide(self, obs: FishObservation, dt: float) -> FishCommand: ...


class HeraState(enum.Enum):
    CRUISE = "回遊"
    APPROACH = "接近"
    INSPECT = "品定め"
    STRIKE = "吸い込み"
    HOLD = "保持"
    SPIT = "吐き出し"
    RETREAT = "離脱"
    FLEE = "逃走"


class HoldStyle(enum.Enum):
    TSUN = "ツン"
    KUIAGE = "食い上げ"
    KESHIKOMI = "消し込み"


def _heading_to(v: np.ndarray, fallback: float) -> float:
    if math.hypot(v[0], v[1]) < 1e-6:
        return fallback
    return math.atan2(v[1], v[0])


class HeraBrain:
    def __init__(self, p: BehaviorParams, hold: HoldParams, rng: np.random.Generator):
        self.p = p
        self.hold = hold
        self.spit_decided_at: float | None = None
        self.rng = rng
        self.state = HeraState.CRUISE
        self.timer = 0.0
        self.duration = 0.0
        self.cooldown = 0.0
        self.style = HoldStyle.TSUN
        self.feel_timer = 0.0
        self.sway_phase = float(rng.uniform(0.0, 2.0 * math.pi))
        self.short_retreat = False
        self.strike_started = False

    @property
    def state_name(self) -> str:
        return self.state.value

    def _goto(self, state: HeraState, duration: float = 0.0) -> None:
        self.state = state
        self.timer = 0.0
        self.duration = duration

    def _inspect_time(self) -> float:
        p = self.p
        mean = p.inspect_time_mean * (1.0 + 2.0 * p.caution) / max(p.hunger, 0.05)
        return float(self.rng.exponential(mean)) + 0.2

    def force_state(self, state: HeraState, duration: float = 0.0) -> None:
        """テスト・シナリオ用に状態を強制する。"""
        self._goto(state, duration)

    def decide(self, obs: FishObservation, dt: float) -> FishCommand:
        p = self.p
        self.timer += dt
        self.cooldown = max(0.0, self.cooldown - dt)
        hold_pos = obs.pos.copy()
        psi = obs.psi

        if obs.hooked and self.state is not HeraState.FLEE:
            self._goto(HeraState.FLEE)

        st = self.state
        if st is HeraState.CRUISE:
            to_home = obs.home - obs.pos
            v = np.clip(to_home * 0.5, -0.03, 0.03)
            if (
                obs.target is not None
                and self.cooldown <= 0.0
                and obs.scent > p.scent_threshold * (1.0 + p.caution) / max(p.hunger, 0.05)
            ):
                self._goto(HeraState.APPROACH)
            return FishCommand(v, _heading_to(v, psi) if np.hypot(*v) > 0.01 else psi)

        if obs.target is None:
            self._goto(HeraState.CRUISE)
            return FishCommand(np.zeros(2), psi)

        to_bait = obs.target - obs.mouth
        dist = float(np.hypot(*to_bait))
        dir_b = to_bait / dist if dist > 1e-9 else np.array([math.cos(psi), math.sin(psi)])
        face = math.atan2(dir_b[1], dir_b[0])
        station = obs.target - dir_b * p.inspect_distance  # 口をここに置く

        if st is HeraState.APPROACH:
            err = station - obs.mouth
            v = err * 2.0
            sp = float(np.hypot(*v))
            if sp > p.approach_speed:
                v *= p.approach_speed / sp
            if float(np.hypot(*err)) < 0.01:
                self._goto(HeraState.INSPECT, self._inspect_time())
            return FishCommand(v, face)

        if st is HeraState.INSPECT:
            w = 2.0 * math.pi / p.inspect_sway_period
            sway = p.inspect_sway_amplitude * math.sin(w * self.timer + self.sway_phase)
            normal = np.array([-dir_b[1], dir_b[0]])
            target = station + sway * normal
            v = (target - obs.mouth) * 4.0
            if self.timer >= self.duration and not obs.suction_busy:
                self._goto(HeraState.STRIKE)
                self.strike_started = False
            return FishCommand(v, face)

        if st is HeraState.STRIKE:
            cmd = FishCommand(dir_b * p.strike_speed, face)
            if not self.strike_started:
                # 吸い込み範囲（口径の 1〜2 倍）まで寄ってから吸い込む
                if dist <= p.strike_distance or self.timer > 1.0:
                    cmd.strike = True
                    self.strike_started = True
                    self.timer = 0.0
                return cmd
            if obs.holding and not obs.suction_busy:
                h = self.hold
                self._goto(HeraState.HOLD, float(self.rng.lognormal(math.log(h.T_hold_median), h.T_hold_logsigma)))
                w = np.asarray(p.hold_style_weights, dtype=float)
                self.style = list(HoldStyle)[int(self.rng.choice(3, p=w / w.sum()))]
                self.spit_decided_at = None
                return FishCommand(np.zeros(2), psi)
            if not obs.holding and not obs.suction_busy and self.timer > 0.02:
                self.short_retreat = True
                self._goto(HeraState.RETREAT, 0.2)
            return cmd

        if st is HeraState.HOLD:
            if not obs.holding:  # すっぽ抜けなどで口から外れた
                self._goto(HeraState.RETREAT, p.retreat_time)
                return FishCommand(np.zeros(2), psi)
            if self.style is HoldStyle.TSUN:
                v = np.array([0.0, -p.hold_down_speed])
                psi_des = psi
            elif self.style is HoldStyle.KUIAGE:
                v = np.array([0.0, p.hold_up_speed])
                psi_des = psi
            else:
                v = np.array([math.cos(psi), 0.0]) * 0.3 * p.hold_dive_speed + np.array([0.0, -p.hold_dive_speed])
                psi_des = psi - 0.6
            h = self.hold
            if self.spit_decided_at is None:
                rate = h.lambda_0 + h.beta_T * max(0.0, obs.held_tension - h.tension_detect)
                if self.timer >= self.duration or (rate > 0.0 and self.rng.random() < 1.0 - math.exp(-rate * dt)):
                    self.spit_decided_at = self.timer
            elif self.timer - self.spit_decided_at >= h.reaction_latency:
                self._goto(HeraState.SPIT)
                return FishCommand(v, psi_des, spit=True)
            return FishCommand(v, psi_des)

        if st is HeraState.SPIT:
            if not obs.holding:
                self._goto(HeraState.RETREAT, p.retreat_time)
                return FishCommand(-dir_b * p.retreat_speed, psi)
            return FishCommand(np.zeros(2), psi, spit=not obs.suction_busy)

        if st is HeraState.RETREAT:
            v = -dir_b * p.retreat_speed
            if self.timer >= self.duration:
                if self.short_retreat:
                    self.short_retreat = False
                    self._goto(HeraState.INSPECT, 0.3 + self._inspect_time() * 0.3)
                else:
                    self.cooldown = p.cooldown_time
                    self._goto(HeraState.CRUISE)
            return FishCommand(v, psi)

        # FLEE: 掛かった魚は反転して逃げる（ファイトは扱わない）
        v = np.array([math.cos(psi), math.sin(psi)]) * 0.5
        return FishCommand(v, face + math.pi)
