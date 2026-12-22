"""流体の経験式・糸・竿の単体検証。"""

import math

import numpy as np
import pytest

from theawase.core import fluid
from theawase.core.line import Tether
from theawase.core.params import CoreParams, RodParams
from theawase.core.rod import Rod


def test_sphere_cd_limits():
    # Stokes 域で 24/Re に漸近、Re=1e3 付近で約 0.47
    assert fluid.sphere_cd(0.01) == pytest.approx(24 / 0.01, rel=0.01)
    assert fluid.sphere_cd(1e3) == pytest.approx(0.47, abs=0.03)


def test_cylinder_cd_monotone():
    re = np.array([1.0, 10.0, 100.0, 1e4])
    cd = fluid.cylinder_cd(re)
    assert np.all(np.diff(cd) < 0) and cd[-1] == pytest.approx(1.0, abs=0.05)


def test_tether_slack_and_stiffness():
    p = CoreParams().line
    t = Tether.make("t", p.E, p.tippet_diameter, 0.45, 0.0, 1e-3, p.tippet_break)
    assert t.stiffness == pytest.approx(p.E * math.pi * (p.tippet_diameter / 2) ** 2 / 0.45)
    a, b = np.zeros(2), np.array([0.0, -0.44])
    assert np.allclose(t.force_on_a(a, np.zeros(2), b, np.zeros(2)), 0.0)  # たるみ: 張力ゼロ
    b = np.array([0.0, -0.46])
    f = t.force_on_a(a, np.zeros(2), b, np.zeros(2))
    assert f[1] < 0 and t.tension == pytest.approx(t.stiffness * 0.01)


def test_tether_breaks_above_breaking_load():
    t = Tether("t", 1.0, 1000.0, 0.0, 5.0)
    t.force_on_a(np.zeros(2), np.zeros(2), np.array([1.01, 0.0]), np.zeros(2))
    assert t.check_break() and t.broken
    assert np.allclose(t.force_on_a(np.zeros(2), np.zeros(2), np.array([2.0, 0.0]), np.zeros(2)), 0.0)


def test_rod_free_vibration_frequency():
    """竿先の自由振動の周期が f1 に一致する（減衰小）。"""
    rp = RodParams(zeta=0.0)
    rod = Rod(rp)
    rod.beta = rod.hand_angle + 0.01
    dt, ts, prev = 1e-4, [], rod.bend
    t = 0.0
    while len(ts) < 4:
        rod.integrate(rod.angular_acceleration(np.zeros(2)), dt)
        t += dt
        if prev > 0 >= rod.bend:
            ts.append(t)
        prev = rod.bend
    period = np.mean(np.diff(ts))
    assert 1 / period == pytest.approx(rp.f1, rel=0.01)


def test_rod_tip_lags_hand():
    """手元を急に立てると、竿先は遅れて追従し、最後は手元の角度に収束する。"""
    rod = Rod(RodParams())
    a1 = rod.hand_angle + 0.2
    rod.set_hand(rod.pivot, a1, np.zeros(2), 0.0)
    dt = 1e-3
    for _ in range(int(0.02 / dt)):
        rod.integrate(rod.angular_acceleration(np.zeros(2)), dt)
    assert rod.beta < a1 - 0.1  # 20 ms ではまだ遅れている
    for _ in range(int(10.0 / dt)):
        rod.integrate(rod.angular_acceleration(np.zeros(2)), dt)
    assert rod.beta == pytest.approx(a1, abs=1e-3)


def test_rod_tip_water_drag_opposes_motion():
    """穂先の水中部分の抵抗: 動きに逆らうトルクで、穂先が水上なら 0、竿径 0 なら無効。"""
    import dataclasses

    from theawase.core import World
    from theawase.core.params import CoreParams

    w = World(CoreParams())
    rod = w.rod
    assert rod.tip()[1] < 0.0  # 既定の構えで穂先は水中
    rod.beta_dot = 0.5
    up = rod.water_torque()
    rod.beta_dot = -0.5
    down = rod.water_torque()
    assert up < 0.0 < down and abs(up + down) < 1e-9
    rod.beta = 0.3  # 穂先を水上へ
    rod.beta_dot = 0.5
    assert rod.water_torque() == 0.0
    rod.p = dataclasses.replace(rod.p, tip_diameter=0.0)
    rod.beta = rod.hand_angle
    assert rod.water_torque() == 0.0


