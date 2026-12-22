"""オモリ・ハリ・エサ（点質量）。

いずれも水中の点質量として（文書 §3.4、Wainwright & Day 2007 の定式化）
    (m + C_a ρ V) a = (1 + C_a) ρ V Du/Dt + ½ρ C_d A |u − v|(u − v) + (m − ρ V) g + ΣT
を解く。u は魚がつくる流れ場。流体粒子に沿う物質微分は
    Du/Dt = ∂u/∂t + (u·∇)u = (du/dt)_粒子軌跡 + ((u − v)·∇)u
と書けるので、粒子の軌跡に沿った差分に、流速勾配 ∇u（中心差分、文書 §3.3）による補正を加えて求める。
Basset 履歴力は無視する。

エサは溶解して体積が減り（dV/dt = −k_m V (1 + |u − v|/u_ref)）、
直径が min_diameter 未満で「エサ落ち」としてハリだけが残る。
"""

from __future__ import annotations

import enum
import math

import numpy as np

from theawase.core import fluid
from theawase.core.params import BaitParams, EnvParams, HookParams, LineParams


class PointBody:
    """水中の点質量の共通部分。"""

    added_mass_coeff: float = 0.5
    drag_shape_factor: float = 1.0
    fixed_cd: float | None = None

    def __init__(self, name: str, env: EnvParams):
        self.name = name
        self.env = env
        self.pos = np.zeros(3)  # 3D（x 沖, y 上, z 釣り人から見て右）
        self.vel = np.zeros(3)
        self._u_prev: np.ndarray | None = None
        self.water_velocity = np.zeros(3)
        self.wet = 1.0  # 水中にある割合（水面より上では浮力・付加質量・水の抗力が働かない）
        self.last_forces: dict[str, np.ndarray] = {}

    @property
    def mass(self) -> float:  # pragma: no cover - 派生クラスで定義
        raise NotImplementedError

    @property
    def volume(self) -> float:  # pragma: no cover
        raise NotImplementedError

    @property
    def drag_radius(self) -> float:
        return fluid.sphere_radius(self.volume)

    def effective_mass(self) -> float:
        return self.mass + self.added_mass_coeff * self.env.rho_w * self.volume * self.wet

    def update_wet(self) -> None:
        """水没率。水面の前後、球の直径の幅で直線的に切り替える。"""
        self.wet = min(max(0.5 - float(self.pos[1]) / (2.0 * max(self.drag_radius, 1e-4)), 0.0), 1.0)

    def fluid_forces(self, u: np.ndarray, dt: float, grad_u: np.ndarray | None = None) -> dict[str, np.ndarray]:
        env = self.env
        rho = env.rho_w
        v_disp = self.volume * self.wet
        out = {}
        if self._u_prev is not None and dt > 0.0:
            du = (u - self._u_prev) / dt
            if grad_u is not None:
                du = du + grad_u @ (u - self.vel)
            out["pressure_gradient"] = rho * v_disp * du
            out["added_mass_reaction"] = self.added_mass_coeff * rho * v_disp * du
        else:
            out["pressure_gradient"] = np.zeros(3)
            out["added_mass_reaction"] = np.zeros(3)
        self._u_prev = u.copy()
        self.water_velocity = u
        v_rel = self.vel - u
        if self.fixed_cd is not None:
            speed = math.sqrt(float(v_rel @ v_rel))
            r = self.drag_radius
            out["drag"] = -0.5 * rho * self.wet * self.fixed_cd * math.pi * r * r * speed * v_rel
        else:
            out["drag"] = self.wet * fluid.sphere_drag(v_rel, self.drag_radius, rho, env.nu_w, self.drag_shape_factor)
        out["weight"] = np.array([0.0, -(self.mass - rho * v_disp) * env.g, 0.0])
        return out

    def acceleration(self, external: np.ndarray, u: np.ndarray, dt: float, grad_u: np.ndarray | None = None,
                     line_damping: tuple[float, np.ndarray] | None = None, line_stiffness: float = 0.0) -> np.ndarray:
        """加速度。抗力は線形化して陰的に扱う（質量に dt·c を足すのと同じ）。

        エサの落ちた軽いハリ（約 0.03 g）は、球の抗力とハリス半分の抗力 c が m/dt を超えると、陽的なオイラー法では
        速度が毎刻み反転して発散し、偽の合わせ切れが出ていた（竿 0.6 rad / 0.15 s 以上）。
        line_damping: (c, t) 糸の抗力の減衰係数 [kg/s] と糸の向き（糸に垂直な成分だけに働く）。
        line_stiffness: 張った糸の軸方向のばね定数 [N/m]。与えると軸方向も陰的に扱う（質量に dt²·k を足すのと同じ）。
        """
        # 2D（z = 0 の面）で与えられた外力・流速・流速勾配は 3D に埋め込む
        external, u = _pad3(external), _pad3(u)
        if grad_u is not None and grad_u.shape != (3, 3):
            g3 = np.zeros((3, 3))
            g3[:2, :2] = grad_u
            grad_u = g3
        forces = self.fluid_forces(u, dt, grad_u)
        self.last_forces = forces
        total = forces["pressure_gradient"] + forces["added_mass_reaction"] + forces["drag"] + forces["weight"] + external
        m = self.effective_mass()
        v_rel = self.vel - u
        sp = math.sqrt(float(v_rel @ v_rel))
        c = math.sqrt(float(forces["drag"] @ forces["drag"])) / sp if sp > 1e-12 else 0.0
        m_n = m + dt * c
        if line_damping is None:
            return total / m_n
        c_l, t = line_damping
        along = float(total @ t) * t
        return along / (m_n + dt * dt * line_stiffness) + (total - along) / (m_n + dt * c_l)

    def integrate(self, acc: np.ndarray, dt: float) -> None:
        self.vel += acc * dt
        self.pos += self.vel * dt


