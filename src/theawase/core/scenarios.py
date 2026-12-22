"""検証・テスト用のシナリオ生成（ヘッドレス）。

魚が自然に寄ってくるまで数十秒かかるため、検証では魚をエサの手前に置き、
行動層を「吸い込み」状態から始めるワールドを作る。物理は通常と同一。
"""

from __future__ import annotations

import math

import numpy as np

from theawase.core.fish.behavior import HeraState
from theawase.core.params import CoreParams
from theawase.core.plane import FishPlane
from theawase.core.simulator import HandInput, Simulator
from theawase.core.world import World


def bite_ready_world(params: CoreParams | None = None, seed: int = 0, settle: float = 1.0) -> World:
    """仕掛けを settle 秒なじませた後、魚を下バリのエサの真横（口がエサの手前）に置いて吸い込ませる。"""
    p = (params or CoreParams()).override({"sim": {"seed": seed}})
    w = World(p)
    fish = w.fish[0]
    fish.brain.force_state(HeraState.CRUISE)
    fish.brain.cooldown = 1e9  # なじみの間は寄らせない
    w.run(settle)
    bait = w.baits[1]
    psi = math.radians(10.0)  # わずかに上を向いてエサに正対
    e = np.array([math.cos(psi), math.sin(psi)])
    gap = p.behavior.inspect_distance
    fish.body.psi = psi
    fish.body.vel[:] = 0.0
    fish.body.omega = 0.0
    # 待つ間に仕掛けは流れるので、エサが魚の面に乗るように面を置き直す（向き χ は変えない）
    fish.plane = FishPlane(fish.plane.yaw, float(bait.pos[0]), origin_z=float(bait.pos[2]))
    fish.body.pos = fish.plane.unpoint(bait.pos) - e * (gap + p.fish.mouth_offset)
    fish.home = fish.body.pos.copy()
    fish.brain.cooldown = 0.0
    fish.brain.force_state(HeraState.STRIKE)
    fish.brain.strike_started = False
    return w


def run_until(sim: Simulator, cond, timeout: float, hand: HandInput | None = None) -> bool:
    dt = sim.dt
    for _ in range(int(timeout / dt)):
        sim.advance(dt, hand)
        if cond(sim.world):
            return True
    return False


def awase(sim: Simulator, d_angle: float, duration: float, hold_after: float = 0.6, d_yaw: float = 0.0) -> float:
    """竿を duration 秒かけて d_angle [rad] 立て、同時に d_yaw [rad] 左右へ振る（線形）。開始時刻を返す。

    d_yaw > 0 は釣り人から見て右（+z）へ振る。斜め合わせは d_angle と d_yaw を両方与える。
    """
    w = sim.world
    t0 = w.t
    a0, y0 = w.rod.hand_angle, w.rod.hand_yaw
    piv = tuple(w.rod.pivot)
    steps = max(1, int(round(duration / sim.dt)))
    for k in range(steps):
        s = (k + 1) / steps
        sim.advance(sim.dt, HandInput(piv, a0 + d_angle * s, y0 + d_yaw * s))
    for _ in range(int(hold_after / sim.dt)):
        sim.advance(sim.dt, HandInput(piv, a0 + d_angle, y0 + d_yaw))
    return t0
