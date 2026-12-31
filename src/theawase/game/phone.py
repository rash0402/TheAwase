"""iPhone の姿勢 → 竿の角度（描画・通信に依存しない）。

iPhone を竿の握りに見立て、端末の長辺（画面の下端 → 上端）を竿の向きとみなす。

姿勢: ブラウザの deviceorientation は (α, β, γ) を Z-X'-Y'' の順の回転で定める（W3C Device Orientation and Motion）。
地面に固定した座標（z が鉛直上向き）で、端末の長辺の単位ベクトルは

    d = Rz(α) Rx(β) Ry(γ) e_y = (-sin α cos β, cos α cos β, sin β)

で、長辺まわりのひねり γ には依らない（手首をひねっても竿は動かない）。
α, β, γ は端末が加速度とジャイロを融合した値で、仰角は重力が基準なのでずれがたまらない。加速度を自分で積分することはしない。

    仰角 θ = asin(d_z)、 左右の振り ψ = 構えた向きから時計回り（釣り人から見て右）に測った d の水平成分の角

通信の揺らぎ: 届いた瞬間の値をそのまま使うと、まとめて届いた標本が 1 フレームの急な動きになり、
竿の角速度が実際より大きくなる（合わせ切れの原因になる）。そこで端末の時刻で並べ、一定の遅れ delay をおいて
線形補間で読む。端末と Mac の時計の差は (受信時刻 - 端末の時刻) の最小値で見積もる。
"""

from __future__ import annotations

import collections
import math
import threading
from bisect import bisect_right
from dataclasses import dataclass

from theawase.game.pointer import PointerRod

DISCONNECT = 0.6  # この時間 [s] 何も届かなければ切れたとみなす
CLOCK_BUCKET, CLOCK_BUCKETS = 1.0, 10  # 時計の差は直近 10 s の最小値
SLEW = 0.5  # 遅れを詰めるとき・延ばすときに、読み出しの時計を速める・遅くする割合の上限
COMMANDS = ("recast", "rearm")


@dataclass(frozen=True)
class PhoneView:
    """端末の画面に出す、ゲームのいまの状態。アタリ（魚の動き）は含めない。"""

    phase: str = "none"  # none / arming / fishing / awase / result / paused / mouse
    text: str = ""
    outcome: str = ""  # 結果の種類（RoundResult.kind）
    hits: int = 0
    strikes: int = 0


def rod_vector(alpha_deg: float, beta_deg: float) -> tuple[float, float, float]:
    """端末の長辺（上端の向き）の単位ベクトル。z が鉛直上向き。"""
    a, b = math.radians(alpha_deg), math.radians(beta_deg)
    return -math.sin(a) * math.cos(b), math.cos(a) * math.cos(b), math.sin(b)


def _wrap(a: float) -> float:
    return (a + math.pi) % (2.0 * math.pi) - math.pi


class PhoneStream:
    """端末から届く標本を時刻順にため、一定の遅れで滑らかに読み出す（受信スレッドと画面のスレッドから使う）。"""

    def __init__(self, delay: float = 0.03):
        self.delay = delay
        self._lock = threading.Lock()
        self._sid: str | None = None
        self._last_recv = -math.inf
        self.rtt: float | None = None  # 端末が測った往復の時間 [s]
        self._clear()

    def _clear(self) -> None:
        self._seq = -1
        self._cmd = 0
        self._cmds: list[str] = []
        self._t: list[float] = []
        self._d: list[tuple[float, float, float]] = []
        self._off: collections.deque[list[float]] = collections.deque(maxlen=CLOCK_BUCKETS)
        self._tau: float | None = None
        self._now = 0.0

    def push(self, now: float, sid: str, samples, cmds=(), rtt: float | None = None) -> dict | None:
        """ブラウザからの標本 [番号, 端末の時刻 ms, α, β] を加える。"""
        return self.push_directions(now, sid, [(q, t * 1e-3, rod_vector(a, b)) for q, t, a, b in samples
                                               if math.isfinite(a) and math.isfinite(b)], cmds, rtt)

    def set_rtt(self, rtt: float) -> None:
        if math.isfinite(rtt) and 0.0 <= rtt < 10.0:
            self.rtt = rtt

    def push_directions(self, now: float, sid: str, samples, cmds=(), rtt: float | None = None) -> dict | None:
        """受信した標本 (番号, 端末の時刻 s, 竿の向き d) を加える。

        端末は受け取りが確かめられていない標本を重ねて送るので、番号で重複と追い越しを除く。
        別の端末が使っている間は None を返して受け付けない。
        """
        with self._lock:
            if sid != self._sid:
                if now - self._last_recv < DISCONNECT:
                    return None
                self._sid = sid
                self._clear()
            fresh = False
            for seq, t, d in samples:
                if seq <= self._seq or not math.isfinite(t):
                    continue
                self._seq = seq
                if self._t and t <= self._t[-1]:
                    continue
                self._t.append(t)
                self._d.append(d)
                fresh = True
            if fresh:
                self._last_recv = now
                off = now - self._t[-1]
                if self._off and now - self._off[-1][0] < CLOCK_BUCKET:
                    self._off[-1][1] = min(self._off[-1][1], off)
                else:
                    self._off.append([now, off])
                if len(self._t) > 240:
                    del self._t[:-120], self._d[:-120]
            for cid, name in cmds:
                if cid > self._cmd:
                    self._cmd = cid
                    if name in COMMANDS:
                        self._cmds.append(name)
            if rtt is not None:
                self.set_rtt(rtt)
            return {"ack": self._seq, "cmd": self._cmd}

    def take_commands(self) -> list[str]:
        with self._lock:
            out, self._cmds = self._cmds, []
            return out

    def connected(self, now: float) -> bool:
        return now - self._last_recv < DISCONNECT

    def latency(self) -> float | None:
        """手の動きが竿に届くまでのおよその遅れ [s]（片道の通信 + 読み出しの遅れ）。端末内部の遅れは含まない。"""
        return None if self.rtt is None else 0.5 * self.rtt + self.delay

    def read(self, now: float) -> tuple[float, float, float] | None:
        """いまの竿の向き d。つながっていなければ None。"""
        with self._lock:
            if not self._t or not self.connected(now):
                self._tau = None
                return None
            target = now - min(o for _, o in self._off) - self.delay
            dt = now - self._now
            self._now = now
            if self._tau is None or abs(target - self._tau - dt) > 0.5:
                self._tau = target
            else:
                # 届くのが遅れて止まった後も、溜まった動きを早送りしすぎない（角速度の誇張を 1 + SLEW 倍までに抑える）
                self._tau += dt + min(max(target - self._tau - dt, -SLEW * dt), SLEW * dt)
            self._tau = min(max(self._tau, self._t[0]), self._t[-1])
            i = bisect_right(self._t, self._tau)
            if i >= len(self._t):
                return self._d[-1]
            t0, t1 = self._t[i - 1], self._t[i]
            u = (self._tau - t0) / (t1 - t0)
            v = [p + u * (q - p) for p, q in zip(self._d[i - 1], self._d[i])]
            n = math.sqrt(sum(c * c for c in v))
            return (v[0] / n, v[1] / n, v[2] / n) if n > 1e-6 else self._d[i]


