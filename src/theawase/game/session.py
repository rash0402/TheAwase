"""ゲーム進行（描画非依存）: 1 投ごとのラウンド、アワセ検出、結果の判定。

結果は物理コアのイベント（hooked / slipped / tippet_break など）から決める。
ゲーム側に「正解タイミング」の窓は持たない。アワセの検出は竿の動きだけを見る。
"""

from __future__ import annotations

import collections
import enum
import logging
import math
from dataclasses import dataclass, field, replace

import numpy as np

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
    angle_min_offset: float = 0.0  # 竿角の下限（既定角からの差）[rad]。0 = 竿掛けに置いた高さより下げない（下げると穂先が水中深く潜り、道糸ごとウキを引き込む）
    angle_max_offset: float = 1.0  # 竿角の上限（既定角からの差）[rad]
    activity: float = 0.5  # 魚の活性 a ∈ [0, 1] の初期値（ゲーム画面の活性バーで変えられる）
    yaw_limit: float = 0.8  # 竿を左右に振れる角の上限（構えた向きからの差の絶対値）[rad]
    # 左右の振りを合わせに数えるのは、竿が構えの高さ付近（構えより sweep_rest_tolerance [rad] 以上は下げていない）にあり、
    # trigger_window 秒の中で sweep_drop_tolerance [rad] 以上下げている最中でないときだけ。
    # 手でマウスを下へ動かすと左右にもずれるので、それを横合わせと取らない
    sweep_rest_tolerance: float = 0.02
    sweep_drop_tolerance: float = 0.03
    # 横の振りだけでは合わせにしない。立てた量が trigger_rise に届き、かつ横に振り出した量のこの倍以上あるときだけ数える
    # （0.5 ≈ tan 27°: 水平から 27° より上向き、真上から 63° までの斜め合わせ）。横振りの軌跡が弧を描いて上に膨らんでも合わせにしない
    min_lift_ratio: float = 0.5
    activity_step: float = 0.1  # 活性バーの 1 回の操作での変化量
    # 吸い込みバーの範囲と 1 回の操作での変化量 [s]（吸い込みの始まりから口を閉じ終わるまで）。
    # 初期値はここに持たず、物理パラメータの suction.duration + suction.close_time（既定 0.20 s）を使う
    intake_time_min: float = 0.12
    intake_time_max: float = 0.30
    intake_time_step: float = 0.02
    # 咥えバーの範囲と 1 回の操作での変化量 [s]（咥えている時間の基準 hold.T_hold_median。初期値も物理パラメータの値、既定 0.5 s）
    hold_time_min: float = 0.25
    hold_time_max: float = 2.0
    hold_time_step: float = 0.25
    # 1 投に寄る魚の数は 1〜fish_count_max 尾から同じ確率で選ぶ。計算は数にほぼ比例して重くなるので、Mac 版（Python）の既定は 1 尾
    fish_count_max: float = 1
    # 魚ごとに大きさを変える（分布は物理パラメータの size、調査メモ §7.34）。Mac 版の画面の魚の絵の大きさは変わらない
    fish_size_varies: bool = False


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
    "sim_error": ("計算エラー", "この投は数えません"),
}
# すっぽ抜けの物理的な理由（world の slipped イベントの reason）
SLIP_TEXT = {
    "through": "ハリがどこにも当たらず口から抜けた",
    "lip_slide": "ハリ先が唇に立たず滑った",
    "opened": "口が開いてハリ先が外れた",
    "pulled_out": "エサごと口から引き抜いた",
}
RELEASE_KINDS = ("expelled", "slipped", "shallow", "hooked", "tippet_break")
log = logging.getLogger(__name__)

CONTACT_TEXT = {"lip": "上下の唇", "wall": "口腔壁"}
SITE_TEXT = {"upper": "上唇", "lower": "下唇", "corner": "口角", "wall": "口腔壁", "throat": "喉の奥（喉掛かり）"}


@dataclass
class RoundResult:
    kind: str
    t_start: float
    title: str
    subtitle: str
    details: list[str] = field(default_factory=list)
    awase_lift: float = 0.0  # 合わせで竿を立てた量 [rad]（開始から結果確定まで）
    awase_yaw: float = 0.0  # 合わせで竿を左右に振った量 [rad]（+ が釣り人から見て右）
    struck: bool = True  # 釣り人が竿を立てた結果か（合わせの回数に数える）


