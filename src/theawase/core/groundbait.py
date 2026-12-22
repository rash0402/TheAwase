"""バラケ（集魚エサ）の粒子系。

上バリのバラケがほどけると、溶けた体積の一部（release_fraction）が粒子になり、残りは匂いとして直接溶ける。
粒子は代表粒子（1 個で多数の実粒子を表す塊、体積 parcel_volume）として持つ。

- 沈降: 終端沈降速度 w_s（Ferguson & Church 2004 の式、C1 = 18、C2 = 1 は自然粒子）。粒子は小さく
  緩和時間が数 ms なので、速度は「水の速度 + 沈降速度 + 乱れによる拡散」とする（慣性は無視）。
      w_s = R g D² / (C1 ν + sqrt(0.75 C2 R g D³)),  R = ρ_p/ρ_w − 1
- 水の速度: 魚の体が押しのける流れと吸い込みの流れ（World.water_velocity）。魚の近くの粒子だけ評価する。
- 乱れによる拡散: ランダムウォーク（拡散係数 eddy_diffusivity）。
- 溶解: 粒子の可溶分は率 k_p で溶けて匂いになる（Saglio ら 1990: コイはアミノ酸の匂いに定位する）。
  匂いの場は、エサと各粒子を湧き出しとする準定常の拡散・減衰場の和（World.scent_at と同じ核）。
- 吸い込まれる: 魚の口（口径の半分以内）に入った粒子は食べられて消える。
- 消滅: 可溶分がほぼ溶けきった（remaining_min 未満）か、出たエサより max_fall 以上沈んだ。

区分: 粒子の大きさ・密度・放出割合はすべて仮置き（placeholder）。沈降式は文献（lit）。
"""

from __future__ import annotations

import math

import numpy as np

from theawase.core.params import EnvParams, GroundbaitParams


def settling_velocity(d: np.ndarray, rho_p: float, env: EnvParams, c1: float, c2: float) -> np.ndarray:
    """Ferguson & Church（2004, J. Sediment. Res. 74:933–937）の終端沈降速度 [m/s]（下向きを正）。"""
    r = rho_p / env.rho_w - 1.0
    if r <= 0.0:
        return np.zeros_like(d)
    rg = r * env.g
    return rg * d**2 / (c1 * env.nu_w + np.sqrt(0.75 * c2 * rg * d**3))


class Groundbait:
    def __init__(self, p: GroundbaitParams, env: EnvParams, rng: np.random.Generator):
        self.p = p
        self.env = env
        self.rng = rng
        n = p.max_parcels
        self.pos = np.zeros((n, 2))
        self.diam = np.zeros(n)
        self.w_s = np.zeros(n)
        self.soluble = np.zeros(n)  # 残りの可溶分（初期体積に対する比 0〜1）
        self.origin_y = np.zeros(n)
        self.alive = np.zeros(n, dtype=bool)
        self._pending = 0.0  # まだ粒子にしていない放出体積 [m^3]
        self._acc_t = 0.0
        self.eaten = 0  # 魚が吸い込んで食べた粒子の数（累計）

    # -- 放出 -------------------------------------------------------------------
    def release(self, volume: float, at: np.ndarray, radius: float) -> None:
        """バラケから volume [m^3] が粒子として出た。parcel_volume ごとに代表粒子を作る。"""
        p = self.p
        self._pending += volume
        while self._pending >= p.parcel_volume:
            self._pending -= p.parcel_volume
            free = np.flatnonzero(~self.alive)
            if free.size == 0:
                return
            i = int(free[0])
            ang = self.rng.uniform(0.0, 2.0 * math.pi)
            self.pos[i] = at + radius * np.array([math.cos(ang), math.sin(ang)])
            d = p.diameter_median * math.exp(p.diameter_log_sigma * self.rng.standard_normal())
            d = min(max(d, p.diameter_min), p.diameter_max)
            self.diam[i] = d
            self.w_s[i] = float(settling_velocity(np.array([d]), p.density, self.env, p.fc_c1, p.fc_c2)[0])
            self.soluble[i] = 1.0
            self.origin_y[i] = at[1]
            self.alive[i] = True

    # -- 時間発展 -----------------------------------------------------------------
    def step(self, dt: float, fish: list, water_velocity) -> None:
        """dt [s] 進める（呼び出し側で間引いてよい。内部で update_interval ごとにまとめて進める）。"""
        p = self.p
        self._acc_t += dt
        if self._acc_t < p.update_interval:
            return
        h = self._acc_t
        self._acc_t = 0.0
        idx = np.flatnonzero(self.alive)
        if idx.size == 0:
            return
        pos = self.pos[idx]
        vel = np.zeros_like(pos)
        vel[:, 1] = -self.w_s[idx]
        # 魚の近くの粒子だけ流れを評価する（体の押しのけ流れは体の半径の数倍で十分小さい）
        # water_velocity は全部の魚の流れの合計なので、どの魚に近くても 1 回だけ足す
        near = np.zeros(len(pos), dtype=bool)
        for f in fish:
            near |= np.hypot(*(pos - f.body.pos).T) < p.flow_radius
        if near.any():
            vel[near] += water_velocity(pos[near])
        if p.eddy_diffusivity > 0.0:
            pos = pos + self.rng.standard_normal(pos.shape) * math.sqrt(2.0 * p.eddy_diffusivity * h)
        pos = pos + vel * h
        self.pos[idx] = pos
        self.soluble[idx] *= math.exp(-p.dissolve_rate * h)
        dead = (self.soluble[idx] < p.remaining_min) | (pos[:, 1] < self.origin_y[idx] - p.max_fall)
        # 口に入った粒子は食べられる（吸い込み中だけ）
        for f in fish:
            if not f.suction.busy:
                continue
            m = f.body.mouth()
            r_in = 0.5 * max(f.suction.gape(), 1e-4)
            got = np.hypot(*(pos - m).T) < r_in
            got &= ~dead
            self.eaten += int(np.count_nonzero(got))
            dead |= got
        self.alive[idx[dead]] = False

    # -- 読み出し -----------------------------------------------------------------
    def scent_sources(self) -> tuple[np.ndarray, np.ndarray]:
        """匂いの湧き出し: 位置と強さ q [kg/s]（可溶分の溶ける速さ × 塊の質量）。"""
        idx = np.flatnonzero(self.alive)
        q = self.p.dissolve_rate * self.soluble[idx] * self.p.parcel_volume * self.p.density * self.p.soluble_fraction
        return self.pos[idx], q

    def positions(self) -> np.ndarray:
        return self.pos[self.alive].copy()

    def nearest_to(self, pt: np.ndarray, radius: float, prefer: np.ndarray | None = None) -> np.ndarray | None:
        """pt から radius 以内の粒子のうち最も近いもの（prefer があれば、その点に近い側を優先）。"""
        idx = np.flatnonzero(self.alive)
        if idx.size == 0:
            return None
        d = np.hypot(*(self.pos[idx] - pt).T)
        ok = d < radius
        if not np.any(ok):
            return None
        cand = idx[ok]
        key = d[ok] if prefer is None else np.hypot(*(self.pos[cand] - prefer).T)
        return self.pos[int(cand[int(np.argmin(key))])].copy()

    def count(self) -> int:
        return int(np.count_nonzero(self.alive))