def _sink_speed(cd_of_re, d, rho_line, rho_w=1000.0, nu=1.0e-6, g=9.81):
    """水平に置いた糸の終端沈降速度（見かけ重量 = 法線抗力 を不動点反復で解く）。"""
    w = (rho_line - rho_w) * g * math.pi * d * d / 4.0
    v = 0.005
    for _ in range(200):
        v = math.sqrt(w / (0.5 * rho_w * float(cd_of_re(v * d / nu)) * d))
    return v


def test_line_cd_low_re_matches_cylinder_theory():
    """沈む道糸の C_D: 低 Re では円柱の理論・実測（Lamb / Tritton 1959）に合い、アワセの速さでは山邉らの式。"""
    p = CoreParams().line
    a, b = p.main_cd_coeff, p.main_cd_exponent
    # アワセの速さ（Re ≳ 30）では山邉らの式そのもの
    assert fluid.line_cd(100.0, a, b) == pytest.approx(a * 100.0**b)
    # 沈降の速さ: Lamb の低 Re 理論 C_D = 8π / (Re (1/2 − γ − ln(Re/8)))
    lamb = lambda re: 8 * math.pi / (re * (0.5 - 0.5772 - math.log(re / 8.0)))
    d = p.main_diameter
    v_model = _sink_speed(lambda re: fluid.line_cd(re, a, b), d, p.main_density)
    v_lamb = _sink_speed(lamb, d, p.main_density)
    assert v_model == pytest.approx(v_lamb, rel=0.15)  # 約 5 mm/s
    # 下限なし（山邉らの式の外挿）だと約 1.8 倍速く沈んでしまう
    v_old = _sink_speed(lambda re: fluid.line_cd(max(re, 1.0), a, b, white_floor=False), d, p.main_density)
    assert v_old > 1.5 * v_lamb


def test_fish_flow_reaches_harisu_drag():
    """糸の抗力は魚の流れに対する相対速度で決まる（調査レポート「ヘラブナのアタリとウキ挙動」§2.3）。

    止まったハリスの脇を魚が泳ぐと、体の双極子流でハリスが押される。tether_water_flow=False なら静水なので 0。
    Re 依存の C_D（低 Re で大きい）は一定値 1.2 より抗力が大きい。
    """
    from theawase.core import World

    def drag_with(**line):
        w = World(CoreParams().override({"line": line}))
        tether = w.harisu["lower"]
        pa, pb = w.sinker.pos.copy(), w.baits[1].pos.copy()
        f = w.fish[0]
        f.body.pos = 0.5 * (pa + pb)[:2] + np.array([f.body.sphere_radius + 0.03, 0.0])  # 中点の 3 cm 脇
        f.body.vel = np.array([-0.10, 0.0])  # 糸へ向かって 10 cm/s
        z = np.zeros(2)
        da, db = w._morison(tether, z, z, pa, pb)
        return np.linalg.norm(da) + np.linalg.norm(db), w.water_velocity_many(np.array([0.5 * (pa + pb)]))[0]

    full, u_mid = drag_with()
    assert np.linalg.norm(u_mid) > 1e-3  # 中点で 1 mm/s 以上の流れ
    assert full > 0.0
    still, _ = drag_with(tether_water_flow=False)
    assert still == 0.0
    const_cd, _ = drag_with(tether_cd_re=False)
    assert full > 2.0 * const_cd


def test_water_velocity_many_matches_pointwise():
    from theawase.core import World

    w = World(CoreParams())
    f = w.fish[0]
    f.body.vel = np.array([0.05, -0.02])
    f.suction.strike()
    for _ in range(5):
        f.suction.step(1e-3)
    pts = f.body.mouth() + np.array([[0.005, 0.0], [0.02, 0.01], [0.0, -0.05], [0.3, 0.2]])
    many = w.water_velocity_many(pts)
    for p, u in zip(pts, many):
        np.testing.assert_allclose(u, w.water_velocity(p), atol=1e-12)
