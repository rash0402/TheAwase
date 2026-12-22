"""アタリがウキに届く経路（調査レポート「ヘラブナのアタリとウキ挙動」§5、docs/research/atari_float_physics.md）。

後流の渦輪・呼吸の流れ・魚体と糸の接触（2.5D）・喫水線の接触角ヒステリシス・アタリの局面、
ツンの沈みが慣性の式 x ≈ ∬F/m の桁に合うこと。どれもウキへの直結係数は作らず、糸の張力の経路で効く。
"""

import math

import numpy as np
import pytest

from theawase.core import CoreParams, World
from theawase.core.atari import label_series, strike_advice
from theawase.core.plane import FishPlane
from theawase.core.scenarios import bite_ready_world
from theawase.core.wake import WakeField, ring_velocity


# ---------------------------------------------------------------------------
# 渦輪の速度場
# ---------------------------------------------------------------------------
def test_ring_velocity_far_field_center_and_divergence():
    rho, R = 1000.0, 0.03
    c = np.zeros((1, 3))
    imp = np.array([[0.0, 0.0, 1e-3]])
    rad = np.array([R])
    # 中心: 細い渦輪の中心流速 Γ/(2R)、I = ρΓπR²
    u0 = ring_velocity(np.zeros((1, 3)), c, imp, rad, rho)[0]
    gamma = 1e-3 / (rho * math.pi * R**2)
    assert u0 == pytest.approx([0.0, 0.0, gamma / (2 * R)])
    # 遠方: 双極子 1/(4πρ)·[3(I·r̂)r̂ − I]/r³（軸上で 2I/(4πρr³)、横で −I/(4πρr³)）
    r = 1.0
    on_axis = ring_velocity(np.array([[0.0, 0.0, r]]), c, imp, rad, rho)[0]
    side = ring_velocity(np.array([[r, 0.0, 0.0]]), c, imp, rad, rho)[0]
    assert on_axis[2] == pytest.approx(2e-3 / (4 * math.pi * rho * r**3), rel=5e-3)
    assert side[2] == pytest.approx(-1e-3 / (4 * math.pi * rho * r**3), rel=5e-3)
    # 発散ゼロ（中心差分）
    p = np.array([0.012, -0.007, 0.02])
    eps = 1e-6
    div = 0.0
    for k in range(3):
        dp = np.zeros(3)
        dp[k] = eps
        up = ring_velocity((p + dp)[None], c, imp, rad, rho)[0][k]
        um = ring_velocity((p - dp)[None], c, imp, rad, rho)[0][k]
        div += (up - um) / (2 * eps)
    assert abs(div) < 1e-6 * np.linalg.norm(u0) / R


def test_wake_ring_emitted_backwards_then_advects_and_decays():
    p = CoreParams()
    w = World(p)
    f = w.fish[0]
    f.plane = FishPlane(0.0, float(f.body.pos[0]))
    f.body.psi = 0.0
    f.body.vel[:] = [0.1, 0.0]
    wake = WakeField(p.wake, p.fish, p.env.rho_w)
    thrust = np.array([0.02, 0.0])  # +x へ泳ぐ推力
    period = 0.5 / wake.tail_beat_frequency(0.1)
    h = 1e-3
    for _ in range(int(period / h) + 2):
        wake.accumulate(f, thrust, h)
    assert len(wake.rings) == 1
    ring = wake.rings[0]
    assert ring.impulse[0] < 0.0  # 水に渡した運動量は後ろ向き
    assert ring.impulse[0] == pytest.approx(-0.02 * period, rel=0.02)
    assert ring.center[0] < f.body.pos[0]  # 尾の位置
    x0, i0 = ring.center[0], ring.impulse[0]
    wake.step(1.0)
    assert ring.center[0] < x0  # 自己誘起速度で後ろへ進む
    assert ring.impulse[0] == pytest.approx(i0 * math.exp(-1.0 / p.wake.decay_time))


