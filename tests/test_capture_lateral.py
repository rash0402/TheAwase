"""吸い込みと魚の横のずれ（docs/research/hera_feeding.md §7.25）: 魚体は跳ばず、口の幅の中のエサだけを吸う。"""

import math

import numpy as np
import pytest

from theawase.core.hooking import mouth_facing, mouth_frame
from theawase.core.params import CoreParams
from theawase.core.plane import FishPlane
from theawase.core.scenarios import bite_ready_world
from theawase.core.tackle import BaitState
from theawase.core.world import World


@pytest.mark.parametrize("psi", [0.2, 3.0])
@pytest.mark.parametrize("yaw", [-1.2, 0.7])
def test_plane_offset_is_mouth_width_axis(psi, yaw):
    """面からの横のずれは、口座標の幅方向 e3 の成分に一致する（左向きの魚では符号が逆）。"""
    w = World(CoreParams())
    f = w.fish[0]
    f.body.psi = psi
    f.plane.turn(yaw, float(f.body.pos[0]))
    fr = mouth_frame(f)
    p = fr.mouth + 0.003 * fr.e3 + 0.002 * fr.e2
    assert f.plane.offset(p) * mouth_facing(f) == pytest.approx(0.003)


def test_heading_error_brings_point_into_plane():
    for side in (1.0, -1.0):  # 狙いが面の +x 側・−x 側のどちらにあっても、近い側へ回る
        pl = FishPlane(0.4, 1.0)
        body = np.array([1.0, -1.0])
        p = pl.point(body + np.array([side * 0.2, 0.0])) + 0.05 * np.array([-math.sin(0.4), 0.0, math.cos(0.4)])
        err = pl.heading_error(body, p)
        assert abs(err) == pytest.approx(math.atan2(0.05, 0.2))
        pl.turn(pl.yaw + err, float(body[0]))
        assert pl.offset(p) == pytest.approx(0.0, abs=1e-12)


def _suck_with_offset(off):
    """口の 6 mm 前・横に off ずれた静止したエサを吸わせ、取り込んだかを返す（魚は動かさない）。"""
    w = World(CoreParams().override({"fish": {"yaw_spread": 0.0, "turn_rate": 0.0}}))
    f, b = w.fish[0], w.baits[1]
    f.brain.force_state(type(f.brain.state).CRUISE)
    f.brain.cooldown = 1e9
    f.body.psi, f.body.omega = 0.0, 0.0
    f.body.vel[:] = 0.0
    f.plane = FishPlane(0.0, float(b.pos[0]))
    f.body.pos = b.pos[:2] - np.array([w.params.fish.mouth_offset + 0.006, 0.0])
    f.plane.origin_z = float(b.pos[2]) + off
    f.home = f.body.pos.copy()
    f.suction.strike(1.0)
    c0 = f.plane.point(f.body.pos)
    for _ in range(100):
        w.step()
        c1 = f.plane.point(f.body.pos)
        assert np.linalg.norm(c1 - c0) < 1e-3
        c0 = c1
        if b.state is BaitState.IN_MOUTH:
            return True
    return False


def test_only_bait_in_front_of_mouth_is_taken():
    assert _suck_with_offset(0.0)
    assert not _suck_with_offset(0.03)  # 以前は横に何 cm ずれていても吸い込み、魚体が跳んだ


@pytest.mark.slow
@pytest.mark.parametrize("seed", [1, 8])
def test_fish_body_never_jumps(seed):
    """自然な寄りの 1 投で、魚体の中心が 1 ms に 0.5 mm（0.5 m/s）以上動かない（以前は取り込みの瞬間に約 70 mm 跳んだ）。"""
    w = World(CoreParams().override({"sim": {"seed": seed}}))
    w.set_activity(0.5)
    f = w.fish[0]
    c0, largest = f.plane.point(f.body.pos), 0.0
    for _ in range(17000):
        w.step()
        c1 = f.plane.point(f.body.pos)
        largest = max(largest, float(np.linalg.norm(c1 - c0)))
        c0 = c1
    assert any(e.kind == "capture" for e in w.events)
    assert largest < 5e-4


@pytest.mark.parametrize("depth0", [0.0005, 0.002])
def test_closing_lips_push_shallow_bait_gradually(depth0):
    """口が閉じるとき、浅く入ったエサは唇に少しずつ押し込まれる（以前は 1 刻みで半径 4 mm まで動き、ハリスが張ってハリが抜けた）。"""
    p = CoreParams()
    w = bite_ready_world(p, seed=0, settle=1.0)
    f = w.fish[0]
    while f.held is None and w.t < 5.0:
        w.step()
    size, gape = f.held.size, f.suction.gape()
    while not (f.suction.gape() < gape and f.suction.gape() < 1.06 * size):  # 閉じ始めて、エサの径より少し広いところまで待つ
        gape = f.suction.gape()
        w.step()
    f.mouth_state.depth = depth = depth0
    f.mouth_state.depth_rate = 0.0
    step = 0.0
    for _ in range(120):
        w.step()
        assert f.mouth_state is not None, w.events[-1]
        step, depth = max(step, abs(f.mouth_state.depth - depth)), f.mouth_state.depth
    assert step < 0.6e-3  # 1 ms あたり
    assert f.suction.gape() == pytest.approx(p.hold.gape_hold, rel=0.05)
    assert depth >= 0.5 * size - 1e-6  # 保持の開きではエサ全体が口裂の内側


@pytest.mark.slow
@pytest.mark.parametrize("seed", [1, 7])
def test_fish_turns_ahead_of_drifting_bait(seed):
    """吐いたエサは横へ 1 cm/s ほどで流れる。動きを見越して向くので、二度目も口の中心で吸える（以前は約 7 mm 遅れて唇に当たった）。"""
    p = CoreParams().override({
        "behavior": {"regrasp_prob": 1.0, "hunger": 1.0, "inspect_time_mean": 0.2, "swallow_rate": 0.0,
                     "hold_motion_prior": (1.0, 0.0, 0.0, 0.0), "kizami_prob": 0.0},
        "hold": {"T_hold_median": 0.2, "T_hold_logsigma": 0.01},
    })
    w = bite_ready_world(p, seed=seed)
    f, bait = w.fish[0], w.baits[1]
    t_end = w.t + 6.0
    spat = False
    while w.t < t_end:
        w.step()
        spat = spat or any(e.kind == "expelled" for e in w.events)
        if spat and f.suction.phase.value == "suction" and f.held is None:
            break
    assert f.suction.phase.value == "suction"
    assert abs(f.plane.offset(bait.pos)) < 1.5e-3
    while f.suction.busy and f.held is None:
        w.step()
    assert not any(e.kind == "lip_block" for e in w.events)
    assert f.held is bait