def _pad3(v) -> np.ndarray:
    v = np.asarray(v, dtype=float)
    return v if len(v) == 3 else np.array([v[0], v[1], 0.0])


class Sinker(PointBody):
    def __init__(self, line: LineParams, mass: float, env: EnvParams):
        super().__init__("sinker", env)
        self._mass = mass
        self._volume = mass / line.sinker_density
        self.added_mass_coeff = line.sinker_added_mass_coeff
        self.drag_shape_factor = line.sinker_drag_shape_factor

    @property
    def mass(self) -> float:
        return self._mass

    @property
    def volume(self) -> float:
        return self._volume


class BaitState(enum.Enum):
    FREE = "free"  # 水中を自由に動く（ハリス先端）
    IN_MOUTH = "in_mouth"  # 魚の口腔内（ハリも口の中）
    HOOKED = "hooked"  # 口掛かり成立
    FOUL = "foul"  # スレ掛かり
    DETACHED = "detached"  # ハリスが切れて仕掛けから外れた


class BaitHook(PointBody):
    """ハリ＋エサの複合体（文書 §3.4）。エサが溶けきるとハリだけになる。"""

    def __init__(self, name: str, hook: HookParams, bait: BaitParams, has_bait: bool, env: EnvParams):
        super().__init__(name, env)
        self.hook_p = hook
        self.bait_p = bait
        d = bait.diameter
        self.bait_volume = math.pi * d**3 / 6.0 if has_bait else 0.0
        self.added_mass_coeff = bait.added_mass_coeff
        if not bait.use_re_dependent_drag:
            self.fixed_cd = bait.drag_coeff
        self.state = BaitState.FREE
        self.holder = None  # 咥えている魚
        self.dissolve_rate = 0.0  # 直近の溶解速度 [m^3/s]（匂いの湧き出し）
        self.dissolve_factor = 1.0  # 溶解率の倍率（バラケは食わせより速くほどける）
        self.particle_fraction = 0.0  # 溶けた体積のうちバラケ粒子になる割合（残りが匂いの湧き出し）

    @property
    def hook_volume(self) -> float:
        return self.hook_p.mass / self.hook_p.density

    @property
    def has_bait(self) -> bool:
        return self.bait_volume > 0.0

    @property
    def mass(self) -> float:
        return self.hook_p.mass + self.bait_p.density * self.bait_volume

    @property
    def volume(self) -> float:
        return self.hook_volume + self.bait_volume

    @property
    def bait_diameter(self) -> float:
        return (6.0 * self.bait_volume / math.pi) ** (1.0 / 3.0)

    @property
    def bait_radius(self) -> float:
        return 0.5 * self.bait_diameter

    @property
    def size(self) -> float:
        """口裂を通過できるかの判定に使う代表寸法（エサがあればその直径、無ければハリ線径）。"""
        return self.bait_diameter if self.has_bait else self.hook_p.wire_diameter

    def strip_bait(self) -> None:
        self.bait_volume = 0.0
        self._u_prev = None

    def dissolve(self, dt: float) -> bool:
        """溶解を進める。エサ落ちした瞬間に True。"""
        if self.bait_volume <= 0.0:
            self.dissolve_rate = 0.0
            return False
        dv = self.vel - self.water_velocity
        rel = math.sqrt(float(dv @ dv))
        rate = self.dissolve_factor * self.bait_p.dissolve_rate * self.bait_volume * (1.0 + rel / self.bait_p.dissolve_flow_ref)
        self.dissolve_rate = rate
        self.bait_volume -= rate * dt
        if self.bait_diameter < self.bait_p.min_diameter:
            self.bait_volume = 0.0
            return True
        return False