def test_wake_reaches_line_drag_and_can_be_disabled():
    """渦輪の流れはハリスの抗力と水の速度に入る（wake.enabled=False で入らない）。"""
    for enabled in (True, False):
        w = World(CoreParams().override({"wake": {"enabled": enabled}}))
        f = w.fish[0]
        f.body.vel[:] = 0.0
        f.body.pos = np.array([5.0, -3.0])  # 魚体の流れは届かない遠く
        f.plane = FishPlane(0.0, 5.0)
        mid = 0.5 * (w.sinker.pos + w.baits[1].pos)
        if enabled:
            w.wake.rings.append(type("R", (), {})())  # 形だけ置いて直後に差し替える
            w.wake.rings.clear()
            from theawase.core.wake import VortexRing
            w.wake.rings.append(VortexRing(np.array([mid[0] - 0.05, mid[1], 0.0]), np.array([2e-3, 0.0, 0.0]), 0.03, 2e-3))
            w.wake._arrays = None
        u = w.water_velocity(mid)
        z = np.zeros(2)
        da, db = w._morison(w.harisu["lower"], z, z, w.sinker.pos, w.baits[1].pos)
        if enabled:
            assert u[0] > 1e-3
            assert np.linalg.norm(da) + np.linalg.norm(db) > 0.0
        else:
            assert np.linalg.norm(u) < 1e-6


def test_respiration_pulls_water_into_mouth():
    w = World(CoreParams())
    f = w.fish[0]
    f.body.vel[:] = 0.0
    m = f.body.mouth()
    ahead = m + 0.02 * f.body.axis()
    q = w.wake.respiration_rate(0.3)
    assert q > 0.0
    u = w.wake.respiration_velocity3(np.array([[ahead[0], ahead[1], 0.0]]), f, 0.3)[0]
    # 口の前の水は口へ向かう（マイクロメートル/秒〜mm/s の桁）
    toward = -f.plane.vec(f.body.axis())
    assert float(u @ toward) > 0.0
    assert np.linalg.norm(u) < 5e-3


# ---------------------------------------------------------------------------
# 魚体と糸の接触（2.5D）
# ---------------------------------------------------------------------------
def _fish_across_lower_harisu(w, lateral: float = 0.0):
    """下バリのハリスの中ほどを、魚体が横切る位置に置く（魚の面 = 竿の面）。"""
    f = w.fish[0]
    pa, pb = w.sinker.pos, w.baits[1].pos
    mid = 0.5 * (pa + pb)
    f.plane = FishPlane(0.0, float(mid[0]))
    f.body.psi = 0.0
    f.body.omega = 0.0
    f.body.vel[:] = 0.0
    f.body.pos = mid[:2] + np.array([lateral, 0.0])
    return f


def test_contact_detour_lengthens_harisu_and_emits_touch():
    w = World(CoreParams())
    f = _fish_across_lower_harisu(w)
    pa, pb = w.sinker.pos.copy(), w.baits[1].pos.copy()
    hit = w._contact_detour(pa, pb)
    assert hit is not None
    q, fish, vq, lam, xi = hit
    assert fish is f and lam > 0.0
    # 押し出した点は楕円体の表面（体長方向の半軸 0.175 m の中で、糸に垂直に体高/2 以上ずれる）
    assert abs(q[0] - pa[0]) == pytest.approx(lam, rel=1e-6)
    assert lam >= 0.5 * w.params.fish.body_depth * 0.5
    ext = {f.name: []}
    w._contact_used = set()
    t = w.harisu["lower"]
    fa, fb = w._tether_force(t, "lower", pa, np.zeros(2), pb, np.zeros(2), ext)
    straight = w.harisu["lower"].stiffness * max(np.linalg.norm(pb - pa) - t.rest_length, 0.0)
    assert t.tension > straight + 1e-3
    assert ext[f.name]  # 反力は魚へ
    assert any(e.kind == "line_touch" for e in w.events)
    # 接触しない設定
    w2 = World(CoreParams().override({"contact": {"enabled": False}}))
    _fish_across_lower_harisu(w2)
    assert w2._contact_detour(w2.sinker.pos, w2.baits[1].pos) is None


