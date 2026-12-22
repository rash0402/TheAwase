"""流体力学の小道具（抗力係数の経験式・抗力計算）。

採用した経験式:
    球:   Clift & Gauvin (1971) 式。Clift, Grace & Weber, "Bubbles, Drops, and
          Particles" (Academic Press, 1978) 表 5.2 に所収。Re < 2×10^5 で誤差 ±6% 程度。
    円柱（直交流）: White, "Viscous Fluid Flow" の近似式 Cd ≈ 1 + 10 Re^(-2/3)
          （1 < Re < 2×10^5）。
    平板の層流摩擦: Blasius 解 Cf = 1.328 / sqrt(Re_L)。
"""

from __future__ import annotations

import math

import numpy as np

_RE_MIN = 1.0e-3  # Re→0 での発散を避ける下限


def sphere_cd(re: float) -> float:
    """球の抗力係数（Clift–Gauvin）。"""
    re = max(re, _RE_MIN)
    return 24.0 / re * (1.0 + 0.15 * re**0.687) + 0.42 / (1.0 + 42500.0 * re**-1.16)


def cylinder_cd(re):
    """直交流中の円柱の抗力係数（White の近似）。numpy 配列可。"""
    re = np.maximum(re, _RE_MIN)
    return 1.0 + 10.0 * re ** (-2.0 / 3.0)


def line_cd(re, a: float, b: float, white_floor: bool = True):
    """糸・細い円柱の法線抗力係数 C_D = a·Re^b（山邉ら 2005 の同定式）。

    white_floor なら低 Re で White の円柱近似を下限にする（max）。両者は Re ≈ 20 で交わる。
    山邉らの式は Re ≈ 20 以上で同定され、沈降する糸の Re ≈ 1 では C_D を約 1/3 に見積もる
    （Tritton 1959, J. Fluid Mech. 6:547 の実測、Lamb の低 Re 理論はいずれも C_D ≈ 11〜14）。
    """
    cd = a * np.asarray(re, float) ** b
    if white_floor:
        cd = np.maximum(cd, cylinder_cd(re))
    return cd


def flat_plate_cf(re_l):
    """層流平板の平均摩擦係数（Blasius）。numpy 配列可。"""
    re_l = np.maximum(re_l, 1.0)
    return 1.328 / np.sqrt(re_l)


def sphere_drag(v_rel: np.ndarray, radius: float, rho: float, nu: float, shape_factor: float = 1.0) -> np.ndarray:
    """相対速度 v_rel（物体速度 − 流速）の球に働く抗力ベクトル。"""
    speed = math.sqrt(float(v_rel @ v_rel))
    if speed < 1e-12 or radius <= 0.0:
        return np.zeros(len(v_rel))
    re = speed * 2.0 * radius / nu
    cd = sphere_cd(re) * shape_factor
    area = math.pi * radius * radius
    return -0.5 * rho * cd * area * speed * v_rel


def sphere_radius(volume: float) -> float:
    return (3.0 * max(volume, 0.0) / (4.0 * math.pi)) ** (1.0 / 3.0)
