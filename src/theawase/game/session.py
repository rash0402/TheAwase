"""ゲーム進行（描画非依存）: 1 投ごとのラウンド、アワセ検出、結果の判定。

結果は物理コアのイベント（hooked / slipped / tippet_break など）から決める。
ゲーム側に「正解タイミング」の窓は持たない。アワセの検出は竿の動きだけを見る。
"""

from __future__ import annotations

import collections
import enum
import math
from dataclasses import dataclass, field

from theawase.core.hooking import classify_awase
from theawase.core.params import CoreParams
from theawase.core.simulator import HandInput, Simulator
from theawase.core.world import FishMood, Snapshot, World


@dataclass
class SessionConfig:
    """ゲーム進行の設定（物理ではなく操作感の値）。"""

    trigger_rise: float = 0.06  # この角度 [rad] 以上を trigger_window 秒以内に立てたらアワセとみなす
    trigger_window: float = 0.35  # [s]
    trigger_rate: float = 0.4  # 立てている最中の角速度の下限 [rad/s]
    eval_time: float = 0.8  # アワセ開始から結果を確定するまでの物理時間 [s]
    reset_tolerance: float = 0.06  # 打ち返し後、竿がこの角度差 [rad] 以内に戻るまで入力を待つ
    angle_min_offset: float = -0.15  # 竿角の下限（既定角からの差）[rad]
    angle_max_offset: float = 1.0  # 竿角の上限（既定角からの差）[rad]
    activity: float = 0.5  # 魚の活性 a ∈ [0, 1] の初期値（ゲーム画面の活性バーで変えられる）
    activity_step: float = 0.1  # 活性バーの 1 回の操作での変化量


class Phase(enum.Enum):
    FISHING = "fishing"  # 待ち（ウキを見る）
    AWASE = "awase"  # 合わせた直後、物理の結果待ち
    RESULT = "result"  # 結果表示中（回収キーで打ち返し）


RESULT_TEXT = {
    "hooked": ("口掛かり！", "成功"),
    "foul": ("スレ掛かり", "口以外に掛かった"),
    "tippet_break": ("ハリス切れ", "合わせが強すぎた"),
    "line_break": ("道糸切れ", "合わせが強すぎた"),
    "shallow": ("浅掛かりで外れた", "ハリ先が刺さりきらなかった"),
    "slipped": ("すっぽ抜け", "エサごと抜けた・ハリが滑った"),
    "miss": ("空振り", "口の中にハリがなかった"),
    "self_hooked": ("向こう合わせ", "魚が自分で掛かった"),
}

CONTACT_TEXT = {"lip": "上下の唇", "wall": "口腔壁"}


@dataclass
class RoundResult:
    kind: str
    t_start: float
    title: str
    subtitle: str
    details: list[str] = field(default_factory=list)


class AwaseDetector:
    """竿の仰角の履歴から「合わせた」瞬間を検出する。"""

    def __init__(self, cfg: SessionConfig):
        self.cfg = cfg
        self.hist: collections.deque[tuple[float, float]] = collections.deque()

    def reset(self) -> None:
        self.hist.clear()

    def feed(self, t: float, angle: float) -> float | None:
        """角度を記録し、アワセを検出したらその開始時刻（竿を立て始めた時刻）を返す。"""
        c = self.cfg
        prev = self.hist[-1] if self.hist else None
        self.hist.append((t, angle))
        while self.hist and self.hist[0][0] < t - c.trigger_window:
            self.hist.popleft()
        if prev is None or t <= prev[0]:
            return None
        rate = (angle - prev[1]) / (t - prev[0])
        a_min = min(a for _, a in self.hist)
        if angle - a_min >= c.trigger_rise and rate >= c.trigger_rate:
            # 立て始め = 最小値付近にあった最後の時刻
            return max(tt for tt, a in self.hist if a <= a_min + 0.1 * c.trigger_rise)
        return None


