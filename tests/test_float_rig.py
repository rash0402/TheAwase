"""ウキの浮力・姿勢と、仕掛け全体の静的つり合い・なじみ・エサ落ち。"""

import math

import numpy as np
import pytest

from theawase.core import rig_design
from theawase.core.float_body import FloatBody
from theawase.core.params import CoreParams
from theawase.core.world import World


def test_buoyancy_matches_submerged_volume(params):
    fb = FloatBody(params.float, params.env)
    exposure = 0.05
    fb.place_upright(exposure)
    fb.compute([])
    v_expected = rig_design.submerged_volume_upright(fb, exposure)
    assert fb.buoyancy == pytest.approx(params.env.rho_w * params.env.g * v_expected, rel=1e-9)
    assert fb.exposure_length() == pytest.approx(exposure, abs=1e-12)


def test_float_rights_itself(params):
    """傾けたウキが形状（浮心と重心の位置関係）とオモリの張力で直立に戻る。"""
    w = World(params, with_fish=False)
    w.float.phi = 0.3
    w.run(4.0)
    assert abs(w.float.phi) < 0.02


def test_static_equilibrium_matches_rig_design(params):
    """エサ付きで静止させたトップ露出が、静的つり合いの計算と一致する。"""
    p = params.override({"bait": {"dissolve_rate": 0.0}})
    w = World(p, with_fish=False)
    w.run(5.0)
    rho = p.env.rho_w
    hanging = w.sinker.mass - rho * w.sinker.volume + sum(b.mass - rho * b.volume for b in w.baits)
    expected = rig_design.equilibrium_exposure(w.float, hanging, p.env)
    assert w.float.exposure_length() == pytest.approx(expected, abs=1.5e-3)
    assert abs(w.float.vel[1]) < 1e-3


def test_unbaited_balance_gives_requested_exposure(params):
    p = params.override({"bait": {"on_upper": False, "on_lower": False}})
    w = World(p, with_fish=False)
    w.run(5.0)
    assert w.float.exposure_marks() == pytest.approx(p.float.exposure_marks_unbaited, abs=0.15)


def test_najimi_float_sinks_as_baits_hang(params):
    """なじみ: エサがオモリ脇から沈んでハリスが張るにつれ、トップが沈む。"""
    p = params.override({"bait": {"dissolve_rate": 0.0}})
    w = World(p, start="cast", with_fish=False)
    m0 = w.float.exposure_marks()
    w.run(8.0)
    m1 = w.float.exposure_marks()
    assert m0 == pytest.approx(p.float.exposure_marks_unbaited, abs=0.2)
    assert m1 < m0 - 2.0
    assert all(w.harisu[b.name].tension > 0 for b in w.baits)


def test_bait_dissolution_raises_float(params):
    """エサ落ち: エサが溶けるとトップが戻り、溶けきるとエサ無しの露出に近づく。"""
    p = params.override({"bait": {"dissolve_rate": 0.5}})
    w = World(p, with_fish=False)
    w.run(1.0)
    m0 = w.float.exposure_marks()
    w.run(14.0)
    assert any(e.kind == "bait_dropped" for e in w.events)
    assert w.float.exposure_marks() > m0 + 2.0
    assert w.float.exposure_marks() == pytest.approx(p.float.exposure_marks_unbaited, abs=0.3)


def test_long_run_is_stable_and_bounded(params):
    w = World(params)
    w.run(20.0)
    assert np.all(np.isfinite(w.float.pos)) and np.all(np.isfinite(w.sinker.pos))
    assert w.guard_trips == 0
    assert 0.0 <= w.float.exposure_marks() <= 12.0
