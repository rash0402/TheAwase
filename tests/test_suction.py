"""吸引摂餌の流体モデル（文書 §3、検証項目 V1〜V4）。"""

import math

import numpy as np
import pytest

from theawase.core.fish.suction import MullerSuction, SuctionPhase, shape_phi, spatial_profile
from theawase.core.params import CoreParams
from theawase.core.tackle import BaitHook


def _suction(p):
    return MullerSuction(p.suction, p.hold, p.expel)


def test_shape_function_peak():
    taus = np.linspace(0, 5, 5001)
    vals = [shape_phi(t, 2.0) for t in taus]
    assert taus[int(np.argmax(vals))] == pytest.approx(1.0, abs=1e-3)
    assert max(vals) == pytest.approx(1.0)
    # ∫Φ(τ;2)dτ = e²/4（文書 §3.2）
    assert np.trapezoid(vals, taus) == pytest.approx(math.e**2 / 4, rel=0.01)


def test_gape_and_flow_peak_times(params):
    """口の開きは t_g、流速は r_p·t_g でピーク（キンギョ: 流速ピークは TTPG の約 175%）。"""
    s = _suction(params)
    s.strike()
    dt, t, g, u = 1e-4, [], [], []
    while s.phase is SuctionPhase.SUCTION:
        s.step(dt)
        t.append(s.t if s.phase is SuctionPhase.SUCTION else params.suction.duration)
        g.append(s.gape())
        u.append(s.flow_speed())
    sp = params.suction
    assert t[int(np.argmax(g))] == pytest.approx(sp.t_peak_gape, abs=1e-3)
    assert t[int(np.argmax(u))] == pytest.approx(sp.flow_peak_ratio * sp.t_peak_gape, abs=1e-3)
    assert max(g) == pytest.approx(sp.gape_max, rel=1e-3)
    assert max(u) == pytest.approx(sp.U_max, rel=1e-3)


def test_v3_spatial_decay(params):
    """V3: 口径の半分で 25±5%、口径 1 つ分で 5±2%（Day et al. 2005）。単調減少・連続。"""
    sp = params.suction
    f = lambda xi: spatial_profile(xi, sp.kappa, sp.window_start, sp.xi_max)
    assert f(0.0) == pytest.approx(1.0)
    assert f(0.5) == pytest.approx(0.25, abs=0.05)
    assert f(1.0) == pytest.approx(0.05, abs=0.02)
    xs = np.linspace(0, sp.xi_max + 0.5, 2000)
    vals = np.array([f(x) for x in xs])
    assert np.all(np.diff(vals) <= 1e-12)  # 単調非増加
    assert np.max(np.abs(np.diff(vals))) < 0.01  # 打ち切りによる不連続なし
    assert f(sp.xi_max) == 0.0


def test_flow_field_points_into_mouth_and_is_forward_biased(params):
    s = _suction(params)
    s.strike()
    for _ in range(60):
        s.step(1e-3)
    mouth, e1 = np.zeros(2), np.array([1.0, 0.0])
    front = s.flow_at(np.array([0.005, 0.0]), mouth, e1)
    side = s.flow_at(np.array([0.0, 0.005]), mouth, e1)
    back = s.flow_at(np.array([-0.005, 0.0]), mouth, e1)
    at_mouth = s.flow_at(np.zeros(2), mouth, e1)
    assert front[0] < 0 and abs(front[1]) < 1e-12  # 口へ向かう
    assert np.linalg.norm(front) > np.linalg.norm(side) > np.linalg.norm(back)
    assert np.linalg.norm(back) < 1e-12
    assert at_mouth[0] == pytest.approx(-s.flow_speed())  # 口元で最大（正則化で e1 方向）


def test_v4_intake_volume_order(params):
    """V4: 取り込み体積が数十 mL の桁（体長で拡大したブルーギル 22–80 mL と同じ桁）。"""
    s = _suction(params)
    s.strike()
    dt, v = 1e-4, 0.0
    while s.phase in (SuctionPhase.SUCTION, SuctionPhase.CLOSING):
        s.step(dt)
        v += s.flow_rate() * dt
    assert 5e-6 < v < 1e-4
    assert v == pytest.approx(16.9e-6, rel=0.05)  # 吸い込みを 0.26 s にする前は 11 mL（調査メモ §7.27）


