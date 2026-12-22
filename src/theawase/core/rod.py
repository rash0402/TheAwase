"""竿: 擬似剛体モデル（Pseudo-Rigid-Body Model, Howell 2001）による第1曲げモード。

手元（竿尻）位置 P と手元の仰角 α を入力とし、根元から (1−γ)L の点にヒンジ H を置く。
先端は長さ γL の剛体リンクの端にあり、その絶対角 β が回転バネ・ダンパで α に追従する:

    I β̈ = −k_θ (β − α) − c_θ (β̇ − α̇) + τ_line
    I = m_tip (γL)²,   k_θ = I ω_n²,   c_θ = 2 ζ I ω_n

τ_line は道糸張力がヒンジまわりに作るトルク。竿の軸方向は剛（伸びない）で、
先端は円弧上だけを動くので、曲げの「しなり遅れ」と「張力の吸収」が自然に出る。
ヒンジ H は手元の並進だけでなく、竿を回すだけでも (1−γ)L·α̈ で加速する。先端の等価質量に働く
その慣性力 −m ä_H の一般化力 −m γL (ä_H·∂e/∂β) を加える（省くと合わせの立ち上がりが速すぎた）。
手元の入力は速度の階段なので、刻みごとのヒンジ速度の差 Δv_H を力積として β̇, ψ̇ に与える。

穂先が水に入っている部分（先端リンクの y < 0 の区間）には、竿に垂直な相対速度 v_n による
法線方向の抗力 dF = −½ ρ C_D(Re) d |v_n| v_n ds をかけ、ヒンジまわりのトルクとして加える。
C_D(Re) = a Re^b は道糸と同じ式（山邉ら 2005/2006）。付加質量（穂先 10 cm で約 0.1 g）は
先端の等価質量（tip_mass_eq）に比べ小さいので無視する。
"""

from __future__ import annotations

import math
from functools import lru_cache

import numpy as np

from theawase.core.fluid import line_cd
from theawase.core.params import RodParams


@lru_cache(maxsize=8)
def _dir(e: float, a: float) -> np.ndarray:
    """仰角 e・方位角 a（+x から +z へ）の単位ベクトル（読むだけ。書き換えない）。"""
    ce = math.cos(e)
    return np.array([ce * math.cos(a), math.sin(e), ce * math.sin(a)])


@lru_cache(maxsize=8)
def _d_de(e: float, a: float) -> np.ndarray:
    se = math.sin(e)
    return np.array([-se * math.cos(a), math.cos(e), -se * math.sin(a)])


@lru_cache(maxsize=8)
def _d_da(e: float, a: float) -> np.ndarray:
    ce = math.cos(e)
    return np.array([-ce * math.sin(a), 0.0, ce * math.cos(a)])


@lru_cache(maxsize=4)
def _arange(n: int) -> np.ndarray:
    return np.arange(n)


