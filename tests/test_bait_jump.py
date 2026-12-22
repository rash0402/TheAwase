"""エサ・ハリが急に跳ねない（2026-12-22 の報告「上バリのバラケが急に上へ動く」の再現テスト）。

原因は 3 つあり、いずれも力の上限ではなく欠けていた物理・経路の誤りを直した（調査メモ §7.22）。
"""

import math

import numpy as np
import pytest

from theawase.core.hooking import HookPhase, MouthContents, MouthOutcome
from theawase.core.params import CoreParams
from theawase.core.plane import FishPlane
from theawase.core.world import World


def _held_hook(eye, lam_rate, slack):
    """閉じた口の中に、エサから抜けたハリ（SLIDING）だけがある状態を作る。slack [m] だけハリスがたるむ。"""
    w = World(CoreParams())
    f, b = w.fish[0], w.baits[0]
    f.body.pos = np.array([0.0, -1.5])
    f.body.vel[:] = 0.0
    f.body.psi = f.body.omega = 0.0
    f.plane = FishPlane(0.0, 0.0)
    f.held = b
    f.suction.set_holding(True)
    f.suction.strike(1.0)
    for _ in range(2000):
        f.suction.step(1e-3)
    assert f.suction.phase.value == "hold"
    mc = MouthContents(bait=b, depth=0.004, lateral=0.0, roll=0.0)
    mc.phase = HookPhase.SLIDING
    mc.eye = np.array(eye, float)
    mc.lam_rate = lam_rate
    f.mouth_state = mc
    tether = w.harisu["upper"]
    # ハリスが口裂の上縁で折れて真上へ張る経路の長さから、オモリの位置を決める
    m = f.body.mouth()
    q = np.array([0.0, 0.5 * f.suction.gape()])
    inner = math.hypot(*(q - mc.eye[:2]))
    sinker = m + q + np.array([0.0, tether.rest_length - inner - slack])
    return w, f, mc, tether, sinker


def test_rebounding_hook_stays_in_mouth():
    """唇に跳ね返されて奥へ戻るハリは口腔の中で止まる（以前は毎秒 0.2〜0.7 m のまま口の外へ飛び続けた）。"""
    w, f, mc, tether, sinker = _held_hook([-0.004, 0.0015, 0.0], -0.3, 0.05)
    cav = w.params.suction
    limit = math.hypot(cav.cavity_length, cav.cavity_radius) + w.params.hook.shank_length
    for _ in range(1000):
        res = w.mouth_model.step(f, mc, tether, sinker, np.zeros(2), 1e-3)
        assert res.outcome is MouthOutcome.NONE
        assert math.hypot(*(res.eye_world - f.body.mouth())) < limit
    assert abs(mc.lam_rate) < 0.01


def test_tension_follows_line_path_around_lip():
    """口裂の縁で折れたハリスの張力は 目→縁→オモリ の経路の長さで決まり、ハリが縁へ寄るほど緩む。

    以前は目とオモリの直線距離で測っていたので、折れた糸が張っていても張力が 0 になり、
    逆にハリが縁へ寄ってオモリから遠ざかると張力が自分で増えてハリを弾き飛ばしていた。
    """
    w, f, mc, tether, sinker = _held_hook([-0.0005, 0.007, 0.0], 0.0, -5e-4)  # 経路で 0.5 mm 伸ばす
    tension = []
    for _ in range(50):  # ハリは軽く 1 ms 以内に緩むので、口内の刻みごとに見る
        res = w.mouth_model.step(f, mc, tether, sinker, np.zeros(2), w.params.sim.dt_strike)
        if res.outcome is not MouthOutcome.NONE or mc.phase is not HookPhase.SLIDING or mc.eye[0] >= 0.0:
            break
        tension.append(res.tension)
    assert tension[0] == pytest.approx(5e-4 * tether.stiffness, rel=0.5)
    assert all(b <= a + 1e-9 for a, b in zip(tension, tension[1:]))


def test_first_touch_of_line_starts_from_zero_push():
    """魚がどの向きから近づいても、触れた瞬間に糸が体の反対側や体高の側へ瞬間移動しない。

    横腹に触れた糸は押し出さず、体の脇を滑っているとみなす（side_normal_cos、§7.24）。
    """
    w = World(CoreParams())
    w.t = 10.0
    f = w.fish[0]
    pa, pb = w.sinker.pos.copy(), w.baits[1].pos.copy()
    mid = 0.5 * (pa + pb)
    rng = np.random.default_rng(3)
    touched = beside = 0
    for _ in range(60):
        f.plane = FishPlane(rng.uniform(-1.2, 1.2), float(mid[0] + rng.uniform(-0.1, 0.1)))
        f.body.psi = rng.uniform(-0.6, 0.6)
        y = mid[1] + rng.uniform(-0.1, 0.1)
        w._beside.clear()
        for x in np.arange(-0.4, 0.4, 2e-4):
            f.body.pos = np.array([mid[0] + x, y])
            hit = w._contact_detour(pa, pb, "lower")
            if hit is not None:
                assert hit[3] < 5e-4, (f.plane.yaw, f.body.psi, hit[3])
                touched += 1
                break
            if w._beside:
                beside += 1
                break
    assert touched > 20
    assert 0 < beside < touched


def test_line_beside_body_is_not_pushed_when_grace_ends():
    """吐いた直後から体と重なっている糸は、猶予が切れた瞬間に押し出さない。いったん離れれば接触に戻る。"""
    w = World(CoreParams())
    f = w.fish[0]
    pa, pb = w.sinker.pos.copy(), w.baits[1].pos.copy()
    mid = 0.5 * (pa + pb)
    f.plane = FishPlane(0.0, float(mid[0]))
    f.body.psi = 0.0
    f.body.pos = mid[:2].copy()
    w._released_at[("lower", f.name)] = w.t
    assert w._contact_detour(pa, pb, "lower") is None
    w.t += w.params.contact.release_grace + 0.01
    assert w._contact_detour(pa, pb, "lower") is None
    f.body.pos = mid[:2] + np.array([1.0, 0.0])  # いったん離れる
    assert w._contact_detour(pa, pb, "lower") is None
    f.body.pos = mid[:2].copy()
    assert w._contact_detour(pa, pb, "lower") is not None


@pytest.mark.slow
@pytest.mark.parametrize("seed", [14])
def test_bait_in_mouth_stays_with_fish(seed):
    """自然な寄りの 1 投: 咥えられたエサが魚の口から離れていかない（以前は 3.7 秒で約 0.9 m 離れた）。

    仕掛けを 3D にした後（2026-12-22）はシード 9 で 8.6 s までに咥えないので、5.8 s から咥えるシード 14 を使う。
    """
    w = World(CoreParams().override({"sim": {"seed": seed}}))
    w.set_activity(0.5)
    held = 0
    while w.t < 8.6:
        w.step()
        for f in w.fish:
            if f.held is not None:
                held += 1
                assert np.linalg.norm(f.held.pos - w.mouth3(f)) < 0.05
    assert held > 0
