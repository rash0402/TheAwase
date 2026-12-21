"""竿: 擬似剛体モデル（Pseudo-Rigid-Body Model, Howell 2001）による第1曲げモード。

手元（竿尻）位置 P と手元の仰角 α を入力とし、根元から (1−γ)L の点にヒンジ H を置く。
先端は長さ γL の剛体リンクの端にあり、その絶対角 β が回転バネ・ダンパで α に追従する:

    I β̈ = −k_θ (β − α) − c_θ (β̇ − α̇) + τ_line
    I = m_tip (γL)²,   k_θ = I ω_n²,   c_θ = 2 ζ I ω_n

τ_line は道糸張力がヒンジまわりに作るトルク。竿の軸方向は剛（伸びない）で、
先端は円弧上だけを動くので、曲げの「しなり遅れ」と「張力の吸収」が自然に出る。
ヒンジ自体の並進加速度による慣性力（手元を大きく並進させた場合）は無視している。

穂先が水に入っている部分（先端リンクの y < 0 の区間）には、竿に垂直な相対速度 v_n による
法線方向の抗力 dF = −½ ρ C_D(Re) d |v_n| v_n ds をかけ、ヒンジまわりのトルクとして加える。
C_D(Re) = a Re^b は道糸と同じ式（山邉ら 2005/2006）。付加質量（穂先 10 cm で約 0.1 g）は
先端の等価質量（tip_mass_eq）に比べ小さいので無視する。
"""

from __future__ import annotations

import math

import numpy as np

from theawase.core.fluid import line_cd
from theawase.core.params import RodParams


class Rod:
    def __init__(self, p: RodParams, rho_w: float = 0.0, nu_w: float = 1.0e-6, cd_a: float = 0.0, cd_b: float = 0.0,
                 cd_const: float = 1.2, white_floor: bool = False):
        self.p = p
        self.rho_w, self.nu_w, self.cd_a, self.cd_b, self.cd_const = rho_w, nu_w, cd_a, cd_b, cd_const
        self.white_floor = bool(white_floor)
        self.last_water_torque = 0.0
        self.radius = p.prbm_gamma * p.length
        self.inertia = p.tip_mass_eq * self.radius**2
        wn = 2.0 * math.pi * p.f1
        self.k_theta = self.inertia * wn * wn
        self.c_theta = 2.0 * p.zeta * self.inertia * wn
        # 入力（手元）
        self.pivot = np.array(p.pivot, dtype=float)
        self.pivot_vel = np.zeros(2)
        self.hand_angle = p.angle
        self.hand_rate = 0.0
        # 状態（先端リンクの絶対角）
        self.beta = self.hand_angle
        self.beta_dot = 0.0

    # -- 入力 -------------------------------------------------------------------
    def set_hand(self, pivot: np.ndarray, angle: float, pivot_vel: np.ndarray, angle_rate: float) -> None:
        self.pivot = np.asarray(pivot, dtype=float)
        self.hand_angle = float(angle)
        self.pivot_vel = np.asarray(pivot_vel, dtype=float)
        self.hand_rate = float(angle_rate)

    # -- 幾何 -------------------------------------------------------------------
    def hinge(self) -> np.ndarray:
        a = self.hand_angle
        return self.pivot + (1.0 - self.p.prbm_gamma) * self.p.length * np.array([math.cos(a), math.sin(a)])

    def hinge_velocity(self) -> np.ndarray:
        a = self.hand_angle
        return self.pivot_vel + (1.0 - self.p.prbm_gamma) * self.p.length * self.hand_rate * np.array(
            [-math.sin(a), math.cos(a)]
        )

    def tip(self) -> np.ndarray:
        b = self.beta
        return self.hinge() + self.radius * np.array([math.cos(b), math.sin(b)])

    def tip_velocity(self) -> np.ndarray:
        b = self.beta
        return self.hinge_velocity() + self.radius * self.beta_dot * np.array([-math.sin(b), math.cos(b)])

    def rest_tip(self) -> np.ndarray:
        """しなりが無い場合の先端位置。"""
        a = self.hand_angle
        return self.pivot + self.p.length * np.array([math.cos(a), math.sin(a)])

    @property
    def bend(self) -> float:
        """曲げ角 β − α [rad]（負で先端が下がる）。"""
        return self.beta - self.hand_angle

    # -- 動力学 -----------------------------------------------------------------
    def angular_acceleration(self, tip_force: np.ndarray) -> float:
        r = self.tip() - self.hinge()
        tau_line = r[0] * tip_force[1] - r[1] * tip_force[0]
        tau = -self.k_theta * (self.beta - self.hand_angle) - self.c_theta * (self.beta_dot - self.hand_rate)
        self.last_water_torque = self.water_torque()
        return (tau + tau_line + self.last_water_torque) / self.inertia

    def water_torque(self) -> float:
        """穂先の水中部分の抵抗がヒンジまわりに作るトルク [N·m]（水は静止とみなす）。"""
        d = self.p.tip_diameter
        if self.rho_w <= 0.0 or d <= 0.0:
            return 0.0
        h = self.hinge()
        b = self.beta
        e = np.array([math.cos(b), math.sin(b)])
        n = np.array([-math.sin(b), math.cos(b)])
        tip_y = h[1] + self.radius * e[1]
        if tip_y >= 0.0 or e[1] == 0.0:
            return 0.0
        s0 = 0.0 if h[1] <= 0.0 else min(self.radius, -h[1] / e[1])  # 水面を横切る位置（ヒンジからの距離）
        if s0 >= self.radius:
            return 0.0
        npts = max(int(self.p.water_drag_points), 1)
        ds = (self.radius - s0) / npts
        s = s0 + (np.arange(npts) + 0.5) * ds
        vh_n = float(self.hinge_velocity() @ n)
        vn = vh_n + s * self.beta_dot  # 竿に垂直な速度（ヒンジの並進 + 回転）
        if self.cd_a > 0.0:
            re = np.clip(np.abs(vn) * d / self.nu_w, 1.0, 1.0e4)
            cd = line_cd(re, self.cd_a, self.cd_b, self.white_floor)
        else:
            cd = self.cd_const
        df = -0.5 * self.rho_w * cd * d * np.abs(vn) * vn * ds
        return float(np.sum(s * df))

    def integrate(self, alpha: float, dt: float) -> None:
        self.beta_dot += alpha * dt
        self.beta += self.beta_dot * dt

    @property
    def natural_omega(self) -> float:
        return math.sqrt(self.k_theta / self.inertia)
