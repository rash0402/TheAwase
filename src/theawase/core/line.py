"""張力のみを伝える糸（道糸・ハリス）。

糸は質量を無視できる弾性体として、両端の距離 d が自然長 L0 を超えたときだけ
    T = k (d − L0) + c ḋ,   T ≥ 0,   k = EA / L0
の張力を生じる（たるみ＝不感帯）。c は両端の換算質量 μ に対する減衰比 ζ から
c = 2ζ√(kμ) で与える（文書 §6.2 の片側 Kelvin–Voigt 要素）。糸の質量と曲げ剛性は無視する
（質量 0.02 g/m 程度でウキ・オモリより 2 桁小さい）。水中区間の抗力は world 側で
Morison 型の法線抗力として両端に半分ずつ配分する。
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np



@dataclass
class Tether:
    name: str
    rest_length: float
    stiffness: float
    damping: float
    breaking_load: float
    broken: bool = False
    tension: float = 0.0  # 直近の張力 [N]
    peak_tension: float = 0.0

    diameter: float = 0.0

    @classmethod
    def make(
        cls, name: str, E: float, diameter: float, rest_length: float, damping_ratio: float,
        reduced_mass: float, breaking_load: float,
    ) -> "Tether":
        k = E * math.pi * (0.5 * diameter) ** 2 / rest_length
        c = 2.0 * damping_ratio * math.sqrt(k * reduced_mass)
        return cls(name, rest_length, k, c, breaking_load, diameter=diameter)

    def tension_from(self, d: float, rate: float) -> float:
        """距離 d とその変化率から張力（不感帯・非負を含む）。"""
        ext = d - self.rest_length
        if self.broken or ext <= 0.0:
            return 0.0
        return max(0.0, self.stiffness * ext + self.damping * rate)

    def force_on_a(self, pa: np.ndarray, va: np.ndarray, pb: np.ndarray, vb: np.ndarray) -> np.ndarray:
        """端点 a に働く力（b へ向かう向き）。端点 b にはこの逆向きが働く。"""
        if len(pa) == 3:
            return self.force_on_a3(pa, va, pb, vb)
        if self.broken:
            self.tension = 0.0
            return np.zeros(2)
        dx = pb[0] - pa[0]
        dy = pb[1] - pa[1]
        d = math.hypot(dx, dy)
        ext = d - self.rest_length
        if ext <= 0.0 or d < 1e-12:
            self.tension = 0.0
            return np.zeros(2)
        ux, uy = dx / d, dy / d
        rate = (vb[0] - va[0]) * ux + (vb[1] - va[1]) * uy
        t = self.stiffness * ext + self.damping * rate
        if t <= 0.0:
            self.tension = 0.0
            return np.zeros(2)
        self.tension = t
        self.peak_tension = max(self.peak_tension, t)
        return np.array([t * ux, t * uy])

    def force_on_a3(self, pa: np.ndarray, va: np.ndarray, pb: np.ndarray, vb: np.ndarray) -> np.ndarray:
        """force_on_a の 3D 版（オモリ〜口のハリス、plane.py）。"""
        if self.broken:
            self.tension = 0.0
            return np.zeros(3)
        r = pb - pa
        d = math.sqrt(float(r @ r))
        if d - self.rest_length <= 0.0 or d < 1e-12:
            self.tension = 0.0
            return np.zeros(3)
        u = r / d
        t = self.stiffness * (d - self.rest_length) + self.damping * float((vb - va) @ u)
        if t <= 0.0:
            self.tension = 0.0
            return np.zeros(3)
        self.tension = t
        self.peak_tension = max(self.peak_tension, t)
        return t * u

    def check_break(self) -> bool:
        """張力が直線強力を超えたら切断。切れた瞬間だけ True を返す。"""
        if not self.broken and self.tension > self.breaking_load:
            self.broken = True
            self.tension = 0.0
            return True
        return False
