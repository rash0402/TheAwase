"""フッキング判定の構成要素（文書 §5, §7、検証項目 V6）。"""

import math

import numpy as np
import pytest

from theawase.core.hooking import GeometricPunctureMouth, classify_awase, rupture_force
from theawase.core.world import Event


def test_v6_rupture_force_decreases_and_saturates(params):
    tp = params.tissue
    v = np.linspace(0, 1.0, 201)
    f = np.array([rupture_force(x, tp.f_rupture_0, tp.f_rupture_inf, tp.v_sat) for x in v])
    assert f[0] == pytest.approx(tp.f_rupture_0)
    assert np.all(np.diff(f) <= 0)
    assert rupture_force(10 * tp.v_sat, tp.f_rupture_0, tp.f_rupture_inf, tp.v_sat) == pytest.approx(tp.f_rupture_inf, abs=1e-4)


def test_inside_direction_straight_and_wrapped(params):
    m = GeometricPunctureMouth(params)
    eye = np.array([-0.004, 0.0, 0.0])
    straight = m.inside_direction(eye, np.array([1.0, 0.0, 0.0]), 0.004, 0.015)
    assert np.allclose(straight, [1.0, 0.0, 0.0])
    # 糸が背側へ大きく出ている → 口裂の上縁 q=(0, G/2, 0) に巻きかかる
    up = np.array([math.cos(1.3), math.sin(1.3), 0.0])
    wrapped = m.inside_direction(eye, up, 0.004, 0.015)
    q = np.array([0.0, 0.002, 0.0])
    assert np.allclose(wrapped, (q - eye) / np.linalg.norm(q - eye))


def _lip_hit_fraction(m, gape, width, n=360):
    """目を口軸上に置き、まっすぐ前へ引いたとき、ハリ先が口唇に当たるロール角の割合。"""
    t_in = np.array([1.0, 0.0, 0.0])
    hits = 0
    for roll in np.linspace(0, 2 * math.pi, n, endpoint=False):
        delta, _ = m.point_offset(t_in, roll)
        c = delta.copy()
        c[0] = 0.0
        hits += m.ellipse_index(c, gape, width) >= m.lip_threshold(gape, width)
    return hits / n


def test_lip_contact_depends_on_gape(params):
    """口が閉じている（G_h）ほどハリ先が口唇に当たり、全開（G_max）ではすり抜ける（文書 §5.3）。"""
    m = GeometricPunctureMouth(params)
    w = params.suction.gape_max
    closed = _lip_hit_fraction(m, params.hold.gape_hold, w)
    open_ = _lip_hit_fraction(m, params.suction.gape_max, w)
    assert closed > 0.5
    assert open_ == 0.0


def test_lip_normal_on_rim_and_inner_face(params):
    m = GeometricPunctureMouth(params)
    g, w = 0.004, 0.015
    on_edge = m.lip_normal(np.array([0.0, g / 2, 0.0]), g, w)
    deep = m.lip_normal(np.array([0.0, g / 2 + 2 * params.tissue.lip_radius, 0.0]), g, w)
    assert np.allclose(on_edge, [0.0, 1.0, 0.0], atol=1e-9)  # 縁の真上: 半径方向
    assert np.allclose(deep, [1.0, 0.0, 0.0], atol=1e-9)  # 口唇の内側面: 前方 e1


def test_hook_frame_is_orthonormal(params):
    m = GeometricPunctureMouth(params)
    t_in = np.array([0.8, 0.6, 0.0])
    for roll in (0.0, 1.0, 2.5):
        e_s, e_n = m.hook_frame(t_in, roll)
        assert np.allclose(e_s, -t_in)
        assert abs(e_s @ e_n) < 1e-12 and np.linalg.norm(e_n) == pytest.approx(1.0)


def test_classify_awase_priority():
    ev = [Event(1.05, "slipped"), Event(1.2, "hooked"), Event(3.0, "tippet_break")]
    assert classify_awase(ev, 1.0, 0.5) == "hooked"
    assert classify_awase(ev, 2.0, 0.5) == "miss"
    assert classify_awase(ev, 2.9, 0.5) == "tippet_break"