class PhoneRod:
    """竿の向き d → 構えからの仰角の差と左右の振り。構えの決め方と遊びはマウスと同じ PointerRod を使う。

    構えの仰角は、マウスと同じく構えた後に置き直さない（下げて戻す動きを合わせにしないため）。
    打ち返しの後は、前の構えの高さ近くまで手が戻って止まったところで構える。上げたままの手で構えると、次の合わせが空走りする。
    左右の向きだけは、竿が竿掛けにある間ゆっくり手に追従させる（方位は重力で補正できず、時間とともにずれるため）。
    """

    REST_RANGE = 0.035  # 手持ちで止まっているとみなす揺れの幅 [rad]（約 2°）
    MAX_REST_ELEV = 0.9  # 構えられる仰角の範囲 ±[rad]。立てすぎた構えでは左右の向きが決まらない
    RETURN_BAND = 0.12  # 打ち返しの後、前の構えよりこの角度 [rad] 以上高ければまだ構えない
    YAW_TAU = 2.0  # 竿掛けにある間に左右の基準が追従する時定数 [s]

    def __init__(self, gain: float = 0.7, band: float = 0.04):
        self.pointer = PointerRod(1.0 / gain, band, 1.0 / gain, band, rest_range=self.REST_RANGE)
        self._heading = 0.0  # 左右の基準の方位
        self._rest: float | None = None  # 前の構えの仰角
        self._x = self._y = 0.0
        self.hint = ""
        self.request_arm(recalibrate=True)

    @property
    def armed(self) -> bool:
        return self.pointer.armed

    def request_arm(self, recalibrate: bool = False) -> None:
        """構えを頼む。recalibrate なら前の構えの高さを忘れ、いまの高さで構え直す。"""
        if recalibrate:
            self._rest = None
        self.pointer.disarm()
        self.pointer.request_arm()
        self._fresh = True

    def update(self, dt: float, d: tuple[float, float, float]) -> None:
        elev = math.asin(min(max(d[2], -1.0), 1.0))
        horiz = math.hypot(d[0], d[1])
        heading = math.atan2(d[0], d[1])  # 上から見て時計回りが正 = 釣り人から見て右
        if self._fresh:
            self._heading, self._fresh = heading, False
        x = _wrap(heading - self._heading)
        if self.armed and abs(x) > 0.5 * math.pi and d[2] > 0.5:
            # 真上を越えて後ろへ倒れた: 仰角を 90° の先へ続け、左右は越える前の向きで測る
            elev, x = math.pi - elev, _wrap(x + math.pi)
        if horiz < 0.25:
            x = self._x  # ほぼ真上では方位が定まらないので、直前の値を保つ
        self._x, self._y = x, -elev
        if not self.armed:
            self.hint = self._arm_hint(elev)
            self.pointer.track(dt, x, -elev, pinned=self.hint != "そのまま止めると構えます")
            if self.armed:
                self._rest, self.hint = elev, ""
                self._heading = _wrap(self._heading + x)
                self._x = self.pointer.ref_x = 0.0
        elif self.pointer.angle(-elev) <= 0.0:
            self._heading = _wrap(self._heading + x * min(dt / self.YAW_TAU, 1.0))

    def _arm_hint(self, elev: float) -> str:
        if abs(elev) > self.MAX_REST_ELEV:
            return "iPhone の上端を画面の方へ向けて寝かせてください"
        if self._rest is not None and elev > self._rest + self.RETURN_BAND:
            return "手を構えの高さへ戻してください"
        return "そのまま止めると構えます"

    @property
    def angle(self) -> float:
        """構えた仰角からの差 [rad]（下げると負）。"""
        return self.pointer.angle(self._y)

    @property
    def yaw(self) -> float:
        """左右の振り [rad]（釣り人から見て右が正）。"""
        return self.pointer.yaw(self._x)
