"""描画フレームと物理刻みの分離。

描画側は任意のフレーム間隔で `advance(frame_dt, hand)` を呼ぶ。シミュレータは
物理刻み dt（1 ms）で必要回数だけ World を進め、端数は次フレームへ繰り越す。
手元入力はフレーム間で線形補間し、その変化率も竿へ渡す（60 Hz の入力でも
1 kHz の物理に段差状の衝撃が入らないようにする）。
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from theawase.core.params import CoreParams
from theawase.core.plane import rod3
from theawase.core.world import Snapshot, World


@dataclass(frozen=True)
class HandInput:
    pivot: tuple  # 手元（竿尻）位置 [m]（(x, y) または (x, y, z)）
    angle: float  # 竿の仰角 [rad]
    yaw: float = 0.0  # 竿を左右に振る角 [rad]（+ で釣り人から見て右 = +z）


class Simulator:
    def __init__(self, world: World | None = None, params: CoreParams | None = None):
        self.world = world or World(params)
        self.dt = self.world.params.sim.dt_phys
        self._acc = 0.0
        rod = self.world.rod
        self._hand = HandInput(tuple(rod.pivot), rod.hand_angle, rod.hand_yaw)

    @property
    def hand(self) -> HandInput:
        return self._hand

    def advance(self, frame_dt: float, hand: HandInput | None = None) -> Snapshot:
        frame_dt = min(max(frame_dt, 0.0), self.world.params.sim.max_frame_time)
        start = self._hand
        end = hand or start
        self._acc += frame_dt
        n = int(self._acc / self.dt + 1e-9)
        self._acc -= n * self.dt
        if n > 0:
            p0 = rod3(np.array(start.pivot, float))
            p1 = rod3(np.array(end.pivot, float))
            span = n * self.dt
            pv = (p1 - p0) / span
            ar = (end.angle - start.angle) / span
            yr = (end.yaw - start.yaw) / span
            for i in range(1, n + 1):
                s = i / n
                self.world.set_hand(p0 + (p1 - p0) * s, start.angle + (end.angle - start.angle) * s, pv, ar,
                                    start.yaw + (end.yaw - start.yaw) * s, yr)
                self.world.step(self.dt)
            self._hand = end
            # 入力が止まったら変化率をゼロに戻す
            self.world.set_hand(p1, end.angle, np.zeros(3), 0.0, end.yaw, 0.0)
        return self.world.snapshot()
