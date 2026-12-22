"""マウスの位置 → 竿の角度（pygame に依存しない）。

構えた位置（基準）からの移動量を竿の仰角と左右の振りに直す。基準は次のときに置き直す。
- 構える: マウスが画面の下半分に来たとき（回収の直後など）
- 構え直す: 手が基準より下で止まったとき。合わせて上がった手のまま打ち返すと基準が高くなり、
  手を元へ戻すと次の合わせが基準に届くまで空走りして竿が動かなかった。
  ただし構え直した後に手を元の高さへ戻すと、それが竿を立てる動き（合わせ）になる。下げて止めて戻すだけで
  合わせになったので、構えてから settle_time までは REST_TIME 止まれば構え直し、その後は rearm_rest
  止まったときだけ構え直す（ふつうに下げて戻す手では構え直さない）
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
                 settle_time: float = 2.0, rearm_rest: float = 2.0):
        self.sensitivity = sensitivity  # px/rad
        self.rest_band = rest_band
        self.yaw_sensitivity = yaw_sensitivity  # px/rad（0 で左右の振りなし）
        self.yaw_band = yaw_band
        self.settle_time = settle_time  # 構えてからこの時間 [s] は、手が REST_TIME 止まれば構え直す（打ち返し直後に手を戻す）
        self.rearm_rest = rearm_rest  # その後は、基準より下でこの時間 [s] 止まったときだけ構え直す
        self._armed_t = 0.0
        self.ref_x = self.ref_y = 0.0
        self.armed = False
        self._t = 0.0
        self._hist: collections.deque[tuple[float, float, float]] = collections.deque()
        self._held_at: tuple[float, float] | None = None

    def arm(self, x: float, y: float) -> None:
        self.ref_x, self.ref_y, self.armed = x, y, True
        self._armed_t = self._t
        self._hist.clear()

    def disarm(self) -> None:
        self.armed = False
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
        """毎フレーム呼ぶ。手が基準より下で止まったら、そこを新しい構えにする。yaw は今の竿の左右の振り。

        pinned: カーソルが窓の端に張り付いている・窓の外にある（手は動いていても位置が止まって見える）。
        速く下げると手が窓の下へ出てカーソルが下端で止まり、それを「手が止まった」として構え直していたため、
        手を戻す動きがそのまま竿を立てる動きになり、合わせと判定されてハリが上へ走った。張り付いている間は構え直さない。
        """
        self._t += dt
        self._hist.append((self._t, x, y))
        rest = REST_TIME if self._t - self._armed_t <= self.settle_time else max(self.rearm_rest, REST_TIME)
        while len(self._hist) > 1 and self._hist[1][0] <= self._t - max(self.rearm_rest, REST_TIME):
            self._hist.popleft()
        recent = [h for h in self._hist if h[0] >= self._t - rest - 1e-9]
        if pinned:
            self._hist.clear()  # 張り付いていた間の位置は「止まっていた」証拠にしない
            return
        if not self.armed or y <= self.ref_y or self._t - self._hist[0][0] < rest - 1e-9:
            return
        ys, xs = [h[2] for h in recent], [h[1] for h in recent]
        if max(ys) - min(ys) > REST_RANGE or max(xs) - min(xs) > REST_RANGE:
            return
        # 仰角は竿掛けの高さのまま（基準より下では竿は動いていない）。左右も今の竿の向きが変わらないように置き直す
        self.ref_y = y
        self.ref_x = x if yaw == 0.0 else x - math.copysign(abs(yaw) * self.yaw_sensitivity + self.yaw_band, yaw)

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