class Rod:
    """3D の竿。手元の入力は位置 P（3D）・仰角 α・方位角 θ（竿を左右に振る角, +x から +z へ）。

    先端リンクの向きは仰角 β と方位角 ψ の 2 自由度。竿は軸対称なので、上下と左右の曲げに
    同じ回転ばね・ダンパを使う（ψ 方向の慣性・ばねは水平面への射影 cos²β を掛ける）:
        I β̈ = −k_θ (β − α) − c_θ (β̇ − α̇) + Q_β
        I cos²β ψ̈ = cos²β [−k_θ (ψ − θ) − c_θ (ψ̇ − θ̇)] + Q_ψ
    Q は糸の張力・水の抵抗の一般化力 Q_q = Σ s F·∂e/∂q。遠心力・コリオリ項（角速度の 2 乗）は省く。
    θ = ψ = 0 で糸の力に z 成分がなければ、従来の鉛直面の 2D モデルと一致する。
    """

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
        self.pivot = self._v3(p.pivot)
        self.pivot_vel = np.zeros(3)
        self.hand_angle = p.angle
        self.hand_rate = 0.0
        self.hand_yaw = 0.0
        self.hand_yaw_rate = 0.0
        # 状態（先端リンクの仰角・方位角）
        self.beta = self.hand_angle
        self.beta_dot = 0.0
        self.psi = 0.0
        self.psi_dot = 0.0
        self._hinge_v = np.zeros(3)  # 前の刻みのヒンジの速度

    @staticmethod
    def _v3(v) -> np.ndarray:
        v = np.asarray(v, dtype=float)
        return v.copy() if len(v) == 3 else np.array([v[0], v[1], 0.0])

    # -- 入力 -------------------------------------------------------------------
    def set_hand(self, pivot: np.ndarray, angle: float, pivot_vel: np.ndarray, angle_rate: float,
                 yaw: float = 0.0, yaw_rate: float = 0.0) -> None:
        self.pivot = self._v3(pivot)
        self.hand_angle = float(angle)
        self.pivot_vel = self._v3(pivot_vel)
        self.hand_rate = float(angle_rate)
        self.hand_yaw = float(yaw)
        self.hand_yaw_rate = float(yaw_rate)

    # -- 幾何 -------------------------------------------------------------------
    def hinge(self) -> np.ndarray:
        return self.pivot + (1.0 - self.p.prbm_gamma) * self.p.length * _dir(self.hand_angle, self.hand_yaw)

    def hinge_velocity(self) -> np.ndarray:
        a, y = self.hand_angle, self.hand_yaw
        return self.pivot_vel + (1.0 - self.p.prbm_gamma) * self.p.length * (
            self.hand_rate * _d_de(a, y) + self.hand_yaw_rate * _d_da(a, y))

    def tip_axis(self) -> np.ndarray:
        return _dir(self.beta, self.psi)

    def tip(self) -> np.ndarray:
        return self.hinge() + self.radius * _dir(self.beta, self.psi)

    def tip_velocity(self) -> np.ndarray:
        b, s = self.beta, self.psi
        return self.hinge_velocity() + self.radius * (self.beta_dot * _d_de(b, s) + self.psi_dot * _d_da(b, s))

    def rest_tip(self) -> np.ndarray:
        """しなりが無い場合の先端位置。"""
        return self.pivot + self.p.length * _dir(self.hand_angle, self.hand_yaw)

    @property
    def bend(self) -> float:
        """上下の曲げ角 β − α [rad]（負で先端が下がる）。"""
        return self.beta - self.hand_angle

    @property
    def bend_lateral(self) -> float:
        """左右の曲げ角 (ψ − θ) cos β [rad]。"""
        return (self.psi - self.hand_yaw) * math.cos(self.beta)

    # -- 動力学 -----------------------------------------------------------------
    def angular_acceleration(self, tip_force: np.ndarray) -> tuple[float, float]:
        """(β̈, ψ̈) を返す。"""
        b, s = self.beta, self.psi
        F = self._v3(tip_force)
        q_b = self.radius * float(F @ _d_de(b, s))
        q_s = self.radius * float(F @ _d_da(b, s))
        c2 = max(math.cos(b) ** 2, 1e-3)
        w_b, w_s = self.water_torque_3d()
        self.last_water_torque = w_b
        tau_b = -self.k_theta * (b - self.hand_angle) - self.c_theta * (self.beta_dot - self.hand_rate)
        tau_s = c2 * (-self.k_theta * (s - self.hand_yaw) - self.c_theta * (self.psi_dot - self.hand_yaw_rate))
        return (tau_b + q_b + w_b) / self.inertia, (tau_s + q_s + w_s) / (self.inertia * c2)

    def water_torque(self) -> float:
        """穂先の水中部分の抵抗の、仰角方向の一般化力 [N·m]（水は静止とみなす）。"""
        return self.water_torque_3d()[0]

    def water_torque_3d(self) -> tuple[float, float]:
        """穂先の水中部分の抵抗の一般化力 (Q_β, Q_ψ) [N·m]（水は静止とみなす）。"""
        d = self.p.tip_diameter
        if self.rho_w <= 0.0 or d <= 0.0:
            return 0.0, 0.0
        h = self.hinge()
        b, sa = self.beta, self.psi
        e = _dir(b, sa)
        tip_y = h[1] + self.radius * e[1]
        if tip_y >= 0.0 or e[1] == 0.0:
            return 0.0, 0.0
        s0 = 0.0 if h[1] <= 0.0 else min(self.radius, -h[1] / e[1])  # 水面を横切る位置（ヒンジからの距離）
        if s0 >= self.radius:
            return 0.0, 0.0
        npts = max(int(self.p.water_drag_points), 1)
        ds = (self.radius - s0) / npts
        s = s0 + (_arange(npts) + 0.5) * ds
        db, da = _d_de(b, sa), _d_da(b, sa)
        v = self.hinge_velocity()[None, :] + s[:, None] * (self.beta_dot * db + self.psi_dot * da)[None, :]
        vn = v - (v @ e)[:, None] * e[None, :]  # 竿に垂直な速度
        sp = np.sqrt(np.einsum("ij,ij->i", vn, vn))
        if self.cd_a > 0.0:
            re = np.clip(sp * d / self.nu_w, 1.0, 1.0e4)
            cd = line_cd(re, self.cd_a, self.cd_b, self.white_floor)
        else:
            cd = self.cd_const
        df = -0.5 * self.rho_w * (cd * d * sp * ds)[:, None] * vn
        return float(np.sum(s * (df @ db))), float(np.sum(s * (df @ da)))

    def integrate(self, alpha, dt: float) -> None:
        a_b, a_s = (alpha, 0.0) if np.ndim(alpha) == 0 else (float(alpha[0]), float(alpha[1]))
        hv = self.hinge_velocity()
        dv, self._hinge_v = hv - self._hinge_v, hv
        if dv.any():  # ヒンジの加速による慣性力の力積
            b, s = self.beta, self.psi
            c2 = max(math.cos(b) ** 2, 1e-3)
            self.beta_dot -= float(dv @ _d_de(b, s)) / self.radius
            self.psi_dot -= float(dv @ _d_da(b, s)) / (self.radius * c2)
        self.beta_dot += a_b * dt
        self.beta += self.beta_dot * dt
        self.psi_dot += a_s * dt
        self.psi += self.psi_dot * dt

    @property
    def natural_omega(self) -> float:
        return math.sqrt(self.k_theta / self.inertia)
