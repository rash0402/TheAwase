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
    assert v == pytest.approx(14.3e-6, rel=0.05)  # 吸い込みを延ばす前は 11 mL（調査メモ §7.27）


def test_intake_duration_and_sustained_flow(params):
    """取り込みは閉口まで約 0.2 s（調査メモ §7.27）続き、流速はピークの後も flow_sustain 倍以上を保つ。"""
    s, sp = _suction(params), params.suction
    s.strike()
    dt, t, late = 1e-4, 0.0, []
    while s.phase in (SuctionPhase.SUCTION, SuctionPhase.CLOSING):
        s.step(dt)
        t += dt
        if s.phase is SuctionPhase.SUCTION and t > sp.flow_peak_ratio * sp.t_peak_gape:
            late.append(s.flow_speed())
    assert t == pytest.approx(0.20, abs=0.005)
    assert min(late) >= sp.flow_sustain * sp.U_max
    assert max(-np.diff(late)) < 0.01 * sp.U_max  # ピークのところで跳ばない


@pytest.mark.parametrize("total", [0.12, 0.20, 0.30])
def test_intake_time_changes_only_the_length(params, total):
    """吸い込みの時間を変えても、立ち上がり（開口・流速のピーク）は同じで、流れも口も跳ばず、長いほど水を多く吸う。"""
    def run(seconds):
        s, dt = _suction(params), 1e-4
        s.set_intake_time(seconds)
        s.strike()
        log = []
        while s.busy:
            s.step(dt)
            log.append((s.flow_speed(), s.gape(), s.flow_rate() * dt))
        return np.array(log)

    ref, log = run(None), run(total)
    assert len(log) * 1e-4 == pytest.approx(total, abs=5e-4)
    n = int((min(total, 0.20) - params.suction.close_time) / 1e-4) - 1
    assert np.array_equal(log[:n], ref[:n])
    assert log[:, 0].max() == pytest.approx(params.suction.U_max, rel=1e-3)  # 最短でも流速のピークに届く
    assert np.abs(np.diff(log[:, 0])).max() < 0.01 * params.suction.U_max
    assert np.abs(np.diff(log[:, 1])).max() < 1e-4
    assert np.sign(log[:, 2].sum() - ref[:, 2].sum()) == np.sign(round(total - 0.20, 6))


def test_intake_time_applies_from_next_strike(params):
    """吸い込みの途中で時間を変えても、その吸い込みは始まったときの長さで終わる。"""
    s = _suction(params)

    def length(change_at=None):
        s.strike()
        n = 0
        while s.busy:
            if n == change_at:
                s.set_intake_time(0.12)
            s.step(1e-3)
            n += 1
        return n * 1e-3

    assert length(change_at=100) == pytest.approx(0.20, abs=0.003)
    assert length() == pytest.approx(0.12, abs=0.003)
    with pytest.raises(ValueError):
        s.set_intake_time(params.suction.close_time)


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
