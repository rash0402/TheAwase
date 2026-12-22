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
    hanging += -w.main_line.force_a[1] / p.env.g  # 沈んだ道糸がウキ足を引く力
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
    p = params.override({"bait": {"dissolve_rate": 0.5}, "groundbait": {"enabled": False}})  # 両バリ同じ速さで溶かす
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
    # エサを取られて両バリが空になってもエサ無しの露出（13 目盛り）を超えない
    assert 0.0 <= w.float.exposure_marks() <= params.float.exposure_marks_unbaited + 0.3


def test_sinking_main_line_sinks_float_on_lift():
    """沈む道糸（多リンク）: 竿を 15 cm 立てて戻すと、ウキは浮かずに沈んでから戻る（誘い）。"""
    from theawase.core import HandInput, Simulator

    w = World(CoreParams().override({"line": {"main_line_model": "sinking"}}), with_fish=False)
    sim = Simulator(w)
    piv, a0 = tuple(w.rod.pivot), w.rod.hand_angle
    for _ in range(3000):
        sim.advance(0.001, HandInput(piv, a0))
    e0 = w.float.exposure_marks()
    lo = hi = 0.0
    da = 0.15 / w.params.rod.length
    for k in range(1500):
        a = a0 + da * (min((k + 1) / 500, 1.0) if k < 500 else max(0.0, 1.0 - (k + 1 - 500) / 500))
        sim.advance(0.001, HandInput(piv, a))
        d = w.float.exposure_marks() - e0
        lo, hi = min(lo, d), max(hi, d)
    assert lo < -0.5  # 沈む
    assert hi < 0.2  # 浮かない（一直線の道糸では約 8 目盛り浮く）
    assert w.guard_trips == 0


@pytest.mark.slow
def test_sinking_main_line_drift_is_slow():
    """静水で沈む道糸の重さがウキを手前へ引く速さ。低 Re の抗力（White の下限・ウキ下の糸の Re 依存）で約 0.3 cm/s。

    以前（C_D の外挿と一定値）は約 0.55 cm/s で寄り、投入から約 45 s でアワセのたるみが取りきれなかった。
    """
    p = CoreParams().override({"groundbait": {"enabled": False}})
    w = World(p, with_fish=False)
    w.run(5.0)
    x0 = w.float.pos[0]
    w.run(55.0)
    drift = x0 - w.float.pos[0]
    assert 0.0 < drift < 0.22  # 旧モデルは約 0.30 m
    tip = w.rod.tip()
    chord = float(np.linalg.norm(w.float.point(w.main_attach_s) - tip))
    assert w.main_line.rest_length - chord < 0.28  # 竿を 0.3 rad 立てて取れるたるみの範囲