def direction_text(lift: float, yaw: float) -> str:
    """合わせの向きの言葉（真上・右斜め上・右など）。角度は鉛直から左右へ測る。"""
    if math.hypot(lift, yaw) < 1e-3:
        return "—"
    deg = math.degrees(math.atan2(yaw, max(lift, 0.0)))
    side = "右" if deg > 0 else "左"
    a = abs(deg)
    if a < 15.0:
        return "真上"
    if a < 70.0:
        return f"{side}斜め上（{a:.0f}°）"
    return f"{side}（横）"


def bearing_text(bearing: float) -> str:
    """寄ってきた方位の言葉。bearing は沖を 0、釣り人から見て右を正とする水平角 [rad]。"""
    words = ("沖", "右の沖", "右", "右の手前", "手前", "左の手前", "左", "左の沖")
    return words[int(math.floor(math.degrees(bearing) / 45.0 + 0.5)) % 8]


class AwaseDetector:
    """竿の角度の履歴（仰角 angle と左右の振り yaw の時系列）から「合わせた」瞬間を検出する。

    入力元（マウス・将来のスマートフォンの姿勢センサーなど）には依存しない。合わせとみなすのは
    竿を「立てる」動き（仰角が増える）と、構えた向きから「振り出す」動き（|yaw| が増える）だけで、
    竿を下げる・振った竿を戻す動きは数えない。両方を同時に行う斜め合わせは、二つの量を足して判定する。
    """

    def __init__(self, cfg: SessionConfig, rest_angle: float | None = None):
        self.cfg = cfg
        # 構えた仰角（竿掛け）。与えると、それより下での上げ下げ（下げた竿を構えに戻すなど）は数えない
        self.rest_angle = rest_angle
        self.hist: collections.deque[tuple[float, float, float]] = collections.deque()
        self._raw_hist: collections.deque[tuple[float, float]] = collections.deque()
        self._raw: float | None = None

    def reset(self) -> None:
        self.hist.clear()
        self._raw_hist.clear()
        self._raw = None

    def feed(self, t: float, angle: float, yaw: float = 0.0) -> float | None:
        """角度を記録し、アワセを検出したらその開始時刻（竿を動かし始めた時刻）を返す。

        yaw は構えた向きからの差 [rad]（符号は問わない）。
        """
        c = self.cfg
        prev = self.hist[-1] if self.hist else None
        self._raw = angle  # 構えより下も含めた仰角（下げている最中かを見る）
        self._raw_hist.append((t, angle))
        while self._raw_hist and self._raw_hist[0][0] < t - c.trigger_window:
            self._raw_hist.popleft()
        if self.rest_angle is not None:
            angle = max(angle, self.rest_angle)
        sweep = abs(yaw)
        self.hist.append((t, angle, sweep))
        while self.hist and self.hist[0][0] < t - c.trigger_window:
            self.hist.popleft()
        if prev is None or t <= prev[0]:
            return None
        dt = t - prev[0]
        # 立てる・振り出す向きの成分だけを足す（下げる・戻すは 0）
        # 竿を下げている最中・構えより下にあるときは、左右のずれを数えない（下げる手の動きに混じる横ずれ）
        a_raw = angle if self._raw is None else self._raw
        lowered = self.rest_angle is not None and a_raw < self.rest_angle - c.sweep_rest_tolerance
        dropping = max(a for _, a, _ in self.hist) - angle > c.sweep_drop_tolerance or \
            (len(self._raw_hist) > 1 and max(a for _, a in self._raw_hist) - a_raw > c.sweep_drop_tolerance)
        w_sweep = 0.0 if (lowered or dropping) else 1.0
        rate = max(angle - prev[1], 0.0) / dt + w_sweep * max(sweep - prev[2], 0.0) / dt
        # 窓の中で、それ以前の最も低い（振れの小さい）点から今までに立てた・振り出した量
        best, i_start = 0.0, None
        a_run, s_run = math.inf, math.inf
        for i, (_, a, sw) in enumerate(self.hist):
            if a + w_sweep * sw < a_run + w_sweep * s_run:
                a_run, s_run, i_start = a, sw, i
        lift_ok = False
        if i_start is not None:
            lift, swept = max(angle - a_run, 0.0), w_sweep * max(sweep - s_run, 0.0)
            best = lift + swept
            # 竿を立てる成分を伴わない横の振りは合わせにしない（斜め合わせは、横の振り出しの min_lift_ratio 倍以上
            # 立てていれば数える。既定 0.36 = tan 20°: 水平から 20° より上向きの振り）
            # 立てる量そのものも trigger_rise に届くこと（横の振りは向きを決めるだけで、合わせの引き金にはしない）。
            # 手首や肘を支点にマウスを横へ振ると軌跡が上に膨らむ弧になり、立てる量と横の量の和で引き金を引いていた
            lift_ok = lift >= c.trigger_rise and lift >= c.min_lift_ratio * swept
        if best >= c.trigger_rise and rate >= c.trigger_rate and lift_ok:
            # 動かし始め = 最低点付近にあった最後の時刻
            a0, s0 = self.hist[i_start][1], self.hist[i_start][2]
            return max(tt for tt, a, sw in self.hist
                       if max(a - a0, 0.0) + w_sweep * max(sw - s0, 0.0) <= 0.1 * c.trigger_rise)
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
        sp = self.base_params.suction
        self.intake_time = round(sp.duration + sp.close_time, 3)  # 吸い込みの時間 [s]（投をまたいで持ち越す）
        # バーの範囲。物理パラメータの値が範囲の外なら、その値まで広げる（黙って丸めない）
        self.intake_time_range = (min(self.cfg.intake_time_min, self.intake_time), max(self.cfg.intake_time_max, self.intake_time))
        if self.intake_time_range[0] <= sp.close_time:
            raise ValueError(f"session.intake_time_min は suction.close_time（{sp.close_time} s）より大きい値で書いてください（{self.cfg.intake_time_min!r}）")
        self.hold_time = self.base_params.hold.T_hold_median  # 咥えている時間の基準 [s]（投をまたいで持ち越す）
        self.hold_time_range = (min(self.cfg.hold_time_min, self.hold_time), max(self.cfg.hold_time_max, self.hold_time))
        self.fish_count_max = self.cfg.fish_count_max  # 1 投に寄る魚の数の上限（次の投から効く）
        self._new_round()

    # ------------------------------------------------------------------
    def _draw_fish(self, seed: int) -> list[float] | None:
        """この投に寄る魚の体長 [m]。数も大きさも変えない設定なら None（物理パラメータの fish.count 尾）。"""
        n_max, sz = max(int(self.fish_count_max), 1), self.base_params.size
        if n_max == 1 and not self.cfg.fish_size_varies:
            return None
        rng = np.random.default_rng([seed, 0x5C00])  # 物理・行動の乱数列とは別
        n = 1 + int(rng.random() * n_max)
        if not self.cfg.fish_size_varies:
            return [self.base_params.fish.length] * n
        return [min(max(float(rng.lognormal(math.log(sz.length_median), sz.length_logsigma)), sz.length_min), sz.length_max)
                for _ in range(n)]

    def _new_round(self) -> None:
        seed = self.seed + self.round_no
        p = self.base_params.override({"sim": {"seed": seed}})
        self.fish_lengths = self._draw_fish(seed)
        self.world = World(p, mood=self.mood, lengths=self.fish_lengths)
        self.world.set_activity(self.activity)
        self.world.set_intake_time(self.intake_time)
        self.world.set_hold_median(self.hold_time)
        self.sim = Simulator(self.world)
        self.rest_angle = self.world.rod.hand_angle
        self.rest_yaw = self.world.rod.hand_yaw
        self.pivot = tuple(self.world.rod.pivot)
        self.yaw = 0.0  # 構えた向きからの左右の振り [rad]（+ が釣り人から見て右）
        self._hand_log: collections.deque[tuple[float, float, float]] = collections.deque(maxlen=2000)
        self.phase = Phase.FISHING
        self.awase_t: float | None = None
        self.result: RoundResult | None = None
        self.result_t = 0.0
        self._sim_failed = False
        self.detector.reset()
        self.detector.rest_angle = self.rest_angle
        self._state_log: collections.deque[tuple[float, str]] = collections.deque(maxlen=600)
        self.snapshot: Snapshot = self.world.snapshot()

    def set_activity(self, activity: float) -> float:
        """魚の活性を変える。今の投の魚にもすぐ効く（寄り・品定めの長さ・アタリの型の出方が変わる）。"""
        self.activity = round(min(max(activity, 0.0), 1.0), 3)
        self.world.set_activity(self.activity)
        return self.activity

    def set_intake_time(self, seconds: float) -> float:
        """吸い込みの時間 [s] を変える。今の投の魚にも、次の吸い込みから効く。"""
        lo, hi = self.intake_time_range
        self.intake_time = round(min(max(seconds, lo), hi), 3)
        self.world.set_intake_time(self.intake_time)
        return self.intake_time

    def set_hold_time(self, seconds: float) -> float:
        """咥えている時間の基準 [s] を変える。今の投の魚にも、次に咥えたときから効く。"""
        lo, hi = self.hold_time_range
        self.hold_time = round(min(max(seconds, lo), hi), 3)
        self.world.set_hold_median(self.hold_time)
        return self.hold_time

    def set_fish_count_max(self, n: float) -> float:
        """1 投に寄る魚の数の上限を変える。次の投から効く。"""
        self.fish_count_max = float(min(max(round(n), 1), 5))
        return self.fish_count_max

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
    def update(self, frame_dt: float, angle: float, yaw: float = 0.0) -> Snapshot:
        """描画 1 フレームぶん進める。入力は竿の角度の時系列で、入力元（マウス・姿勢センサー等）は問わない。

        angle は竿の仰角 [rad]（クランプ済みでなくてよい）。yaw は構えた向きからの左右の振り [rad]
        （+ が釣り人から見て右）。両方を同時に動かすと斜め合わせになる。
        """
        raw_angle = angle
        angle = self.clamp_angle(angle)
        # 手が振ろうとした左右の量（判定に渡す。手首の弧で上に膨らむ横振りを合わせと取らないため）
        hand_yaw = min(max(yaw, -self.cfg.yaw_limit), self.cfg.yaw_limit)
        # 竿は竿掛けから立てた分だけ左右へ傾けられる（|yaw| ≤ 立てた量 / min_lift_ratio）。
        # 横の振りは合わせの向きを決めるだけで、竿を立てずに竿先を横へ動かすことはない。
        # 竿を立てずに手を横へ（下げながら・下げた位置で）動かしても竿は竿掛けに載ったままで、仕掛けは引かれない
        # （以前は真横の振りで竿先が大きく横へ動き、合わせに数えなくても道糸がウキを約 40 cm 沈めていた）
        yaw_cap = self.cfg.yaw_limit
        if self.cfg.min_lift_ratio > 0.0:
            yaw_cap = min(yaw_cap, max(angle - self.angle_limits[0], 0.0) / self.cfg.min_lift_ratio)
        yaw = min(max(hand_yaw, -yaw_cap), yaw_cap)
        self.yaw = yaw
        if self.landed:
            # 口掛かりの後は取り込みの演出だけ（ファイトはない）。物理は掛かった瞬間で止め、表示の時計だけ進める
            # （止めないと、竿を立てたままの手元で魚に引かれてハリスが切れ、軽くなったウキが浮き上がる）
            self.snapshot = replace(self.snapshot, t=self.snapshot.t + frame_dt)
            return self.snapshot
        w = self.world
        if self._sim_failed:
            return self.snapshot
        try:
            snap = self.sim.advance(frame_dt, HandInput(self.pivot, angle, self.rest_yaw + yaw))
        except (FloatingPointError, np.linalg.LinAlgError) as exc:
            # 物理が発散した投だけを捨てて続ける（画面ごと落として釣果を失わない）。再現できるようシードと時刻を残す
            log.error("物理計算が失敗しました（シード %d, 時刻 %.3f s）: %s", w.params.sim.seed, w.t, exc)
            self._sim_failed = True
            if self.phase is not Phase.RESULT:
                self._finish(RoundResult("sim_error", w.t, *RESULT_TEXT["sim_error"], struck=False))
            return self.snapshot
        self.snapshot = snap
        if w.fish:
            self._state_log.append((w.t, self._nearest_fish().state_name))
        self._hand_log.append((w.t, w.rod.hand_angle, w.rod.hand_yaw - self.rest_yaw))

        if self.phase is Phase.FISHING:
            # 竿は竿掛けの高さで止まるが、判定には下げようとした手の動きを渡す（下げる手に混じる横ずれを数えないため）
            a_feed = raw_angle if raw_angle < self.angle_limits[0] else w.rod.hand_angle
            # 左右も、竿が実際に傾いた量ではなく手が振ろうとした量を渡す（竿は立てた分しか傾かないので、
            # 竿の量では「横の振りに比べて立てた量が十分か」を見分けられない）
            t0 = self.detector.feed(w.t, a_feed, hand_yaw)
            early = self._result_without_awase()
            if early is not None:
                self._finish(early)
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

    def _result_without_awase(self) -> RoundResult | None:
        """合わせを検出しないうちに結果が出たとき（ゆっくり立てて掛かった・魚が自分で掛かった・スレ・糸切れ）。"""
        w = self.world
        broken = next((e for e in w.events if e.kind == "tippet_break"), None)
        kind = "tippet_break" if broken is not None else w.result
        if kind not in ("hooked", "foul", "tippet_break", "line_break"):
            return None
        t0 = max(w.t - 4.0, 0.0)
        log_ = [(t, a, y) for t, a, y in self._hand_log if t >= t0]
        low = min(log_, key=lambda x: x[1] + abs(x[2])) if log_ else (w.t, self.rest_angle, 0.0)
        lifted = (w.rod.hand_angle - low[1]) + abs(self.yaw) - abs(low[2])
        struck = lifted > self.cfg.trigger_rise
        if kind == "hooked" and not struck:
            return self._make_result("self_hooked", w.t, struck=False)
        res = self._make_result(kind, low[0] if struck else w.t, struck=struck)
        if kind == "hooked":
            res.title, res.subtitle = "口掛かり！", "聞き上げて掛けた"
        elif kind == "foul" and not struck:
            res.subtitle = "合わせる前に、口以外に掛かった"
        elif not struck:
            res.subtitle = "合わせる前に切れた"
        return res

    def _finish(self, res: RoundResult) -> None:
        self.result = res
        self.result_t = self.world.t
        self.phase = Phase.RESULT
        self.score[res.kind] += 1
        self.history.append(res)
        if self.world.guard_trips:
            log.warning("加速度の安全ガードが %d 回作動しました（シード %d）", self.world.guard_trips, self.world.params.sim.seed)

    # ------------------------------------------------------------------
    def _nearest_fish(self):
        """口がエサに最も近い魚（複数いるとき、合わせの相手とみなす）。"""
        w = self.world
        if len(w.fish) == 1:
            return w.fish[0]
        return min(w.fish, key=lambda f: min(float(np.linalg.norm(b.pos - w.mouth3(f))) for b in w.baits))

    def _fish_state_at(self, t: float) -> str | None:
        st = None
        for tt, s in self._state_log:
            if tt > t:
                break
            st = s
        return st

    @property
    def landed(self) -> bool:
        """口掛かりの結果が出て、取り込みの演出中か。"""
        return self.phase is Phase.RESULT and self.result is not None and self.result.kind == "hooked"

    def _make_result(self, kind: str, t0: float, struck: bool = True) -> RoundResult:
        """結果の説明。事後に分かる物理の事実だけを書く（合わせる前の手がかりは出さない）。"""
        title, sub = RESULT_TEXT[kind]
        details: list[str] = []
        ev = self.world.events
        ev_kind = "hooked" if kind == "self_hooked" else kind
        hit = next((e for e in ev if e.kind == ev_kind and (e.t >= t0 or not struck)), None)
        # 合わせ始めたとき、エサ（ハリ）は口の中にあったか。2 本のハリを別々に数える
        held: dict[str, float] = {}
        for e in ev:
            if e.t > t0:
                break
            if e.kind == "capture":
                held[e.detail["bait"]] = e.t
            elif e.kind in RELEASE_KINDS:
                held.pop(e.detail.get("bait"), None)
        bait = hit.detail.get("bait") if hit is not None else None
        held_since = held.get(bait) if bait in held else (min(held.values()) if held else None)
        if not struck:
            pass
        elif held_since is not None:
            details.append(f"エサを吸い込んでから {t0 - held_since:.2f} 秒後に合わせた")
        else:
            st = self._fish_state_at(t0)
            last_cap = max((e.t for e in ev if e.kind == "capture" and e.t <= t0), default=None)
            if last_cap is not None and t0 - last_cap < 3.0:
                details.append(f"エサはすでに口から出ていた（吸い込みから {t0 - last_cap:.2f} 秒）")
            elif st:
                details.append(f"合わせたとき魚は「{st}」中だった")
        if kind == "miss" and held:
            # ハリは口の中にあったのに掛からなかった: 「口の中になかった」とは別の失敗
            if any(e.kind == "expelled" and e.t > t0 and e.detail.get("bait") in held for e in ev):
                sub = "口の中にあったが、力が届く前に吐かれた"
            else:
                title, sub = "合わせが届かなかった", "口の中にあったが、ハリまで力が伝わらなかった"
        if hit is not None:
            d = hit.detail
            if self.fish_lengths is not None and ev_kind in ("hooked", "foul"):
                details.append(self._fish_text(d["fish"]))
            if kind == "slipped":
                sub = SLIP_TEXT.get(str(d.get("reason") or "").split("(")[0], sub)
            if d.get("swallowed"):
                details.append("エサを飲み込まれていた（深掛かり）")
            if kind == "hooked" and d.get("site") == "throat":
                title, sub = "喉掛かり", "飲まれていた（深掛かり）"
            if d.get("site") in SITE_TEXT:
                details.append(f"掛かった位置: {SITE_TEXT[d['site']]}")
            elif d.get("contact") in CONTACT_TEXT:
                details.append(f"掛かった位置: {CONTACT_TEXT[d['contact']]}")
            if "peak_tension" in d and d["peak_tension"] is not None:
                details.append(f"ハリスの最大張力: {d['peak_tension']:.2f} N")
        peak = max(t.peak_tension for t in self.world.harisu.values())
        if kind == "tippet_break":
            details.append(f"ハリスの強度 {self.world.params.line.tippet_break:.1f} N を超えた（最大 {peak:.1f} N）")
        lift, yaw = self._awase_motion(t0)
        if struck:
            amount = f"竿を立てた量: {math.degrees(lift):.0f}°"
            if abs(yaw) > 0.05:
                amount += f"、左右 {math.degrees(abs(yaw)):.0f}°"
            details.append(amount)
            details.append(f"合わせの向き: {direction_text(lift, yaw)}")
        return RoundResult(kind, t0, title, sub, details, lift, yaw, struck)

    def _fish_text(self, name: str) -> str:
        """掛かった魚の大きさと、寄ってきた方向（結果の後にだけ出す）。"""
        fish = self.world.fish
        f = next(x for x in fish if x.name == name)
        fp = f.params.fish
        others = f"、{len(fish)} 尾のうちの 1 尾" if len(fish) > 1 else ""
        return f"{fp.length * 100:.0f} cm・{fp.mass:.2f} kg、{bearing_text(f.bearing)}から来た{others}"

    def _awase_motion(self, t0: float) -> tuple[float, float]:
        """合わせ開始 t0 から今までに竿を立てた量と左右に振った量（開始時の角度からの最大の変化）。"""
        log = [(a, y) for t, a, y in self._hand_log if t >= t0]
        before = [(a, y) for t, a, y in self._hand_log if t < t0]
        if not log:
            return 0.0, 0.0
        a0, y0 = before[-1] if before else log[0]
        lift = max(a - a0 for a, _ in log)
        dy = [y - y0 for _, y in log]
        yaw = max(dy, key=abs)
        return max(lift, 0.0), yaw

    # ------------------------------------------------------------------
    @property
    def attempts(self) -> int:
        return sum(r.struck for r in self.history)

    @property
    def hits(self) -> int:
        return self.score["hooked"]

    def baits_left(self) -> int:
        return sum(1 for b in self.world.baits if b.has_bait and b.state.value == "free")

    def tip_speed(self) -> float:
        v = self.world.rod.tip_velocity()
        return float(math.sqrt(float(v @ v)))
