"""マウスの位置 → 竿の角度（pygame に依存しない）。

構えた位置（基準）からの移動量を竿の仰角と左右の振りに直す。
- 構える: 構えを頼まれてから（起動・回収の直後）、手が REST_TIME 止まったところを基準にする。
  合わせて上がった手のまま打ち返しても、手を戻して止めたところで構えるので、次の合わせが空走りしない。
- 構えた後は基準を置き直さない。以前は「手が基準より下で止まったら構え直す」としていたが、構え直した後に
  手を元の高さへ戻す動きが竿を立てる動きになり、竿を下げて少し待ってから戻すだけで合わせになった
  （竿が実際に立ってウキが引かれる）。下げた手が戻るまでの動きは、どんな経路でも竿を立てない。
- 再開: 一時停止や窓の外にいた間に動いた分だけ基準をずらす（再開した瞬間に竿が跳ねて合わせになるのを防ぐ）
"""

from __future__ import annotations

import collections
import math

REST_TIME = 0.3  # 手が止まったとみなす時間 [s]
REST_RANGE = 3  # その間の揺れの上限 [px]


def _dead_band(d: float, band: float) -> float:
    """遊びの中は 0、外は遊びの端からの距離（連続）。"""
    return math.copysign(max(abs(d) - band, 0.0), d)


class PointerRod:
    def __init__(self, sensitivity: float = 350.0, rest_band: float = 14.0,
                 yaw_sensitivity: float = 350.0, yaw_band: float = 14.0,
                 rest_range: float = REST_RANGE):
        self.sensitivity = sensitivity  # px/rad
        self.rest_band = rest_band
        self.yaw_sensitivity = yaw_sensitivity  # px/rad（0 で左右の振りなし）
        self.yaw_band = yaw_band
        self.rest_range = rest_range  # 手が止まったとみなす揺れの上限（x, y と同じ単位）
        self.ref_x = self.ref_y = 0.0
        self.armed = False
        self.pending = False  # 構えを頼まれ、手が止まるのを待っている
        self._t = 0.0
        self._hist: collections.deque[tuple[float, float, float]] = collections.deque()
        self._held_at: tuple[float, float] | None = None

    def arm(self, x: float, y: float) -> None:
        """この位置ですぐ構える。"""
        self.ref_x, self.ref_y, self.armed, self.pending = x, y, True, False
        self._hist.clear()

    def request_arm(self) -> None:
        """構えを頼む。手が REST_TIME 止まったところで構える（track が判断する）。"""
        if not self.armed and not self.pending:
            self.pending = True
            self._hist.clear()

    def disarm(self) -> None:
        self.armed = False
        self.pending = False
        self._hist.clear()

    def suspend(self, x: float, y: float) -> None:
        """一時停止: この位置を覚える（停止中に重ねて呼んでもよい）。"""
        if self._held_at is None:
            self._held_at = (x, y)

    def resume(self, x: float, y: float) -> None:
        """再開: 停止中に動いた分だけ基準をずらし、竿の角度を停止前のまま続ける。"""
        if self._held_at is None:
            return
        self.ref_x += x - self._held_at[0]
        self.ref_y += y - self._held_at[1]
        self._held_at = None
        self._hist.clear()

    def track(self, dt: float, x: float, y: float, yaw: float = 0.0, pinned: bool = False) -> None:
        """毎フレーム呼ぶ。構えを待っているときは、手が止まったらそこで構える。yaw は使わない（互換のため残す）。

        pinned: カーソルが窓の端に張り付いている・窓の外にある（手は動いていても位置が止まって見える）。
        張り付いている間は「手が止まった」とみなさない。
        """
        self._t += dt
        if pinned:
            self._hist.clear()
            return
        self._hist.append((self._t, x, y))
        while len(self._hist) > 1 and self._hist[1][0] <= self._t - REST_TIME:
            self._hist.popleft()
        if not self.pending or self._t - self._hist[0][0] < REST_TIME - 1e-9:
            return
        ys, xs = [h[2] for h in self._hist], [h[1] for h in self._hist]
        if max(ys) - min(ys) <= self.rest_range and max(xs) - min(xs) <= self.rest_range:
            self.arm(x, y)

    def angle(self, y: float) -> float:
        """構えた仰角からの差 [rad]。

        上へは竿掛けの遊び（rest_band）の外から竿が立つ。下へは遊びなしで負の値を返す。竿そのものは竿掛けの高さより
        下がらない（GameSession が止める）が、判定は手を下げ始めたことを知り、下げる手に混じる横ずれを横合わせに数えない
        （遊びの中で斜め下へ動かし始めると、縦は 0 のまま横だけが出て横合わせになっていた）。
        """
        if not self.armed:
            return 0.0
        d = self.ref_y - y
        return _dead_band(d, self.rest_band) / self.sensitivity if d >= 0.0 else d / self.sensitivity

    def yaw(self, x: float) -> float:
        """左右の振り [rad]（右へ動かすと釣り人から見て右）。"""
        if self.yaw_sensitivity <= 0.0 or not self.armed:
            return 0.0
        return _dead_band(x - self.ref_x, self.yaw_band) / self.yaw_sensitivity