def test_intake_lasts_as_long_as_carp_and_flow_is_sustained(params):
    """取り込みの長さはコイの実測 0.26 ± 0.04 s（Provini et al. 2022）に入り、流速はピークの後も flow_sustain 倍以上で続く。"""
    s, sp = _suction(params), params.suction
    s.strike()
    dt, t, late = 1e-4, 0.0, []
    while s.phase in (SuctionPhase.SUCTION, SuctionPhase.CLOSING):
        s.step(dt)
        t += dt
        if s.phase is SuctionPhase.SUCTION and t > sp.flow_peak_ratio * sp.t_peak_gape:
            late.append(s.flow_speed())
    assert 0.22 <= t <= 0.30
    assert min(late) >= sp.flow_sustain * sp.U_max
    assert max(-np.diff(late)) < 0.01 * sp.U_max  # ピークのところで跳ばない


def _grad(s, pt, mouth, e1, eps=5e-4):
    ex, ey = np.array([eps, 0.0]), np.array([0.0, eps])
    dx = (s.flow_at(pt + ex, mouth, e1) - s.flow_at(pt - ex, mouth, e1)) / (2 * eps)
    dy = (s.flow_at(pt + ey, mouth, e1) - s.flow_at(pt - ey, mouth, e1)) / (2 * eps)
    return np.column_stack((dx, dy))


def _free_bait(params, d0):
    p = params.override({"bait": {"diameter": 0.004, "density": params.env.rho_w}, "hook": {"mass": 1e-12}})
    s = _suction(p)
    b = BaitHook("b", p.hook, p.bait, True, p.env)
    b.pos = np.array([d0, 0.0, 0.0])  # エサは 3D（魚の面 z = 0）
    return p, s, b


def test_v1_neutral_bait_ingested_in_about_50ms(params):
    """V1: 中性浮力の自由なエサを口の前方 約 1 口径から吸うと、約 50 ms で取り込まれる。
    エサは流れに乗るので抗力はほぼゼロで、圧力勾配力（と加速度反力）が支配する。"""
    p, s, b = _free_bait(params, 0.010)
    mouth, e1 = np.zeros(2), np.array([1.0, 0.0])
    s.strike()
    t, dt = 0.0, 1e-4
    peak = {"pressure_gradient": 0.0, "added_mass_reaction": 0.0, "drag": 0.0}
    while b.pos[0] > 0.0 and t < 0.2:
        s.step(dt)
        a = b.acceleration(np.zeros(2), s.flow_at(b.pos[:2], mouth, e1), dt, _grad(s, b.pos[:2], mouth, e1))
        b.integrate(a, dt)
        t += dt
        for k in peak:
            peak[k] = max(peak[k], abs(b.last_forces[k][0]))
    assert 0.03 < t < 0.08
    assert peak["drag"] < 0.01 * peak["pressure_gradient"]


def test_v2_force_breakdown_on_fixed_bait(params):
    """V2: 固定したエサに働く力は流れの加速度（圧力勾配力＋加速度反力）が支配し、
    両者の比は 1 : C_a = 2 : 1（Holzman et al. 2007 の実測内訳 65.7% / 32.9% と同じ比）。

    注: Holzman らの抗力の割合は 1.4% だが、本モデルの径 4 mm の球では約 2 割になる
    （抗力は d²、加速度項は d³ に比例するため小さなエサほど抗力の割合が増える）。"""
    # ブルーギル相当（Day et al. 2005: TTPG 約 24 ms、流速ピークは最大開口の約 95% の時点; U_max 約 2.5 m/s）
    bluegill = params.override({"suction": {"U_max": 2.5, "t_peak_gape": 0.024, "flow_peak_ratio": 0.95}})
    p, s, b = _free_bait(bluegill, 0.006)
    mouth, e1 = np.zeros(2), np.array([1.0, 0.0])
    s.strike()
    dt, best = 1e-4, None
    while s.phase is SuctionPhase.SUCTION:
        s.step(dt)
        b.acceleration(np.zeros(2), s.flow_at(b.pos[:2], mouth, e1), dt, _grad(s, b.pos[:2], mouth, e1))
        b.vel[:] = 0.0  # 固定
        f = {k: abs(b.last_forces[k][0]) for k in ("pressure_gradient", "added_mass_reaction", "drag")}
        tot = sum(f.values())
        if best is None or tot > best[0]:
            best = (tot, f)
    tot, f = best
    assert f["pressure_gradient"] / f["added_mass_reaction"] == pytest.approx(2.0, rel=1e-6)
    assert (f["pressure_gradient"] + f["added_mass_reaction"]) / tot > 0.75
    assert 1e-3 < tot < 1.0  # ピーク力は mN〜100 mN の桁（エサ径 4 mm）


def test_expel_reverses_flow(params):
    s = _suction(params)
    s.set_holding(True)
    s.phase = SuctionPhase.HOLD
    s.expel()
    us = []
    for _ in range(100):
        s.step(1e-3)
        us.append(s.flow_speed())
    assert min(us) == pytest.approx(-params.expel.U_exp, rel=0.02)
    assert max(us) <= 0.0
