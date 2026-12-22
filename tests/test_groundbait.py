"""バラケ（集魚エサ）の粒子系。"""

import numpy as np

from theawase.core import World
from theawase.core.fish.behavior import HeraState
from theawase.core.groundbait import Groundbait, settling_velocity
from theawase.core.params import CoreParams, EnvParams


def test_settling_velocity_limits():
    """Ferguson & Church (2004): 小さい粒子は Stokes 則、大きい粒子は抗力一定の √(RgD) に比例。"""
    env = EnvParams()
    rho_p = 1100.0
    r = rho_p / env.rho_w - 1.0
    d = np.array([2e-5])
    stokes = r * env.g * d**2 / (18.0 * env.nu_w)
    assert np.allclose(settling_velocity(d, rho_p, env, 18.0, 1.0), stokes, rtol=0.05)
    d = np.array([0.05])
    newton = np.sqrt(r * env.g * d / 0.75)
    assert np.allclose(settling_velocity(d, rho_p, env, 18.0, 1.0), newton, rtol=0.05)
    # 既定の中央粒径 0.4 mm で約 1 cm/s
    assert 0.003 < settling_velocity(np.array([4e-4]), rho_p, env, 18.0, 1.0)[0] < 0.02


def _calm_world(**over):
    w = World(CoreParams().override(over))
    f = w.fish[0]
    f.brain.force_state(HeraState.CRUISE)
    f.brain.cooldown = 1e9
    f.body.pos = f.body.pos + np.array([3.0, 0.0])  # 魚は遠くに置く
    f.home = f.body.pos.copy()
    return w


def test_groundbait_cloud_sinks_below_bara_and_carries_scent():
    """バラケ（上バリ）から粒子が出て下へ沈み、匂いの場はエサの下側にも広がる。食わせはほとんど溶けない。"""
    w = _calm_world()
    d_lower0 = w.baits[1].bait_diameter
    w.run(20.0)
    gb = w.groundbait
    assert gb.count() > 20
    pos = gb.positions()
    up = w.baits[0].pos
    assert np.median(pos[:, 1]) < up[1] - 0.02  # 粒子の群れはバラケより下
    assert w.baits[0].bait_diameter < 0.85 * d_lower0  # バラケは速くほどける（§7.23 で 5 倍から 3 倍に緩めた）
    assert w.baits[1].bait_diameter > 0.97 * d_lower0  # 食わせは持つ
    # 匂いの場は粒子の群れに引かれて下へ伸びる（上下の比が、粒子なしより下に偏る）
    def ratio(world):
        u = world.baits[0].pos
        return world.scent_at(u + np.array([0.0, -0.5, 0.0])) / world.scent_at(u + np.array([0.0, 0.3, 0.0]))

    w.run(10.0)
    w2 = _calm_world(groundbait={"enabled": False})
    w2.run(30.0)
    assert ratio(w) > 1.3 * ratio(w2)


def test_suction_eats_particles_and_nibble_needs_particles():
    """吸い込み中に口へ入った粒子は消える。粒子系があれば、粒子がない所ではサワリの吸い込みをしない。"""
    w = _calm_world()
    w.run(10.0)
    gb = w.groundbait
    f = w.fish[0]
    p0 = gb.positions()[0]
    f.body.pos = p0 - f.body.axis() * (w.params.fish.mouth_offset + 0.004)
    f.body.vel[:] = 0.0
    n0 = gb.count()
    w.baits[0].particle_fraction = 0.0  # 吸い込みの間は新しい粒子を出さない（食べられた数だけを数える）
    assert f.suction.strike(1.0, 1.0)
    for _ in range(300):
        w.step(0.001)
    assert gb.eaten >= 1 and gb.count() <= n0 - gb.eaten
    # 粒子が狙えないとき（エサから遠い粒子しかない）は nibble_particle が None
    far = World(CoreParams())
    assert far.nibble_particle(far.fish[0], far.baits[1]) is None


def test_bara_lasts_between_recast_intervals():
    """静水で待つだけなら、バラケは入門記事の打ち返し間隔（1〜3 分）の間は持ち、3 分までに落ちる（調査メモ §7.23）。"""
    w = World(CoreParams(), with_fish=False)
    b = w.baits[0]
    dt, t, d_60 = 0.05, 0.0, None
    b.vel[:] = 0.0
    b.water_velocity = np.zeros_like(b.vel)
    while b.has_bait and t < 400.0:
        b.dissolve(dt)
        t += dt
        if d_60 is None and t >= 60.0:
            d_60 = b.bait_diameter
    assert d_60 > 0.5 * w.params.bait.diameter
    assert 120.0 < t < 180.0


def test_water_velocity_is_added_once_with_two_fish():
    """2 尾が同じ粒子の近くにいても、水の流れ（全部の魚の合計）は 1 回だけ足す（以前は尾数倍になっていた）。"""
    from types import SimpleNamespace as NS

    p = CoreParams().override({"groundbait": {"eddy_diffusivity": 0.0}})
    gb = Groundbait(p.groundbait, p.env, np.random.default_rng(0))
    gb.release(p.groundbait.parcel_volume, np.array([0.0, -0.5]), 0.0)
    y0 = gb.positions()[0].copy()
    ws = gb.w_s[gb.alive][0]
    fish = [NS(body=NS(pos=np.array([0.01 * k, -0.5])), suction=NS(busy=False)) for k in range(2)]
    dt = p.groundbait.update_interval
    gb.step(dt, fish, lambda pts: np.tile([0.1, 0.0], (len(pts), 1)))
    assert np.allclose((gb.positions()[0] - y0) / dt, [0.1, -ws])