def test_fish_swimming_through_harisu_pulls_float_down():
    """魚体がハリスを横切ると、糸が体の脇を回って張り、ウキが数目盛り引き込まれる（イトズレ型）。"""
    w = World(CoreParams().override({"contact": {"front_alarm_prob": 0.0}}))
    w.run(1.0)
    f = w.fish[0]
    f.brain.force_state(type(f.brain.state).CRUISE)
    f.brain.cooldown = 1e9
    h0 = w.float.exposure_marks()
    mid = 0.5 * (w.sinker.pos + w.baits[1].pos)
    v = 0.10
    start = mid[:2] + np.array([-0.35, 0.0])
    f.plane = FishPlane(0.0, float(mid[0]))
    hs = []
    for k in range(int(7.0 / v / 1e-3) // 1):
        t = k * 1e-3
        f.body.psi, f.body.omega = 0.0, 0.0
        f.body.pos = start + np.array([v * t, 0.0])
        f.body.vel[:] = [v, 0.0]
        w.step(1e-3)
        hs.append(w.float.exposure_marks())
        if f.body.pos[0] > mid[0] + 0.35:
            break
    drop = h0 - min(hs)
    assert drop > 1.0, drop  # 1 目盛り以上引き込まれる
    kinds = [e.kind for e in w.events]
    assert "line_touch" in kinds and "line_release" in kinds
    assert w.guard_trips == 0


# ---------------------------------------------------------------------------
# 喫水線の接触角ヒステリシス（メニスカスの不感帯）
# ---------------------------------------------------------------------------
def _settle_offset(hyst: float) -> tuple[float, float]:
    p = CoreParams().override({"float": {"meniscus_hysteresis": hyst}})
    ref = World(p, with_fish=False)
    ref.run(6.0)
    w = World(p, with_fish=False)
    w.float.pos = w.float.pos - 0.008 * w.float.axis()  # 0.8 目盛り押し下げて離す
    w.run(6.0)
    r_wl = w.float.r[int(np.searchsorted(w.float.s1, w.float.waterline_s()))]
    k = p.env.rho_w * p.env.g * math.pi * r_wl**2
    f_h = p.env.surface_tension * 2 * math.pi * r_wl * hyst
    return abs(w.float.exposure_length() - ref.float.exposure_length()), f_h / k


def test_meniscus_hysteresis_leaves_a_dead_zone():
    off0, _ = _settle_offset(0.0)
    off, band = _settle_offset(0.2)
    assert off0 < 1e-3  # ヒステリシスなしならほぼ元の目盛りへ戻る
    assert off > off0  # ヒステリシスがあると途中で止まる
    assert off <= band * 1.05 + 1e-4  # 止まる幅は F_h / k まで


# ---------------------------------------------------------------------------
# アタリの局面・直前の停止
# ---------------------------------------------------------------------------
def test_atari_phase_pre_still_and_advice():
    dt = 0.005
    ts = np.arange(0.0, 14.0, dt)
    h = 13.0 - 3.0 * np.clip(ts / 3.0, 0.0, 1.0)  # 3 s で 3 目盛りなじむ
    m = (ts >= 1.5) & (ts < 2.0)
    h[m] -= np.clip((ts[m] - 1.5) / 0.1, 0.0, 1.0) * 1.2  # なじみ途中のツン
    h[ts >= 2.0] = np.maximum(h[ts >= 2.0], 10.0)
    m = ts >= 6.0
    h[m] -= np.clip((ts[m] - 6.0) / 0.1, 0.0, 1.0) * 1.5  # なじみ切り後、止まっていたウキのツン
    h[ts >= 6.6] = 10.0
    m = ts >= 8.0
    h[m] += np.clip((ts[m] - 8.0) * 0.2, 0.0, 1.2)  # 戻し（エサがほどける）
    m = ts >= 12.0
    h[m] -= np.clip((ts[m] - 12.0) / 0.1, 0.0, 1.0) * 1.2  # 戻し中のツン
    ev = [e for e in label_series(ts, h, h0=13.0, fall_until=0.5) if e.label == "tsun"]
    assert len(ev) == 3, [(e.t, e.phase) for e in ev]
    early, settled, rising = ev
    assert early.phase == "なじみ途中" and early.advice == "見送り"
    assert settled.phase == "なじみ切り後" and settled.pre_still is True and settled.advice == "合わせ"
    assert rising.phase == "戻し中" and rising.advice == "合わせ"
    assert early.pre_still is False  # なじみで沈み続けていた
    assert strike_advice("keshikomi", "落下") == "即アワセ"
    assert strike_advice("sawari", "なじみ切り後") == "見送り"


# ---------------------------------------------------------------------------
# ツンの沈みは慣性で決まる（§1.3）
# ---------------------------------------------------------------------------
@pytest.mark.slow
def test_tsun_sink_matches_inertial_estimate():
    """取り込み直後 T = 0.15 s のウキの沈み x を慣性だけで起こすのに要る力 F = 2 m x / T² が、
    咥えたエサのハリス張力の山と同じ桁にある（§1.3: 0.15 s では浮力の復元と抵抗より慣性が効く）。

    m はウキ（軸方向の付加質量込み）とオモリ（付加質量込み）。ウキ〜オモリの糸は硬いので一体で動く。
    張力は向きが鉛直から外れ、山は短いので、F ≤ 張力の山 ≤ 15 F を見る。
    """
    T = 0.15
    checked = 0
    for seed in range(4):
        w = bite_ready_world(CoreParams().override({"groundbait": {"enabled": False}}), seed=seed)
        n0 = len(w.events)
        cap, y0, ys, peak = None, None, [], 0.0
        for _ in range(4000):
            y_before = w.float.top_point()[1]
            w.step(1e-3)
            if cap is None:
                ev = [e for e in w.events[n0:] if e.kind == "capture"]
                if ev:
                    cap, y0, t0 = ev[0].detail["bait"], y_before, w.t
            if cap is not None:
                ys.append(w.float.top_point()[1] - y0)
                peak = max(peak, w.harisu[cap].tension)
                if w.t - t0 >= T:
                    break
        if cap is None:
            continue
        x = -min(ys)
        if x < 0.003:  # 0.3 目盛り未満の取り込みはツンではない
            continue
        m = w.float.axial_mass + w.sinker.effective_mass()
        f_req = 2.0 * m * x / T**2
        assert f_req <= peak <= 15.0 * f_req, (seed, x, f_req, peak)
        checked += 1
    assert checked >= 2


@pytest.mark.slow
def test_crowding_brings_line_touches():
    """寄りの密度（fish.count）を上げると、体が糸に触れる出来事が出る（1 尾では出ない）。§3 の検証項目。

    接触は魚の動きしだいで、6 尾・15 s で出るのは 12 シード中 4 シード（2026-12-22）。仕掛けを 3D にし、匂いと狙いを
    3D の距離で測るようにした後は 12 シード中 2 シード（5, 8）、バラケの溶ける速さを 6 割にした後は 7, 8, 11 など 3〜4 シード。以前はシード 0〜3 のうち
    2 つで出ていたが、体の脇にある糸を途中から押し出す瞬間移動（§7.22）を数えたものだったので、シードを取り直した。
    魚の行動を直した後（§7.26）も 12 シード中 4 シード（0, 1, 4, 11）で割合は変わらず、出るシードだけが入れ替わった。
    どの接触も押しのけ量ほぼ 0 から始まる（始まらなければ糸が瞬間移動している。実測は 0.3 mm 未満、§7.24）。
    """
    def touches(count, seed, seconds=15.0):
        w = World(CoreParams().override({"fish": {"count": count}, "sim": {"seed": seed}}))
        detour, last, onset = w._contact_detour, {}, []

        def watch(pa, pb, key=None):
            hit = detour(pa, pb, key)
            name = None if hit is None else hit[1].name
            if name is not None and last.get(key) is None:  # 触れている魚どうしの入れ替わりは除く（経路の長さは連続）
                onset.append(hit[3])
            last[key] = name
            return hit

        w._contact_detour = watch
        w.run(seconds)
        assert w.guard_trips == 0
        assert all(lam < 5e-4 for lam in onset), onset
        return sum(e.kind == "line_touch" for e in w.events)

    assert touches(1, 2) == 0
    touches(6, 5)  # 糸が跳ばないことだけを見る（以前は横腹に触れた糸が 4.4 mm 跳んでいたシード）
    # 1 は以前、上下のハリスが 14〜53 mm 瞬間移動していたシード
    assert sum(touches(6, seed) > 0 for seed in (0, 1, 4, 11)) >= 2
