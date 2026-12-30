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
    INSPECT 中はバラケ粒子の小吸引（サワリ）をポアソン過程で起こす。小吸引でエサが口に入れば HOLD へ
    HOLD の事後動作 m ∈ {stay, rise, dive, back} は活性と底釣りかどうかの softmax で選ぶ（文書 v0.2 §4.4）
    HOLD 中はハザードで飲み込み（swallow）。SPIT の後は確率で短く離れて再び INSPECT（再吸い込み）
    空振り等で alarm() → 警戒心が上がり離脱（ウワズリ。泳層の浮きは World が持ち越す）
    水温は活性 a と行動の速さだけに効く（feeding_temp_min 未満では寄らない）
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
    shake: bool = False  # 首振りで口の中のエサ・ハリを外す（吐き出しが一定時間うまくいかないとき）
    strike_scale: float = 1.0  # 吸い込みの強さ（1 = 本吸い込み、<1 = バラケ粒子の小吸引）
    track: bool = False  # 狙うエサの方へ水平にも向きを変える（魚の面を回す。寄り・品定め・吸い込みの間）
    swallow: bool = False  # 飲み込み（口内のエサとハリを口腔の奥へ運ぶ）
    strike_kind: str = "take"  # take（本吸い込み）/ nibble（バラケ粒子の小吸引）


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
    target_offset: float = 0.0  # 狙うエサの、魚の面からの横のずれ（≥ 0）[m]
    target_speed: float = 0.0  # 狙うエサの速さ [m/s]（誘いの検出に使う）
    groundbait: bool = False  # バラケの粒子系があるか
    nibble_particle: np.ndarray | None = None  # サワリで狙えるバラケ粒子の位置（品定め中、エサの近く）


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
    """取り込み後の事後動作 m（文書 v0.2 §4.4）。アタリの型ではなく魚体の目標速度の選び方。"""

    TSUN = "その場（stay）"  # その場で保持し、わずかに沈む
    KUIAGE = "上昇（rise）"  # 咥えて浮く（食い上げ）
    KESHIKOMI = "潜行（dive）"  # 頭を下げて潜る（消し込み）
    BACK = "後退（back）"  # 咥えて後ずさり


MOTIONS = (HoldStyle.TSUN, HoldStyle.KUIAGE, HoldStyle.KESHIKOMI, HoldStyle.BACK)


def motion_probabilities(prior, activity: float, bottom: bool, k_a: float, k_b: float, a_mean: float) -> np.ndarray:
    """P(m | a, I_b) = p0(m) exp(ℓ_m) / Σ p0 exp(ℓ)、ℓ_m = k_a(a − ā)[m∈{rise,dive}] + k_b I_b [m=rise]。"""
    p0 = np.asarray(prior, dtype=float)
    ell = np.zeros(4)
    ell[1] += k_a * (activity - a_mean)
    ell[2] += k_a * (activity - a_mean)
    if bottom:
        ell[1] += k_b
    w = p0 * np.exp(ell - ell.max())
    return w / w.sum()


def temperature_factor(water_temp: float, q10: float, t_ref: float) -> float:
    """行動の速さ・頻度の温度係数 Q10^((T − T_ref)/10)。極端な値は [0.2, 2] に制限する。"""
    return float(min(max(q10 ** ((water_temp - t_ref) / 10.0), 0.2), 2.0))


def limit_pitch(psi: float, facing: float, max_pitch: float) -> float:
    """向き（facing=+1 右 / -1 左）を保ったまま、体軸の仰角を ±max_pitch に制限した角度を返す。

    2D 鉛直面の体軸角 psi は「左右の向き」と「仰角」を兼ねるので、psi を自由に回すと
    向きを変えるたびに体が縦を通り、くるっと回転して見える。ここで仰角だけを取り出して制限する。
    """
    pitch = math.atan2(math.sin(psi), facing * math.cos(psi))
    pitch = min(max(pitch, -max_pitch), max_pitch)
    return math.atan2(math.sin(pitch), facing * math.cos(pitch))


