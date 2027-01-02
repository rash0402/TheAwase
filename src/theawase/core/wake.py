"""魚が泳ぐと残す後流（渦輪）と、呼吸の流れ。

調査レポート「ヘラブナのアタリとウキ挙動」§2.3, §2.5, §5-3, §5-10（docs/research/atari_float_physics.md）。

後流［学術→モデル］
    コイは尾の半周期ごとに渦輪を 1 つ出す（Wu et al. 2007, doi:10.1242/jeb.001842）。胸びれでも中心に
    噴流を持つ渦輪が出る（Drucker & Lauder 1999, doi:10.1242/jeb.202.18.2393）。キンギョの後流は少なくとも
    30 s 構造を保つ（Hanke et al. 2000, doi:10.1242/jeb.203.7.1193）。
    ここでは、魚が推力として水に渡した運動量 J = −∫F_thrust dt を尾の半周期ごとにまとめ、尾の位置に
    インパルス I = J の渦輪として置く。渦輪の速度場は、ベクトルポテンシャル A = (I × r)/(4πρ s³)
    （s² = r² + R²）の回転 u = ∇ × A とする:

        u = 1/(4πρ) · [ I (2/s³ − 3r²/s⁵) + 3 (I·r) r / s⁵ ]

    遠方（r ≫ R）では渦輪の双極子場 1/(4πρ)·[3(I·r̂)r̂ − I]/r³ に一致し、中心では細い渦輪の中心流速
    Γ/(2R)（I = ρΓπR²）に一致する。どこでも発散ゼロ。
    渦輪は自分の誘起速度 U = Γ/(4πR)·(ln(8R/a) − 1/4)（Kelvin の公式、核半径 a）で I の向きに進み、
    インパルスは時定数 τ で指数的に減衰する（粘性・乱れによる散逸の仮置き）。
    尾の振動数は Strouhal 数 St = f·A/U（A は尾の振幅）から f = St·U/A とし、下限・上限で切る
    （止まっている魚もひれを動かして姿勢を保つ）。

呼吸［学術→モデル］
    コイの安静時換気は 19 ℃で 21.8 回/分（Moffitt & Crawshaw 1983）、1 回換気量は約 2〜3 ml
    （Kłyszejko et al. 2003、200〜300 g の個体）。口を吸い込み口（点の吸い込み）、鰓蓋を吹き出し口
    （点の湧き出し）とし、流量 Q(t) = V f (1 − cos 2πft)（平均 V f）を与える。吸い込みの最中は除く。

座標: 渦輪は 3D（竿の面が z = 0, plane.py）で持ち、竿の面の点 (x, y, 0) での (u_x, u_y) を返す。
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from functools import lru_cache

import numpy as np


def ring_velocity(points3: np.ndarray, centers3: np.ndarray, impulses3: np.ndarray, radii: np.ndarray,
                  rho: float) -> np.ndarray:
    """渦輪群が点群に誘起する速度 (n, 3)。points3 (n, 3), centers3/impulses3 (m, 3), radii (m,)。"""
    if len(centers3) == 0:
        return np.zeros((len(points3), 3))
    r = points3[:, None, :] - centers3[None, :, :]  # (n, m, 3)
    r2 = np.einsum("nmk,nmk->nm", r, r)
    s2 = r2 + radii[None, :] ** 2
    inv_s3 = s2 ** -1.5
    inv_s5 = inv_s3 / s2
    i_dot_r = np.einsum("nmk,mk->nm", r, impulses3)
    a = 2.0 * inv_s3 - 3.0 * r2 * inv_s5  # (n, m)
    u = a[:, :, None] * impulses3[None, :, :] + (3.0 * i_dot_r * inv_s5)[:, :, None] * r
    return u.sum(axis=1) / (4.0 * math.pi * rho)


def point_source_velocity(points3: np.ndarray, src3: np.ndarray, q: float, r_min: float) -> np.ndarray:
    """流量 q [m³/s] の点の湧き出し（q < 0 で吸い込み）の速度 (n, 3)。r < r_min は r_min で頭打ち。"""
    r = points3 - src3[None, :]
    d = np.maximum(np.sqrt(np.einsum("nk,nk->n", r, r)), r_min)
    return (q / (4.0 * math.pi)) * r / d[:, None] ** 3


@dataclass
class VortexRing:
    center: np.ndarray  # 3D [m]
    impulse: np.ndarray  # 3D [N s]（= 水に渡した運動量）
    radius: float  # [m]
    i0: float  # 放出時の |I|
    age: float = 0.0


@dataclass
class FishWakeState:
    """魚ごとの、まだ渦輪にしていない運動量と経過時間。"""

    j: np.ndarray = field(default_factory=lambda: np.zeros(2))  # 魚の面の 2D [N s]
    t: float = 0.0


class WakeField:
    def __init__(self, wp, rho: float):
        self.p = wp
        self.rho = rho
        self.rings: list[VortexRing] = []
        self._state: dict[str, FishWakeState] = {}
        self._arrays = None  # (centers, impulses, radii) のキャッシュ

    # ------------------------------------------------------------------
    def tail_beat_frequency(self, speed: float, length: float) -> float:
        p = self.p
        amp = p.tail_amplitude_ratio * length
        f = p.strouhal * speed / max(amp, 1e-6)
        return min(max(f, p.min_beat_frequency), p.max_beat_frequency)

    def ring_radius(self, body_depth: float) -> float:
        return self.p.ring_radius_ratio * body_depth

    def accumulate(self, fish, thrust: np.ndarray, h: float) -> None:
        """魚の推力 thrust（魚の面の 2D, [N]）を 1 刻みぶん積み、尾の半周期に達したら渦輪を放出する。"""
        if not self.p.enabled:
            return
        st = self._state.setdefault(fish.name, FishWakeState())
        st.j -= thrust * h
        st.t += h
        fp = fish.params.fish
        speed = math.hypot(*fish.body.vel)
        if st.t < 0.5 / self.tail_beat_frequency(speed, fp.length):
            return
        j = st.j
        st.j, st.t = np.zeros(2), 0.0
        mag = math.hypot(j[0], j[1])
        if mag < self.p.min_impulse:
            return
        b = fish.body
        tail = b.pos - 0.5 * fp.length * b.axis()
        ring = VortexRing(fish.plane.point(tail), fish.plane.vec(j), self.ring_radius(fp.body_depth), mag)
        self.rings.append(ring)
        if len(self.rings) > self.p.max_rings:
            self.rings = self.rings[-self.p.max_rings:]
        self._arrays = None

    def step(self, h: float) -> None:
        """渦輪の自己誘起の前進と、インパルスの減衰。"""
        if not self.rings:
            return
        p = self.p
        decay = math.exp(-h / p.decay_time)
        log_term = math.log(8.0 / p.core_ratio) - 0.25
        keep = []
        for r in self.rings:
            r.age += h
            r.impulse *= decay
            mag = math.sqrt(float(r.impulse @ r.impulse))
            if mag < p.drop_fraction * r.i0:
                continue
            gamma = mag / (self.rho * math.pi * r.radius**2)
            u_self = gamma / (4.0 * math.pi * r.radius) * log_term
            r.center = r.center + (u_self * h / mag) * r.impulse
            keep.append(r)
        self.rings = keep
        self._arrays = None

    def velocity3(self, points3: np.ndarray) -> np.ndarray:
        if not self.rings:
            return np.zeros((len(points3), 3))
        if self._arrays is None:
            self._arrays = (np.array([r.center for r in self.rings]), np.array([r.impulse for r in self.rings]),
                            np.array([r.radius for r in self.rings]))
        c, i, rad = self._arrays
        return ring_velocity(points3, c, i, rad, self.rho)

    # ------------------------------------------------------------------
    def respiration_rate(self, t: float) -> float:
        """呼吸の流量 Q(t) [m³/s]（吸い込み口に入る量。鰓蓋から同じ量が出る）。"""
        p = self.p
        if p.vent_volume <= 0.0 or p.vent_frequency <= 0.0:
            return 0.0
        return p.vent_volume * p.vent_frequency * (1.0 - math.cos(2.0 * math.pi * p.vent_frequency * t))

    def respiration_velocity3(self, points3: np.ndarray, fish, t: float) -> np.ndarray:
        q = self.respiration_rate(t + fish_phase(fish.name) / max(self.p.vent_frequency, 1e-9))
        q *= fish.params.wake.vent_volume / max(self.p.vent_volume, 1e-12)  # 体重に比例（体長 fish.length の魚が 1）
        if q == 0.0 or fish.suction.flow_speed() != 0.0:
            return np.zeros((len(points3), 3))
        b = fish.body
        mouth3 = fish.plane.point(b.mouth())
        gill3 = fish.plane.point(b.mouth() - self.p.gill_offset_ratio * fish.params.fish.length * b.axis())
        r_min = self.p.vent_core
        return point_source_velocity(points3, mouth3, -q, r_min) + point_source_velocity(points3, gill3, q, r_min)


@lru_cache(maxsize=64)
def fish_phase(name: str) -> float:
    """魚ごとの呼吸の位相（0〜1）。名前から決める（乱数列を消費しない）。"""
    return (sum(ord(c) * (k + 1) for k, c in enumerate(name)) % 97) / 97.0