class GameSession:
    """1 投ごとに World を作り直し、アワセの結果を集計する。"""

    def __init__(self, params: CoreParams | None = None, cfg: SessionConfig | None = None, seed: int | None = None):
        self.base_params = params or CoreParams()
        self.cfg = cfg or SessionConfig()
        self.seed = self.base_params.sim.seed if seed is None else seed
        self.round_no = 0
        self.score: collections.Counter[str] = collections.Counter()
        self.history: list[RoundResult] = []
        self.detector = AwaseDetector(self.cfg)
        self.mood = FishMood()  # 投をまたぐ魚の警戒・泳層の浮き（ウワズリ）
        self.activity = min(max(self.cfg.activity, 0.0), 1.0)  # 魚の活性（投をまたいで持ち越す）
        self._new_round()

    # ------------------------------------------------------------------
    def _new_round(self) -> None:
        p = self.base_params.override({"sim": {"seed": self.seed + self.round_no}})
        self.world = World(p, mood=self.mood)
        self.world.set_activity(self.activity)
        self.sim = Simulator(self.world)
        self.rest_angle = self.world.rod.hand_angle
        self.pivot = tuple(self.world.rod.pivot)
        self.phase = Phase.FISHING
        self.awase_t: float | None = None
        self.result: RoundResult | None = None
        self.result_t = 0.0
        self.detector.reset()
        self._state_log: collections.deque[tuple[float, str]] = collections.deque(maxlen=600)
        self.snapshot: Snapshot = self.world.snapshot()

    def set_activity(self, activity: float) -> float:
        """魚の活性を変える。今の投の魚にもすぐ効く（寄り・品定めの長さ・アタリの型の出方が変わる）。"""
        self.activity = round(min(max(activity, 0.0), 1.0), 3)
        self.world.set_activity(self.activity)
        return self.activity

    def recast(self) -> None:
        """回収して打ち返す（毎回新しいエサを付けて新しい 1 投）。"""
        # 空振り等で驚いた魚は次の投も警戒し、泳層が浮いたまま（ウワズリ）。投ごとに少しずつ戻る
        self.mood = self.world.mood_out().recovered(self.base_params.behavior.mood_recovery)
        self.round_no += 1
        self._new_round()

    @property
    def angle_limits(self) -> tuple[float, float]:
        return self.rest_angle + self.cfg.angle_min_offset, self.rest_angle + self.cfg.angle_max_offset

    def clamp_angle(self, a: float) -> float:
        lo, hi = self.angle_limits
        return min(max(a, lo), hi)

    # ------------------------------------------------------------------
    def update(self, frame_dt: float, angle: float) -> Snapshot:
        """描画 1 フレームぶん進める。angle は竿の仰角 [rad]（クランプ済みでなくてよい）。"""
        angle = self.clamp_angle(angle)
        snap = self.sim.advance(frame_dt, HandInput(self.pivot, angle))
        self.snapshot = snap
        w = self.world
        if w.fish:
            self._state_log.append((w.t, w.fish[0].state_name))

        if self.phase is Phase.FISHING:
            t0 = self.detector.feed(w.t, w.rod.hand_angle)
            if w.result in ("hooked", "foul"):
                # 合わせる前に掛かった（魚の反転などで刺さった）
                self._finish(RoundResult("self_hooked", w.t, *RESULT_TEXT["self_hooked"]))
            elif t0 is not None:
                self.phase = Phase.AWASE
                self.awase_t = t0
        elif self.phase is Phase.AWASE:
            kind_now = classify_awase(w.events, self.awase_t, self.cfg.eval_time)
            if w.t >= self.awase_t + self.cfg.eval_time or kind_now in ("hooked", "tippet_break") or w.result == "line_break":
                if w.result == "line_break":
                    kind_now = "line_break"
                self._finish(self._make_result(kind_now, self.awase_t))
        return snap

    def _finish(self, res: RoundResult) -> None:
        self.result = res
        self.result_t = self.world.t
        self.phase = Phase.RESULT
        self.score[res.kind] += 1
        self.history.append(res)

    # ------------------------------------------------------------------
    def _fish_state_at(self, t: float) -> str | None:
        st = None
        for tt, s in self._state_log:
            if tt > t:
                break
            st = s
        return st

    def _make_result(self, kind: str, t0: float) -> RoundResult:
        title, sub = RESULT_TEXT[kind]
        details: list[str] = []
        ev = self.world.events
        # 合わせ始めたとき、エサ（ハリ）は口の中にあったか
        held_since = None
        for e in ev:
            if e.t > t0:
                break
            if e.kind == "capture":
                held_since = e.t
            elif e.kind in ("expelled", "slipped", "shallow", "hooked", "tippet_break"):
                held_since = None
        if held_since is not None:
            details.append(f"エサを吸い込んでから {t0 - held_since:.2f} 秒後に合わせた")
        else:
            st = self._fish_state_at(t0)
            last_cap = max((e.t for e in ev if e.kind == "capture" and e.t <= t0), default=None)
            if last_cap is not None and t0 - last_cap < 3.0:
                details.append(f"エサはすでに口から出ていた（吸い込みから {t0 - last_cap:.2f} 秒）")
            elif st:
                details.append(f"合わせたとき魚は「{st}」中だった")
        hit = next((e for e in ev if e.kind == kind and e.t >= t0), None)
        if hit is not None:
            d = hit.detail
            if d.get("swallowed"):
                details.append("エサを飲み込まれていた（深掛かり）")
            if d.get("contact") in CONTACT_TEXT:
                details.append(f"掛かった位置: {CONTACT_TEXT[d['contact']]}")
            if "peak_tension" in d and d["peak_tension"] is not None:
                details.append(f"ハリスの最大張力: {d['peak_tension']:.2f} N")
        peak = max(t.peak_tension for t in self.world.harisu.values())
        if kind == "tippet_break":
            details.append(f"ハリスの強度 {self.world.params.line.tippet_break:.1f} N を超えた（最大 {peak:.1f} N）")
        return RoundResult(kind, t0, title, sub, details)

    # ------------------------------------------------------------------
    @property
    def attempts(self) -> int:
        return sum(v for k, v in self.score.items() if k != "self_hooked")

    @property
    def hits(self) -> int:
        return self.score["hooked"]

    def baits_left(self) -> int:
        return sum(1 for b in self.world.baits if b.has_bait and b.state.value == "free")

    def tip_speed(self) -> float:
        v = self.world.rod.tip_velocity()
        return math.hypot(v[0], v[1])