def pitch_toward(v: np.ndarray, facing: float, max_pitch: float, fallback_pitch: float = 0.0) -> float:
    """速度 v に沿った仰角（後ずさりでも頭は前を向いたまま）を、向きを保って制限した体軸角。"""
    sp = math.hypot(v[0], v[1])
    pitch = math.atan2(v[1], abs(v[0]) + 0.02) if sp > 1e-4 else fallback_pitch
    pitch = min(max(pitch, -max_pitch), max_pitch)
    return math.atan2(math.sin(pitch), facing * math.cos(pitch))


class HeraBrain:
    def __init__(self, p: BehaviorParams, hold: HoldParams, rng: np.random.Generator,
                 water_temp: float = 20.0, caution_extra: float = 0.0):
        self.p = p
        self.water_temp = water_temp
        self.temp_factor = temperature_factor(water_temp, p.activity_q10, p.activity_temp_ref)
        self.feeding = water_temp >= p.feeding_temp_min
        self.caution_extra = caution_extra  # 前の投からの持ち越し（ウワズリ）
        self.alarms = 0  # この投で驚いた回数
        self.nibble_target: np.ndarray | None = None
        self.nibble_timer = 0.0
        self.psi_cmd: float | None = None  # 回頭の速さを制限した体軸角の指令
        self.lure_ready_at = -1.0  # 次に誘いへ反応できる時刻（同じ誘いで何度も反応しない）
        self.hold = hold
        self.spit_decided_at: float | None = None
        self.rng = rng
        self.state = HeraState.CRUISE
        self.timer = 0.0
        self.duration = 0.0
        self.cooldown = 0.0
        self.style = HoldStyle.TSUN
        self.rise_time = 0.0
        self.dive_end = math.inf  # 潜行をやめる時刻（保持の開始から）
        self.motion_t0 = 0.0  # 今の事後動作を始めた時刻（保持の開始から）
        self.hold_base = 0.0  # 保持時間の上限の基準値と、延ばす倍率
        self.hold_factor = 1.0
        self.turn_limit = math.inf  # この刻みの回頭の速さの上限（潜行で口の速さを抑える）
        self.feel_timer = 0.0
        self.sway_phase = float(rng.uniform(0.0, 2.0 * math.pi))
        self.short_retreat = False
        self.strike_started = False
        self.swallowed = False
        self.activity_override: float | None = None  # ゲーム画面の活性バーなど、外から活性 a を与えるとき
        self.hold_median_override: float | None = None  # ゲーム画面の咥えバーなど、外から T̃_h [s] を与えるとき
        self.take_scale = 1.0  # 次の本吸い込みの流速の比（ムズッなら muzu_scale）
        self.kizami = False  # この保持で、咥えたまま小刻みに頭を沈めるか（刻み）

    @property
    def state_name(self) -> str:
        return self.state.value

    def _goto(self, state: HeraState, duration: float = 0.0) -> None:
        self.state = state
        self.timer = 0.0
        self.duration = duration

    # -- 活性・警戒 --------------------------------------------------------------
    @property
    def caution(self) -> float:
        return min(self.p.caution + self.caution_extra, 1.0)

    @property
    def activity(self) -> float:
        """活性 a ∈ [0, 1] = 空腹度 × 水温係数（文書 v0.2 §4.4 の a）。外から与えられていればその値。"""
        if self.activity_override is not None:
            return min(max(self.activity_override, 0.0), 1.0)
        return min(max(self.p.hunger * self.temp_factor, 0.0), 1.0)

    @staticmethod
    def _capped(v: np.ndarray, limit: float) -> np.ndarray:
        sp = math.hypot(v[0], v[1])
        return v * (limit / sp) if sp > limit else v

    def _speed(self, v: float) -> float:
        """行動の速さを水温でスケールする（寒いと動きが小さい: 冬の「ムズッ」「カチッ」）。"""
        return v * min(max(self.temp_factor, 0.3), 1.5)

    def alarm(self) -> None:
        """空振り・すっぽ抜け・目の前でエサが跳ねた: 警戒心を上げ、離れる（ウワズリの素地）。"""
        self.alarms += 1
        self.caution_extra = min(self.caution_extra + self.p.miss_caution_gain, 1.0)
        self.startle()

    def startle(self) -> None:
        """その場を離れる（警戒は上げない）。魚が自分の動きでエサを外したときなど。"""
        if self.state in (HeraState.APPROACH, HeraState.INSPECT, HeraState.STRIKE, HeraState.RETREAT):
            self.short_retreat = False
            self.nibble_target = None
            self._goto(HeraState.RETREAT, self.p.retreat_time)

    def _inspect_time(self) -> float:
        p = self.p
        mean = p.inspect_time_mean * (1.0 + 2.0 * self.caution) / max(self.activity, 0.05)
        return float(self.rng.exponential(mean)) + 0.2

    def _extend_hold(self, factor: float) -> None:
        """保持時間の上限を基準の factor 倍に延ばす。理由が重なっても倍率は掛け合わせず、大きい方を使う。"""
        self.hold_factor = max(self.hold_factor, factor)
        self.duration = self.hold_base * self.hold_factor

    def _begin_dive(self, t: float) -> None:
        self.style = HoldStyle.KESHIKOMI
        self.motion_t0 = t
        self.dive_end = t + float(self.rng.exponential(self.p.dive_time))
        self._extend_hold(self.p.dive_hold_factor)  # 潜行は深く食い込んだ魚（保持が長い）

    def _begin_hold(self, psi: float, facing: float) -> FishCommand:
        """取り込み成功: 保持時間の上限と事後動作 m を決める。"""
        p, h = self.p, self.hold
        median = h.T_hold_median if self.hold_median_override is None else self.hold_median_override
        self._goto(HeraState.HOLD, float(self.rng.lognormal(math.log(median), h.T_hold_logsigma)))
        self.hold_base, self.hold_factor, self.motion_t0 = self.duration, 1.0, 0.0
        probs = motion_probabilities(p.hold_motion_prior, self.activity, p.bottom_fishing,
                                     p.motion_k_activity, p.motion_k_bottom, p.activity_mean)
        self.style = MOTIONS[int(self.rng.choice(4, p=probs))]
        # 刻み: その場で咥えたまま、頭を小刻みに沈めて口の中のエサを処理する（保持は長め）
        self.kizami = self.style is HoldStyle.TSUN and bool(self.rng.random() < p.kizami_prob)
        if self.kizami:
            self._extend_hold(p.kizami_hold_factor)
        if self.style is HoldStyle.KESHIKOMI:
            self._begin_dive(0.0)
        self.rise_time = float(self.rng.exponential(p.kuiage_rise_time))
        self.spit_decided_at = None
        self.nibble_target = None
        self.swallowed = False
        return FishCommand(np.zeros(2), limit_pitch(psi, facing, p.max_pitch_feed))

    def force_state(self, state: HeraState, duration: float = 0.0) -> None:
        """テスト・シナリオ用に状態を強制する。"""
        self._goto(state, duration)
        self.psi_cmd = None

    def decide(self, obs: FishObservation, dt: float) -> FishCommand:
        """状態遷移と指令。体軸角の指令は、逃走以外では回頭の速さ max_turn_rate で滑らかにする。

        ヘラブナはゆっくり姿勢を変える。指令角を段階的に変えると、口（重心から約 0.18 m 前）が
        首振りで 0.4 m/s 近くまで振られ、たるんだハリスが一気に張ってエサからハリが抜ける。
        """
        self.turn_limit = math.inf
        cmd = self._decide(obs, dt)
        cmd.track = (self.state in (HeraState.APPROACH, HeraState.INSPECT, HeraState.STRIKE)
                     and obs.target is not None and not obs.holding)
        if self.state is HeraState.FLEE or self.p.max_turn_rate <= 0.0:
            self.psi_cmd = cmd.psi_des
            return cmd
        if self.psi_cmd is None:
            self.psi_cmd = obs.psi
        err = math.atan2(math.sin(cmd.psi_des - self.psi_cmd), math.cos(cmd.psi_des - self.psi_cmd))
        step = min(self.p.max_turn_rate, self.turn_limit) * dt
        self.psi_cmd += min(max(err, -step), step)
        cmd.psi_des = self.psi_cmd
        return cmd

    def _decide(self, obs: FishObservation, dt: float) -> FishCommand:
        p = self.p
        self.timer += dt
        self.cooldown = max(0.0, self.cooldown - dt)
        psi = obs.psi
        facing = 1.0 if math.cos(psi) >= 0.0 else -1.0
        level = limit_pitch(psi, facing, p.max_pitch_cruise)

        if obs.hooked and self.state is not HeraState.FLEE:
            self._goto(HeraState.FLEE)

        st = self.state
        if st is HeraState.FLEE:
            # FLEE: 掛かった魚は頭を下げて前へ突っ込む（ファイトは扱わない）。
            # 2D 鉛直面で反転させると体が縦を通るので、向きは保つ
            dive = math.atan2(math.sin(-p.max_pitch_flee), facing * math.cos(p.max_pitch_flee))
            v = np.array([math.cos(dive), math.sin(dive)]) * 0.5
            return FishCommand(v, dive)

        if st is HeraState.CRUISE:
            to_home = obs.home - obs.pos
            v = np.clip(to_home * 0.5, -0.03, 0.03)
            if (
                obs.target is not None
                and self.feeding
                and self.cooldown <= 0.0
                and obs.scent > p.scent_threshold * (1.0 + self.caution) / max(self.activity, 0.05)
            ):
                self._goto(HeraState.APPROACH)
            return FishCommand(v, pitch_toward(v, facing, p.max_pitch_cruise))

        if obs.target is None and not obs.holding:
            self._goto(HeraState.CRUISE)
            return FishCommand(np.zeros(2), level)

        # 咥えている間は、残りのエサ（2 本バリのもう一方）を狙いにしない。狙いがなければ口の正面
        bait_pt = obs.target if obs.target is not None else obs.mouth + np.array([math.cos(psi), math.sin(psi)]) * 1e-3
        to_bait = bait_pt - obs.mouth
        dist = float(np.hypot(*to_bait))
        dir_b = to_bait / dist if dist > 1e-9 else np.array([math.cos(psi), math.sin(psi)])
        # エサへ頭を向けるが、向きは保ち仰角は制限する。エサは体軸の正面に来るように寄る
        face = limit_pitch(math.atan2(dir_b[1], dir_b[0]), facing, p.max_pitch_feed)
        e_face = np.array([math.cos(face), math.sin(face)])
        station = bait_pt - e_face * p.inspect_distance  # 口をここに置く

        if st is HeraState.APPROACH:
            err = station - obs.mouth
            v = err * 2.0
            sp = float(np.hypot(*v))
            v_max = self._speed(p.approach_speed)
            if sp > v_max:
                v *= v_max / sp
            if float(np.hypot(*err)) < 0.01 and obs.target_offset < 0.01:
                self._goto(HeraState.INSPECT, self._inspect_time())
            return FishCommand(v, face)

        if st is HeraState.INSPECT:
            if obs.holding:  # 小吸引でエサごと口に入った（サワリからそのまま食う）
                return self._begin_hold(psi, facing)
            w = 2.0 * math.pi / p.inspect_sway_period
            sway = p.inspect_sway_amplitude * math.sin(w * self.timer + self.sway_phase)
            normal = np.array([-e_face[1], e_face[0]])
            target = station + sway * normal
            strike_now = False
            if self.nibble_target is None and not obs.suction_busy and p.nibble_rate > 0.0:
                # バラケの粒子を小さく吸う（ポアソン過程）。粒子系があれば、エサの近くに実際にある粒子を狙う
                # （粒子がなければ吸わない）。粒子系がなければ、エサの手前側の周囲に粒子があると仮定する
                if (obs.groundbait and obs.nibble_particle is None):
                    pass
                elif self.rng.random() < 1.0 - math.exp(-p.nibble_rate * self.activity * dt):
                    if obs.groundbait:
                        self.nibble_target = np.array(obs.nibble_particle, float)
                    else:
                        ang = float(self.rng.uniform(-0.5 * math.pi, 0.5 * math.pi))
                        d_out = -e_face * math.cos(ang) + normal * math.sin(ang)
                        self.nibble_target = bait_pt + p.nibble_reach * d_out
                    self.nibble_timer = 0.0
            if self.nibble_target is not None:
                self.nibble_timer += dt
                target = self.nibble_target - e_face * (0.5 * p.strike_distance)
                if float(np.hypot(*(target - obs.mouth))) < 0.003 or self.nibble_timer > 0.6:
                    strike_now = not obs.suction_busy
                    self.nibble_target = None
            v = self._capped((target - obs.mouth) * 4.0, self._speed(p.approach_speed))
            err = float(np.hypot(*(station - obs.mouth)))
            if err > p.reapproach_distance and not obs.suction_busy and self.nibble_target is None:
                self._goto(HeraState.APPROACH)  # 狙いが離れた（バラケが落ちて食わせに替わったなど）: 寄り直す
                return FishCommand(v, face)
            # 誘い: エサがゆっくり動く（驚くほど速くはない）と、品定めを切り上げて一拍おいて吸い込む［経験則 E3］
            if obs.suction_busy:  # 自分の小吸引でエサが動いた直後は誘いと見なさない
                self.lure_ready_at = max(self.lure_ready_at, obs.t + 0.5)
            if (p.lure_speed_min < obs.target_speed < p.spook_speed and obs.t >= self.lure_ready_at):
                self.lure_ready_at = obs.t + 1.0
                if self.rng.random() < p.lure_response * self.activity:
                    self.duration = min(self.duration, self.timer + p.lure_delay)
            if self.timer >= self.duration and not obs.suction_busy and not strike_now:
                self._goto(HeraState.STRIKE)
                self.strike_started = False
                # 活性が低いほど弱くゆっくり吸い込む（ムズッ）
                muzu = self.rng.random() < p.muzu_prob * (1.0 - self.activity)
                self.take_scale = p.muzu_scale if muzu else 1.0
                self.nibble_target = None
            cmd = FishCommand(v, face)
            if strike_now:
                cmd.strike, cmd.strike_scale, cmd.strike_kind = True, p.nibble_intensity, "nibble"
            return cmd

        if st is HeraState.STRIKE:
            # 口裂の正面から寄る（体軸方向＋横ずれの補正）
            lateral = to_bait - (to_bait @ e_face) * e_face
            cmd = FishCommand(e_face * p.strike_speed + self._capped(lateral * 4.0, self._speed(p.approach_speed)), face)
            if not self.strike_started:
                # 吸い込み範囲（口径の 1〜2 倍）まで寄ってから吸い込む
                if math.hypot(dist, obs.target_offset) <= p.strike_distance or self.timer > 1.0:
                    cmd.strike, cmd.strike_scale = True, self.take_scale
                    self.strike_started = True
                    self.timer = 0.0
                return cmd
            if obs.holding:
                # 取り込んだら寄りを止める。吸い込み流が続くあいだも、もう一方のエサへ向かって突っ込まない
                # （以前は狙いが残りのエサに切り替わり、横ずれ補正で 0.3 m/s 超の突進になってウキを 5〜10 目盛り引き込んでいた）
                if not obs.suction_busy:
                    return self._begin_hold(psi, facing)
                return FishCommand(np.zeros(2), limit_pitch(psi, facing, p.max_pitch_feed))
            if not obs.holding and not obs.suction_busy and self.timer > 0.02:
                self.short_retreat = True
                self._goto(HeraState.RETREAT, 0.2)
            return cmd

        if st is HeraState.HOLD:
            if not obs.holding:  # すっぽ抜けなどで口から外れた
                self._goto(HeraState.RETREAT, p.retreat_time)
                return FishCommand(np.zeros(2), level)
            hold_psi = limit_pitch(psi, facing, p.max_pitch_feed)
            if self.style is HoldStyle.KESHIKOMI and self.timer >= self.dive_end:
                self.style = HoldStyle.TSUN  # 潜り終えたら、咥えたままその場に留まる
            ramp = min((self.timer - self.motion_t0) / p.motion_ramp_time, 1.0) if p.motion_ramp_time > 0.0 else 1.0
            if self.style is HoldStyle.TSUN and self.kizami:
                # 刻み: 周期 1/kizami_rate のうち kizami_duty の間だけ kizami_speed で沈み、残りは止まる
                on = (self.timer * p.kizami_rate) % 1.0 < p.kizami_duty
                v = np.array([0.0, -self._speed(p.kizami_speed) if on else 0.0])
                psi_des = hold_psi
            elif self.style is HoldStyle.TSUN:
                v = np.array([0.0, -self._speed(p.hold_down_speed)])
                psi_des = hold_psi
            elif self.style is HoldStyle.BACK:
                v = np.array([-facing * self._speed(p.hold_back_speed) * ramp, 0.0])
                psi_des = hold_psi
            elif self.style is HoldStyle.KUIAGE and self.timer < self.rise_time:
                v = np.array([0.0, self._speed(p.hold_up_speed) * ramp])
                psi_des = hold_psi
            elif self.style is HoldStyle.KUIAGE:
                # 上昇の後、確率 p_rd で反転して頭を下げて引き込む（食い上げ → 引き込み）。そうでなければその場で保持
                if self.rng.random() < p.p_rise_then_dive:
                    self._begin_dive(self.timer)
                else:
                    self.style = HoldStyle.TSUN
                v = np.zeros(2)
                psi_des = hold_psi
            else:
                vd = self._speed(p.hold_dive_speed) * ramp
                psi_des = math.atan2(math.sin(-p.max_pitch_feed), facing * math.cos(p.max_pitch_feed))  # 頭を下げて潜る
                # hold_dive_speed は口が沈む速さ。頭を下げる回転でも口（重心から腕の長さ arm だけ前）は沈むので、
                # 回転と並進の和がこの速さを超えないようにする（以前は回転の分 約 0.18 m/s が上乗せされていた）
                arm = max(float(np.hypot(*(obs.mouth - obs.pos))), 1e-3)
                turning = abs(math.atan2(math.sin(psi_des - psi), math.cos(psi_des - psi))) > 0.05
                self.turn_limit = 0.5 * vd / arm
                v_body = 0.5 * vd if turning else vd
                v = np.array([math.cos(psi), 0.0]) * 0.3 * v_body + np.array([0.0, -v_body])
            h = self.hold
            sw_rate = p.swallow_rate * (p.dive_swallow_factor if self.style is HoldStyle.KESHIKOMI else 1.0)
            swallow = (not self.swallowed and sw_rate > 0.0
                       and self.rng.random() < 1.0 - math.exp(-sw_rate * self.activity * dt))
            if swallow:
                self.swallowed = True
                self._extend_hold(p.swallow_hold_factor)
            if self.spit_decided_at is None:
                rate = h.lambda_0 + h.beta_T * max(0.0, obs.held_tension - h.tension_detect)
                if self.timer >= self.duration or (rate > 0.0 and self.rng.random() < 1.0 - math.exp(-rate * dt)):
                    self.spit_decided_at = self.timer
            elif self.timer - self.spit_decided_at >= h.reaction_latency:
                self._goto(HeraState.SPIT)
                return FishCommand(v, psi_des, spit=True)
            return FishCommand(v, psi_des, swallow=swallow)

        if st is HeraState.SPIT:
            if not obs.holding:
                # 吐いた後、同じエサをまた咥えに来ることがある（繰り返しのカラツン・アタリ返しの素地）
                if self.rng.random() < p.regrasp_prob * self.activity:
                    self.short_retreat = True
                    self._goto(HeraState.RETREAT, 0.25)
                else:
                    self._goto(HeraState.RETREAT, p.retreat_time)
                return FishCommand(-dir_b * p.retreat_speed, level)
            if self.timer >= p.spit_timeout:
                # 何度吐き出しても外れない（ハリが口唇に掛かっている等）: 首を振って外し、離れる
                self._goto(HeraState.RETREAT, p.retreat_time)
                return FishCommand(-dir_b * p.retreat_speed, level, shake=True)
            return FishCommand(np.zeros(2), limit_pitch(psi, facing, p.max_pitch_feed), spit=not obs.suction_busy)

        if st is HeraState.RETREAT:
            if obs.holding:  # 離れる途中で口にエサがある（驚いた直後の取り込みなど）: 吐き出す
                self._goto(HeraState.SPIT)
                return FishCommand(np.zeros(2), level, spit=not obs.suction_busy)
            v = -dir_b * p.retreat_speed
            if self.timer >= self.duration:
                if self.short_retreat:
                    self.short_retreat = False
                    self._goto(HeraState.INSPECT, 0.3 + self._inspect_time() * 0.3)
                else:
                    self.cooldown = p.cooldown_time
                    self._goto(HeraState.CRUISE)
            return FishCommand(v, level)
