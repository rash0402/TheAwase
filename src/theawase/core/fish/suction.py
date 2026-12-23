"""吸引摂餌の口の運動と流れ場（文書 §3.1–3.3, §3.5, §4.2 吐出相）。

時間変化（Muller et al. 1982 の形状関数、Wainwright & Day 2007 が α=2 で採用）:
    Φ(τ; α) = [τ e^{1−τ}]^α   （τ ≥ 0、τ=1 で最大値 1）
    G(t) = G_0 + (G_max − G_0) Φ(t / t_g; α_g)
    U(t) = U_max Φ(t / t_u; α_u),   t_u = r_p t_g
コイ科の流れはピークの後も続くので、t > t_u では Φ の代わりに s + (1 − s)Φ とする（s = flow_sustain、0 で元の形）。
吸い込み時間 T_s の後は close_time かけて U→0、G→G_h（保持）または G_0（空振り）。
吐出相: U(t') = −U_exp Φ(t'/T_e; 2)、口は G_max まで開く。

流れ場（口裂中心 x_m、口軸前方 e1）:
    u(x, t) = −U(t) φ(ξ) χ(θ) r̂,   ξ = r / G(t)
    φ(ξ) = e^{−κξ} S(ξ)            S: ξ∈[ξ_s, ξ_max] で 1→0 の smoothstep 窓
    χ(θ) = ((1 + cosθ)/2)^{n_θ}    cosθ = e1·r̂
r < G/4 では r̂ を e1 側へ寄せて正則化する。口内（口腔を半径 R_c の円管で近似）では
一様流 u_in = Q / (π R_c²), Q = U A_m, A_m = π G W_m / 4。

モデルの差し替え: `SuctionModel` プロトコルを満たすクラスを `Fish` に渡せばよい。
"""

from __future__ import annotations

import enum
import math
from typing import Protocol

import numpy as np

from theawase.core.params import ExpelParams, HoldParams, SuctionParams


def shape_phi(tau: float, alpha: float) -> float:
    """Muller の形状関数 Φ(τ; α)。"""
    if tau <= 0.0:
        return 0.0
    return (tau * math.exp(1.0 - tau)) ** alpha


def _smoothstep(x: float) -> float:
    x = min(max(x, 0.0), 1.0)
    return x * x * (3.0 - 2.0 * x)


def spatial_profile(xi: float, kappa: float, xi_start: float, xi_max: float) -> float:
    """φ(ξ) = e^{−κξ} S(ξ)。口元で 1、単調減少、ξ_max で滑らかに 0。"""
    if xi >= xi_max:
        return 0.0
    s = 1.0 - _smoothstep((xi - xi_start) / (xi_max - xi_start)) if xi > xi_start else 1.0
    return math.exp(-kappa * xi) * s


class SuctionPhase(enum.Enum):
    REST = "rest"  # 口は G_0、流れなし
    SUCTION = "suction"  # 吸い込み（0 ≤ t ≤ T_s）
    CLOSING = "closing"  # 閉口
    HOLD = "hold"  # 保持（G_h）
    EXPEL = "expel"  # 吐き出し（逆流）


class SuctionModel(Protocol):
    phase: SuctionPhase

    def strike(self, scale: float = 1.0, gape_scale: float | None = None) -> bool: ...
    def expel(self) -> bool: ...
    def set_intake_time(self, seconds: float | None) -> None: ...
    def set_holding(self, holding: bool) -> None: ...
    def step(self, dt: float) -> None: ...
    def gape(self) -> float: ...
    def mouth_width(self) -> float: ...
    def flow_speed(self) -> float: ...
    def flow_rate(self) -> float: ...
    def protrusion(self) -> float: ...
    def cavity_flow(self) -> float: ...
    def flow_at(self, p: np.ndarray, mouth: np.ndarray, axis: np.ndarray) -> np.ndarray: ...

    @property
    def busy(self) -> bool: ...


