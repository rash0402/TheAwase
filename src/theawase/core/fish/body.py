"""魚体: 鉛直面内の 2D 剛体（文書 §4.1）と、それがつくる周囲流。

    m_f (1 + C_af) ẍ_f = F_th − ½ ρ C_Df A_f |ẋ_f| ẋ_f + F_hook
    I_f ψ̈_f = τ_th + τ_hook − c_ψ ψ̇_f
中性浮力。F_th・τ_th は行動層の目標速度・目標姿勢への追従指令を |F_th| ≤ F_th,max、
|τ_th| ≤ τ_max で飽和させたもの（行動層は物理状態を書き換えない）。
口裂中心: x_m = x_f + R(ψ_f) [ℓ_m + ℓ_pr(t), 0]ᵀ（ℓ_pr: 上顎の突出量）。

魚体が動くと周囲に流れが生じ、近くのエサ・オモリが揺れる（サワリの物理的な素地）。
これを等体積球のポテンシャル流（二重湧き出し）で近似する:
    u(r) = (R³ / 2r³) [3 (U·r̂) r̂ − U]   （r > R）
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from theawase.core.fish.suction import MullerSuction, SuctionModel
from theawase.core.params import CoreParams, EnvParams, FishParams
from theawase.core.plane import FishPlane


def _wrap(a: float) -> float:
    return math.atan2(math.sin(a), math.cos(a))


class FishBody:
    def __init__(self, p: FishParams, env: EnvParams):
        self.p = p
        self.env = env
        self.mass = p.mass
        self.m_eff = p.mass * (1.0 + p.added_mass_coeff)
        self.inertia = p.yaw_inertia
        vol = math.pi / 6.0 * p.length * p.body_depth * p.body_width
        self.sphere_radius = (3.0 * vol / (4.0 * math.pi)) ** (1.0 / 3.0)
        self.protrusion = 0.0  # 上顎突出量 ℓ_pr（吸い込みモデルから毎ステップ設定）
        # 状態
        self.pos = np.zeros(2)
        self.vel = np.zeros(2)
        self.psi = 0.0
        self.omega = 0.0

    # -- 幾何 -------------------------------------------------------------------
    def axis(self) -> np.ndarray:
        a = self.__dict__.get("_ax")
        if a is None or a[0] != self.psi:
            c, s = math.cos(self.psi), math.sin(self.psi)
            a = self._ax = (self.psi, np.array([c, s]), np.array([-s, c]))
            a[1].flags.writeable = a[2].flags.writeable = False
        return a[1]

    def normal(self) -> np.ndarray:
        """背側方向（口座標系の e2）。"""
        self.axis()
        return self._ax[2]

    def mouth(self) -> np.ndarray:
        return self.pos + (self.p.mouth_offset + self.protrusion) * self.axis()

    def point_velocity(self, pt: np.ndarray) -> np.ndarray:
        r = pt - self.pos
        return self.vel + self.omega * np.array([-r[1], r[0]])

    def to_mouth_frame(self, pt: np.ndarray) -> tuple[float, float]:
        """ワールド点を口座標 (s1, s2) に変換（s1: 口の前方が正）。"""
        r = pt - self.mouth()
        return float(r @ self.axis()), float(r @ self.normal())

    def from_mouth_frame(self, s1: float, s2: float) -> np.ndarray:
        return self.mouth() + s1 * self.axis() + s2 * self.normal()

    def contains(self, pt: np.ndarray) -> bool:
        """点が魚体（体側から見た楕円）の内側にあるか。"""
        r = pt - self.pos
        x = r @ self.axis()
        y = r @ self.normal()
        return (x / (0.5 * self.p.length)) ** 2 + (y / (0.5 * self.p.body_depth)) ** 2 < 1.0

    def body_flow_at(self, pt: np.ndarray) -> np.ndarray:
        r_vec = pt - self.pos
        r = math.hypot(r_vec[0], r_vec[1])
        big_r = self.sphere_radius
        if r <= big_r:
            return self.vel.copy()
        rh = r_vec / r
        u = self.vel
        return (big_r**3 / (2.0 * r**3)) * (3.0 * (u @ rh) * rh - u)

    # -- 動力学 -----------------------------------------------------------------
    def compute(
        self, v_des: np.ndarray, psi_des: float, ext_forces: list[tuple[np.ndarray, np.ndarray]]
    ) -> tuple[np.ndarray, float]:
        p = self.p
        rho = self.env.rho_w
        speed = math.hypot(self.vel[0], self.vel[1])
        f_drag = -0.5 * rho * p.drag_coeff * p.frontal_area * speed * self.vel
        # 推力: 目標速度への追従＋抵抗の打ち消し（飽和）
        f_th = self.m_eff * p.velocity_gain * (v_des - self.vel) - f_drag
        n = math.hypot(f_th[0], f_th[1])
        if n > p.thrust_max:
            f_th *= p.thrust_max / n
        tau_th = self.inertia * (p.heading_kp * _wrap(psi_des - self.psi) - p.heading_kd * self.omega) + p.yaw_damping * self.omega
        tau_th = min(max(tau_th, -p.torque_max), p.torque_max)
        self.last_thrust = f_th  # 水に渡す運動量（後流の渦輪, core/wake.py）
        force = f_th + f_drag
        tau = tau_th - p.yaw_damping * self.omega
        for at, fv in ext_forces:
            force = force + fv
            r = at - self.pos
            tau += r[0] * fv[1] - r[1] * fv[0]
        return force / self.m_eff, tau / self.inertia

    def integrate(self, acc: np.ndarray, alpha: float, dt: float) -> None:
        self.vel += acc * dt
        self.pos += self.vel * dt
        self.omega += alpha * dt
        self.psi = _wrap(self.psi + self.omega * dt)


class Fish:
    """魚 1 尾 = 剛体 + 吸い込みモデル + 行動層。口内のハリの状態は hooking 側が持つ。"""

    def __init__(self, name: str, params: CoreParams, brain=None, suction: SuctionModel | None = None):
        self.name = name
        self.params = params
        self.body = FishBody(params.fish, params.env)
        self.suction: SuctionModel = suction or MullerSuction(params.suction, params.hold, params.expel)
        self.brain = brain
        self.held = None  # 口の中のエサ（BaitHook）
        self.mouth_state = None  # hooking.MouthContents（口内のエサとハリの状態）
        self.hooked = False
        self.home = np.zeros(2)
        self.last_command = None
        self.plane = FishPlane()  # 魚が動く鉛直面（竿の面を水平に χ 回した面, plane.py）
        self.yaw_target: float | None = None  # 咥えている間に向かう向き χ
        self.bearing = 0.0  # 寄ってくる方位（エサから見た待機位置。0 が沖、+ が釣り人から見て右）[rad]

    @property
    def state_name(self) -> str:
        return getattr(self.brain, "state_name", "?")

    def flow_at(self, pt: np.ndarray) -> np.ndarray:
        b = self.body
        return b.body_flow_at(pt) + self.suction.flow_at(pt, b.mouth(), b.axis())
