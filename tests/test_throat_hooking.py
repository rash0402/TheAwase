"""飲み込まれたエサと喉掛かり（hooking の段階 5, params.throat）。

飲み込みはエサを一定の速さで喉の狭まりの先へ運び、閉口保持中は狭まりより前へ戻れない。
合わせてハリがエサから抜けると、ハリ先が狭まりの縁に当たって喉に掛かる（掛かり方は物理の判定だけで決まる）。
"""

import numpy as np
import pytest

from theawase.core import CoreParams, Simulator
from theawase.core.hooking import GeometricPunctureMouth, HookPhase, MouthContents, classify_awase, contact_site
from theawase.core.scenarios import awase, bite_ready_world, run_until


def _swallow_params(throat: bool = True) -> CoreParams:
    return CoreParams().override({
        "hook": {"mu_point": 0.5}, "groundbait": {"enabled": False}, "throat": {"enabled": throat},
        "behavior": {"hold_motion_prior": (1.0, 0.0, 0.0, 0.0), "kizami_prob": 0.0, "swallow_rate": 200.0},
    })


def test_throat_contact_site():
    """接触の種類が throat なら部位も throat（結果画面の「喉の奥」）。"""
    mc = MouthContents(bait=None, depth=0.0, lateral=0.0, roll=0.0)
    mc.contact_kind, mc.contact_point = "throat", np.array([-0.03, 0.002, 0.0])
    assert contact_site(mc, 0.004, 0.015) == "throat"


def test_swallow_target_is_behind_throat():
    p = CoreParams()
    m = GeometricPunctureMouth(p)

    class B:
        size = 0.008
    assert m.swallow_target(B()) > p.suction.cavity_length
    m_off = GeometricPunctureMouth(p.override({"throat": {"enabled": False}}))
    assert m_off.swallow_target(B()) < p.suction.cavity_length


@pytest.mark.slow
def test_swallow_transport_is_smooth():
    """飲み込みでエサを喉の先へ運ぶ。一瞬で運ぶとハリスが約 2 cm 伸びて 1 N 超の張力が出ていた。"""
    p = _swallow_params()
    w = bite_ready_world(p, seed=0)
    sim = Simulator(w)
    assert run_until(sim, lambda w: any(e.kind == "swallowed" for e in w.events), 3.0)
    f = w.fish[0]
    peak = 0.0
    t_end = w.t + 0.45
    while w.t < t_end:
        sim.advance(sim.dt)
        peak = max(peak, max(t.tension for t in w.harisu.values()))
    mc = f.mouth_state
    assert mc is not None and mc.phase is HookPhase.EMBEDDED
    assert mc.in_throat and mc.depth > p.suction.cavity_length
    assert peak < 0.15


@pytest.mark.slow
def test_strike_after_swallow_hooks_in_throat():
    """飲まれてから合わせると喉に掛かる。喉の狭まりを無効にすると喉掛かりは出ない。"""
    sites = {True: [], False: []}
    for throat in (True, False):
        for seed in (0, 1, 2):
            w = bite_ready_world(_swallow_params(throat), seed=seed)
            sim = Simulator(w)
            assert run_until(sim, lambda w: any(e.kind == "swallowed" for e in w.events), 3.0)
            t_sw = w.t
            while w.t < t_sw + 0.5:
                sim.advance(sim.dt)
            t0 = awase(sim, 0.3, 0.15, hold_after=0.6)
            res = classify_awase(w.events, t0, 0.75)
            ev = next((e for e in w.events if e.kind == "hooked" and e.t >= t0), None)
            sites[throat].append(ev.detail["site"] if (res == "hooked" and ev) else res)
    assert sites[True].count("throat") >= 2, sites
    assert "throat" not in sites[False], sites