class MullerSuction:
    def __init__(self, sp: SuctionParams, hp: HoldParams, ep: ExpelParams):
        self.sp = sp
        self.hp = hp
        self.ep = ep
        self.phase = SuctionPhase.REST
        self.t = 0.0
        self._holding = False
        self._g = sp.gape_rest
        self._u = 0.0
        self._g_from = sp.gape_rest
        self._u_from = 0.0
        self.scale = 1.0  # 直近の吸い込みの強さ（1 = 本吸い込み、<1 = 小吸引）
        self.gape_scale = 1.0  # 直近の吸い込みの開口の増分の比
        self._next_duration = sp.duration  # 次の吸い込みの T_s [s]
        self._duration = sp.duration  # 今の吸い込みの T_s [s]（始まりで決め、途中では変えない）

    # -- 指令 -------------------------------------------------------------------
    def strike(self, scale: float = 1.0, gape_scale: float | None = None) -> bool:
        """吸い込みを始める。scale < 1 はバラケ粒子を吸う小吸引（U_max と開口の増分を縮める）。

        gape_scale を与えると開口の増分だけ別に縮める（口は大きく開けて弱く吸う「ムズッ」は scale < 1, gape_scale = 1）。
        """
        if self.phase not in (SuctionPhase.REST,):
            return False
        self.phase, self.t = SuctionPhase.SUCTION, 0.0
        self._duration = self._next_duration
        self.scale = min(max(scale, 0.0), 1.0)
        self.gape_scale = self.scale if gape_scale is None else min(max(gape_scale, 0.0), 1.0)
        return True

    def expel(self) -> bool:
        if self.phase in (SuctionPhase.EXPEL, SuctionPhase.SUCTION):
            return False
        self.phase, self.t = SuctionPhase.EXPEL, 0.0
        self._g_from = self._g
        return True

    def set_intake_time(self, seconds: float | None) -> None:
        """吸い込みの始まりから口を閉じ終わるまでの時間（T_s + close_time）を変える。None でパラメータの値に戻す。

        開口と流速の立ち上がりは変えず、ピークの後の続く長さだけが変わる。始まっている吸い込みには効かず、次の吸い込みから効く。
        """
        if seconds is None:
            self._next_duration = self.sp.duration
            return
        duration = seconds - self.sp.close_time
        if not duration > 0.0:
            raise ValueError(f"吸い込みの時間は閉口の時間 {self.sp.close_time} s より長くしてください（{seconds!r}）")
        self._next_duration = duration

    def set_holding(self, holding: bool) -> None:
        self._holding = holding

    # -- 時間発展 -----------------------------------------------------------------
    def step(self, dt: float) -> None:
        sp, hp, ep = self.sp, self.hp, self.ep
        self.t += dt
        if self.phase is SuctionPhase.SUCTION:
            k = self.scale
            self._g = sp.gape_rest + self.gape_scale * (sp.gape_max - sp.gape_rest) * shape_phi(self.t / sp.t_peak_gape, sp.alpha_gape)
            t_u = sp.flow_peak_ratio * sp.t_peak_gape
            phi = shape_phi(self.t / t_u, sp.alpha_flow)
            if self.t > t_u:  # ピークの後は flow_sustain 倍まで下がって続く
                phi = sp.flow_sustain + (1.0 - sp.flow_sustain) * phi
            self._u = k * sp.U_max * phi
            if self.t >= self._duration:
                self.phase, self.t = SuctionPhase.CLOSING, 0.0
                self._g_from, self._u_from = self._g, self._u
        elif self.phase is SuctionPhase.CLOSING:
            x = min(self.t / sp.close_time, 1.0)
            target = hp.gape_hold if self._holding else sp.gape_rest
            self._g = self._g_from + (target - self._g_from) * x
            self._u = self._u_from * (1.0 - x)
            if x >= 1.0:
                self.phase = SuctionPhase.HOLD if self._holding else SuctionPhase.REST
                self.t = 0.0
        elif self.phase is SuctionPhase.EXPEL:
            # 口の開きは流速より先にピーク（r_p の逆比）、流速は t' = T_e でピーク
            tg = ep.duration / sp.flow_peak_ratio
            self._g = self._g_from + (sp.gape_max - self._g_from) * shape_phi(self.t / tg, 2.0)
            self._u = -ep.U_exp * shape_phi(self.t / ep.duration, 2.0)
            if self.t >= 3.0 * ep.duration:
                self.phase, self.t = SuctionPhase.CLOSING, 0.0
                self._holding = False
                self._g_from, self._u_from = self._g, self._u
        elif self.phase is SuctionPhase.HOLD:
            self._g, self._u = hp.gape_hold, 0.0
            if not self._holding:
                self.phase, self.t = SuctionPhase.CLOSING, 0.0
                self._g_from, self._u_from = self._g, 0.0
        else:
            self._g, self._u = sp.gape_rest, 0.0

    # -- 状態量 ---------------------------------------------------------------------
    @property
    def busy(self) -> bool:
        return self.phase in (SuctionPhase.SUCTION, SuctionPhase.CLOSING, SuctionPhase.EXPEL)

    def gape(self) -> float:
        return self._g

    def mouth_width(self) -> float:
        return self.sp.mouth_width if self.sp.mouth_width is not None else self.sp.gape_max

    def mouth_area(self) -> float:
        return math.pi * self._g * self.mouth_width() / 4.0

    def flow_speed(self) -> float:
        """口裂中心での流速 U（吸い込み正、逆流負）。"""
        return self._u

    def flow_rate(self) -> float:
        return self._u * self.mouth_area()

    def protrusion(self) -> float:
        sp = self.sp
        x = (self._g - sp.gape_rest) / (sp.gape_max - sp.gape_rest)
        return sp.protrusion_max * min(max(x, 0.0), 1.0)

    def cavity_flow(self) -> float:
        """口腔内の一様流速 u_in（奥向き正）。"""
        return self.flow_rate() / (math.pi * self.sp.cavity_radius**2)

    def reach(self) -> float:
        """流れ場が 0 になる口からの距離 [m]（flow_at の ξ_max·G）。これより遠い点は評価しなくてよい。"""
        return self.sp.xi_max * max(self._g, 1e-4)

    def flow_at(self, p: np.ndarray, mouth: np.ndarray, axis: np.ndarray) -> np.ndarray:
        u = self._u
        if u == 0.0:
            return np.zeros(2)
        sp = self.sp
        g = max(self._g, 1e-4)
        dx, dy = p[0] - mouth[0], p[1] - mouth[1]
        r = math.hypot(dx, dy)
        xi = r / g
        if xi >= sp.xi_max:
            return np.zeros(2)
        if r > 1e-12:
            rx, ry = dx / r, dy / r
        else:
            rx, ry = axis[0], axis[1]
        cos_t = rx * axis[0] + ry * axis[1]
        chi = ((1.0 + cos_t) * 0.5) ** sp.angular_exponent
        r_reg = 0.25 * g
        if r < r_reg:  # 正則化: 口元では e1 方向へ寄せる
            w = r / r_reg
            rx, ry = w * rx + (1.0 - w) * axis[0], w * ry + (1.0 - w) * axis[1]
            nrm = math.hypot(rx, ry)
            rx, ry = rx / nrm, ry / nrm
        mag = u * spatial_profile(xi, sp.kappa, sp.window_start, sp.xi_max) * chi
        return np.array([-mag * rx, -mag * ry])
