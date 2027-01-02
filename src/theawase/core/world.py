"""ワールド: 竿・道糸・ウキ・オモリ・ハリス・エサ・魚を物理的因果で結合する。

力の伝達経路（すべて張力のみの糸か流体を介し、直結係数は持たない）:

    手元(入力) → 竿(PRBM) ─道糸─ ウキ(剛体) ─道糸─ オモリ ─ハリス×2─ ハリ+エサ
                                                              │
                                       魚(剛体) ── 吸い込み流・魚体まわりの流れ ──┘
                                       （口の中ではハリス張力が口唇・組織を介して魚体に掛かる）

時間積分は全要素同時の半陰的オイラー法（シンプレクティック・オイラー）:
全状態から力を計算 → 速度更新 → 新速度で位置更新。更新順序による因果の歪みがない。
刻み dt_phys（既定 1 ms）で最も硬い糸の固有角振動数 ω に対し ω·dt が閾値を超える場合
（エサが溶けてハリだけになった等）は自動でサブステップに分割する。口内のハリと組織の
接触は hooking 側で dt_strike（0.1 ms）のサブステップに分けて解く（文書 §7.5, §9）。
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Callable, Sequence

import numpy as np

from theawase.core.fluid import line_cd

from theawase.core import rig_design
from theawase.core.fish.behavior import FishObservation, HeraBrain
from theawase.core.fish.body import Fish
from theawase.core.float_body import FloatBody
from theawase.core.groundbait import Groundbait
from theawase.core.hooking import (GeometricPunctureMouth, HookPhase, MouthModel, MouthOutcome, contact_site, mouth_facing,
                                   rupture_force)
from theawase.core.line import Tether
from theawase.core.mainline import SinkingLine, StraightLine
from theawase.core.params import CoreParams
from theawase.core.plane import FishPlane, rod3
from theawase.core.rod import Rod
from theawase.core.tackle import BaitHook, BaitState, Sinker
from theawase.core.wake import WakeField


@dataclass
class FishMood:
    """投をまたいで持ち越す魚の状態（ウワズリ）。caution_extra は警戒心の上乗せ、rise は泳層の浮き [m]。"""

    caution_extra: float = 0.0
    rise: float = 0.0

    def recovered(self, fraction: float) -> "FishMood":
        k = 1.0 - min(max(fraction, 0.0), 1.0)
        return FishMood(self.caution_extra * k, self.rise * k)


@dataclass
class Event:
    t: float
    kind: str  # capture / lip_block / expelled / slipped / shallow / hooked / foul / tippet_break / line_break / bait_dropped / hook_free / nibble / swallowed / alarm / startle
    detail: dict = field(default_factory=dict)


@dataclass
class BaitSnapshot:
    name: str
    pos: tuple[float, float]
    state: str
    bait_diameter: float
    tension: float
    hook_phase: str | None = None
    depth: float | None = None
    contact: str | None = None
    penetration: float | None = None
    holder: str | None = None  # 口内・掛かりのとき、その魚の名前
    pos3: tuple = ()  # 3D 位置 (x, y, z)。pos は (x, y)


@dataclass
class FishSnapshot:
    name: str
    pos: tuple[float, float]
    psi: float
    mouth: tuple[float, float]
    state: str
    gape: float
    flow_speed: float
    suction_phase: str
    holding: str | None
    yaw: float = 0.0  # 竿の面に対する魚の面の水平角 χ [rad]（plane.py）
    pivot_x: float = 0.0  # 魚の面の回転軸の x [m]
    pos3: tuple = ()  # 魚体の中心の 3D 位置（pos は魚の面の 2D 座標）
    mouth3: tuple = ()


@dataclass
class Snapshot:
    """描画・記録用の読み取り専用スナップショット。"""

    t: float
    rod_tip: tuple[float, float]
    rod_hinge: tuple[float, float]
    rod_pivot: tuple[float, float]
    rod_bend: float
    float_top: tuple[float, float]
    float_bottom: tuple[float, float]
    float_angle: float
    float_line_point: tuple[float, float]  # 道糸の竿側が掛かる点（上側のウキゴム）
    float_exposure_marks: float
    sinker: tuple[float, float]
    main_line_tension: float
    lower_line_tension: float
    baits: list[BaitSnapshot]
    fish: list[FishSnapshot]
    result: str | None
    main_line_points: tuple = ()  # 道糸の質点列（ウキ足 → 竿先）
    particles: tuple = ()  # バラケ粒子の位置 (x, y)
    particle_soluble: tuple = ()  # 各粒子の残りの可溶分（0〜1、描画の濃さ）
    # 3D（x 沖, y 上, z 釣り人から見て右）。上の (x, y) の項目は x–y 面への投影
    rod_tip3: tuple = ()
    rod_hinge3: tuple = ()
    rod_pivot3: tuple = ()
    rod_yaw: float = 0.0  # 手元で竿を左右に振った角 [rad]（+ で右）
    float_top3: tuple = ()
    float_bottom3: tuple = ()
    float_line_point3: tuple = ()
    sinker3: tuple = ()
    main_line_points3: tuple = ()


_SEG_SAMPLES = np.array([0.0, 0.25, 0.5, 0.75, 1.0])  # 糸の区間の流速の標本点（端・1/4・中点・3/4・端）


_SEG_COL = _SEG_SAMPLES[:, None]
_SEG_WEIGHTS = np.array([1.0, 4.0, 2.0, 4.0, 1.0]) / 12.0  # 同じ 5 点での Simpson の重み


def _norm(v) -> float:
    return math.sqrt(float(v @ v))


def _clamp(v: np.ndarray, limit: float) -> tuple[np.ndarray, bool]:
    n = math.sqrt(float(v @ v))
    if not math.isfinite(n):
        return np.zeros_like(v), True
    if n > limit:
        return v * (limit / n), True
    return v, False


def _clamp_scalar(x: float, limit: float) -> tuple[float, bool]:
    if not math.isfinite(x):
        return 0.0, True
    if abs(x) > limit:
        return math.copysign(limit, x), True
    return x, False


def _mu(a: float, b: float) -> float:
    return a * b / (a + b)


def _between_segments(r: np.ndarray, a: np.ndarray, b: np.ndarray) -> tuple[np.ndarray, float]:
    """中心の差が r（= c_a − c_b）の 2 線分 c_a + s·a, c_b + t·b（s, t ∈ [−1, 1]）の最短の向き（b → a の単位ベクトル）と距離。"""
    aa, bb, ab, ar, br = float(a @ a), float(b @ b), float(a @ b), float(a @ r), float(b @ r)
    den = aa * bb - ab * ab
    s = min(max((ab * br - bb * ar) / den, -1.0), 1.0) if den > 1e-9 * aa * bb else 0.0
    t = min(max((ab * s + br) / bb, -1.0), 1.0)
    s = min(max((ab * t - ar) / aa, -1.0), 1.0)
    d = r + s * a - t * b
    dist = math.sqrt(float(d @ d))
    return (d / dist, dist) if dist > 1e-9 else (np.array([0.0, 1.0, 0.0]), 0.0)


class World:
    def __init__(
        self,
        params: CoreParams | None = None,
        *,
        start: str = "hanging",
        with_fish: bool = True,
        brain_factory: Callable[[Fish, np.random.Generator], object] | None = None,
        mouth_factory: Callable[[CoreParams], MouthModel] | None = None,
        mood: FishMood | None = None,
        lengths: Sequence[float] | None = None,
    ):
        """start: "hanging"（ハリスが張って静止）/ "cast"（エサがオモリ脇にあり、なじみが進む）

        lengths: 魚 1 尾ずつの体長 [m]。与えるとその数だけ、大きさの違う魚を出す（params.for_length）。
        None なら fish.count 尾を、すべて体長 fish.length で出す。
        """
        self.params = p = params or CoreParams()
        env = p.env
        self.t = 0.0
        self.events: list[Event] = []
        self.result: str | None = None
        self.guard_trips = 0
        self.rng = np.random.default_rng(p.sim.seed)

        # --- 竿・ウキ・オモリ・ハリ ---
        self.rod = Rod(p.rod, env.rho_w, env.nu_w, p.line.main_cd_coeff, p.line.main_cd_exponent, p.line.normal_drag_coeff,
                       white_floor=p.line.main_cd_white_floor)
        self.float = FloatBody(p.float, env)
        exp_unbaited = p.float.exposure_marks_unbaited * p.float.mark_spacing
        # 沈んだ道糸がウキ足を下へ引く力（エサ無しのトップの出は道糸を張った状態で合わせる）
        self.main_attach_s = min(max(p.float.main_line_attach, 0.0), self.float.total_length)
        self.sinking_line = p.line.main_line_model == "sinking"
        self.line_load = self._estimate_line_load() if self.sinking_line else 0.0
        if p.line.sinker_mass is None:
            m_s = rig_design.sinker_mass_for_exposure(self.float, exp_unbaited, p.hook, 2, p.line, env,
                                                      line_load=self.line_load)
        else:
            m_s = p.line.sinker_mass
        self.sinker = Sinker(p.line, m_s, env)
        self.baits = [
            BaitHook("upper", p.hook, p.bait, p.bait.on_upper, env),
            BaitHook("lower", p.hook, p.bait, p.bait.on_lower, env),
        ]
        self.harisu_length = {"upper": p.line.tippet_upper_length, "lower": p.line.tippet_length}
        # バラケ（上バリ）: 食わせより速くほどけ、ほどけた分の一部が粒子になる
        gb = p.groundbait
        self.groundbait = Groundbait(gb, env, np.random.default_rng(p.sim.seed + 7919)) if gb.enabled else None
        if self.groundbait is not None and gb.on_upper:
            self.baits[0].dissolve_factor = gb.upper_dissolve_factor
            self.baits[0].particle_fraction = gb.release_fraction
            self.baits[1].dissolve_factor = gb.lower_dissolve_factor

        # --- 糸 ---
        L = p.line
        m_float = self.float.mass
        self.lower_line = Tether.make("lower", L.E, L.main_diameter, L.float_to_sinker, L.damping_ratio,
                                      _mu(m_float, self.sinker.effective_mass()), L.main_break)
        self.harisu = {
            b.name: Tether.make(f"harisu_{b.name}", L.E, L.tippet_diameter, self.harisu_length[b.name], L.damping_ratio,
                                _mu(self.sinker.effective_mass(), b.effective_mass()), L.tippet_break)
            for b in self.baits
        }

        # --- 初期配置（直立・静止のつり合い） ---
        rho = env.rho_w
        apparent = self.sinker.mass - rho * self.sinker.volume
        if start == "hanging":
            apparent += sum(b.mass - rho * b.volume for b in self.baits)
        elif start == "cast":
            apparent += sum(b.hook_p.mass * (1 - rho / b.hook_p.density) for b in self.baits)
        else:
            raise ValueError(f"未知の start: {start}")
        tip_y = rig_design.equilibrium_exposure(self.float, apparent + self.line_load / env.g, env)
        rod_tip = self.rod.tip()
        attach_y = tip_y - (self.float.total_length - self.main_attach_s)
        dy = rod_tip[1] - attach_y
        dist = L.initial_slack_ratio * L.air_length
        dx = math.sqrt(max(dist * dist - dy * dy, 0.0))
        self.float.place_upright(tip_y, rod_tip[0] + dx)
        if self.sinking_line:
            self.main_line = self._make_main_line(self.float.point(self.main_attach_s), rod_tip)
        else:
            self.main_line = StraightLine(Tether.make("main", L.E, L.main_diameter, L.air_length, L.damping_ratio,
                                                      _mu(p.rod.tip_mass_eq, m_float), L.main_break))
        stretch = apparent * env.g / self.lower_line.stiffness
        self.sinker.pos = self.float.bottom_point() - np.array([0.0, L.float_to_sinker + stretch, 0.0])
        for b in self.baits:
            if start == "hanging":
                w = (b.mass - rho * b.volume) * env.g
                b.pos = self.sinker.pos - np.array([0.0, self.harisu_length[b.name] + w / self.harisu[b.name].stiffness, 0.0])
            else:
                b.pos = self.sinker.pos + np.array([0.004 if b.name == "upper" else -0.004, 0.0, 0.0])

        # --- 魚 ---
        self.wake = WakeField(p.wake, env.rho_w)
        self.mouth_model: MouthModel = mouth_factory(p) if mouth_factory else GeometricPunctureMouth(p)
        self.fish: list[Fish] = []
        self._fish_attach: dict[str, np.ndarray] = {}
        self._s1_prev: dict[tuple[str, str], float] = {}
        self.mood_in = mood or FishMood()
        self._rod_moved_t = -math.inf  # 最後に竿を動かしていた時刻
        self._spook_until: dict[str, float] = {}
        self._yaw_rng = np.random.default_rng([p.sim.seed, 0x7A77])
        self._contact_rng = np.random.default_rng([p.sim.seed, 0xC0A7])  # 接触への反応（既存の乱数列を変えない）
        self._line_damp: dict[str, tuple[float, np.ndarray]] = {}  # 糸 → (端の減衰係数, 糸の向き)、_morison
        self._released_at: dict[tuple[str, str], float] = {}  # (エサ, 魚) → 口から離した時刻
        self._beside: set[tuple[str, str]] = set()  # (糸, 魚): すでに体の脇にある糸（いったん離れるまで接触にしない）
        self._touching: dict[tuple[str, str], tuple[float, float]] = {}  # (糸, 魚) → (触れ始めた時刻, 押しのけ量の最大)
        if with_fish:
            lower = self.baits[1]
            home_rng = np.random.default_rng([p.sim.seed, 0x40AE])
            side_rng = np.random.default_rng([p.sim.seed, 0x51DE])  # 竿の側・沖の側のどちらから寄るか（別の乱数列）
            sizes = [p.fish.length] * p.fish.count if lengths is None else [float(x) for x in lengths]
            for i, length in enumerate(sizes):
                child = np.random.default_rng(self.rng.integers(2**63))
                fish = Fish(f"fish{i}", p.for_length(length))
                fish.brain = brain_factory(fish, child) if brain_factory else HeraBrain(
                    p.behavior, p.hold, child, water_temp=p.env.water_temp, caution_extra=self.mood_in.caution_extra)
                fish.rng = child
                side = -1.0 if side_rng.random() < p.fish.near_side_prob else 1.0
                fish.home = lower.pos[:2] + np.array(p.fish.home_offset) * np.array([side, 1.0]) + np.array([0.0, -0.05 * i + self.mood_in.rise])
                # 待機位置を散らす。大きさを揃えるときの 1 尾目だけは散らさない（従来の乱数列と位置を変えない）
                if (i > 0 or lengths is not None) and p.fish.home_spread > 0.0:
                    ang, rad = home_rng.uniform(0.0, 2.0 * math.pi), p.fish.home_spread * math.sqrt(home_rng.uniform())
                    fish.home = fish.home + rad * np.array([math.cos(ang), math.sin(ang)])
                fish.body.pos = fish.home.copy()
                to_bait = lower.pos[:2] - fish.home
                fish.body.psi = math.atan2(to_bait[1], to_bait[0])
                # 魚の面の水平角 χ（竿の面からのずれ）。寄ってくる方位は一様とする［モデル］。
                # 既存の乱数列を変えないよう別の乱数で引く
                spread = p.fish.yaw_spread
                yaw = float(self._yaw_rng.uniform(-spread, spread)) if spread > 0.0 else 0.0
                fish.plane = FishPlane(yaw, float(lower.pos[0]))
                self.fish.append(fish)
                d3 = fish.plane.point(fish.home) - lower.pos
                fish.bearing = math.atan2(float(d3[2]), float(d3[0]))
        self._mouths = {f.name: self.mouth_model if f.params is p else (mouth_factory or GeometricPunctureMouth)(f.params)
                        for f in self.fish}

    def _fish_contact(self, fish_ext: dict[str, list]) -> None:
        """魚どうしの体の接触。体を「体軸の線分＋太さ（横は体幅、上下は体高の半分）」とみなし、重なった分だけ押し返す［モデル］。"""
        k = self.params.contact.fish_stiffness
        if k <= 0.0:
            return
        rods = []
        for f in self.fish:
            fp = f.params.fish
            rods.append((f.plane.point(f.body.pos), 0.5 * (fp.length - fp.body_width) * f.plane.vec(f.body.axis()), fp))
        for i, (ci, ai, fi) in enumerate(rods):
            for j in range(i + 1, len(rods)):
                cj, aj, fj = rods[j]
                r = ci - cj
                if math.sqrt(float(r @ r)) > 0.5 * (fi.length + fj.length + fi.body_depth + fj.body_depth):
                    continue
                n, dist = _between_segments(r, ai, aj)
                nv2 = float(n[1]) ** 2
                nh2 = max(1.0 - nv2, 0.0)
                reach = 0.5 * (math.sqrt(fi.body_width**2 * nh2 + fi.body_depth**2 * nv2)
                               + math.sqrt(fj.body_width**2 * nh2 + fj.body_depth**2 * nv2))
                if dist >= reach:
                    continue
                push = k * (reach - dist) * n
                a, b = self.fish[i], self.fish[j]
                fish_ext[a.name].append((a.body.pos.copy(), a.plane.to_plane(push)))
                fish_ext[b.name].append((b.body.pos.copy(), b.plane.to_plane(-push)))

    # ------------------------------------------------------------------
    # 入力
    # ------------------------------------------------------------------
    def set_hand(self, pivot, angle: float, pivot_vel=(0.0, 0.0), angle_rate: float = 0.0,
                 yaw: float = 0.0, yaw_rate: float = 0.0) -> None:
        """手元の入力: 位置（2D または 3D）・竿の仰角・竿を左右に振る角 yaw（+x から +z へ）とその変化率。"""
        self.rod.set_hand(np.asarray(pivot, float), angle, np.asarray(pivot_vel, float), angle_rate, yaw, yaw_rate)

    def mouth3(self, f: Fish) -> np.ndarray:
        """魚の口の 3D 位置。"""
        return f.plane.point(f.body.mouth())

    # ------------------------------------------------------------------
    # 補助
    # ------------------------------------------------------------------
    def _emit(self, kind: str, **detail) -> None:
        clean = {k: (float(v) if isinstance(v, (np.floating, float)) else v) for k, v in detail.items()}
        self.events.append(Event(self.t, kind, clean))

    def scent_at(self, pt: np.ndarray) -> float:
        """エサの溶解を湧き出しとする定常拡散・減衰場の濃度 [kg/m^3]。"""
        sp = self.params.scent
        pt = rod3(pt)
        c = 0.0
        for b in self.baits:
            if b.state is not BaitState.FREE or b.dissolve_rate <= 0.0:
                continue
            r = max(_norm(pt - b.pos), b.bait_radius, 1e-3)
            q = b.bait_p.density * b.dissolve_rate * (1.0 - b.particle_fraction)
            c += q / (4.0 * math.pi * sp.diffusivity * r) * math.exp(-r / sp.decay_length)
        if self.groundbait is not None:
            src, q = self.groundbait.scent_sources()
            if q.size:
                r = np.maximum(np.hypot(*(src - pt[:2]).T), 1e-3)  # バラケ粒子は x–y 面で扱う
                c += float(np.sum(q / (4.0 * math.pi * sp.diffusivity * r) * np.exp(-r / sp.decay_length)))
        return c

    def nibble_particle(self, f: Fish, target: BaitHook | None) -> np.ndarray | None:
        """サワリで狙えるバラケ粒子（狙いのエサの近く、魚の口に近い側）。粒子系が無効なら None。"""
        if self.groundbait is None or target is None:
            return None
        return self.groundbait.nearest_to(target.pos[:2], self.params.groundbait.nibble_search, prefer=f.body.mouth())

    def water_velocity(self, pt: np.ndarray) -> np.ndarray:
        """点 pt（2D なら z = 0、3D）での水の速度（魚体の流れ・吸い込み流・後流の渦輪・呼吸の流れ）。入力と同じ次元で返す。"""
        return self.water_velocity_many(np.asarray(pt, float)[None, :])[0]

    def water_velocity_many(self, pts: np.ndarray) -> np.ndarray:
        """竿の面の複数点 (n, 2) での水の速度 (n, 2)。

        魚体が押しのける流れ（等価球の双極子）・後流の渦輪・呼吸の流れは 3D（plane.py）で求めて竿の面の成分を取る。
        吸い込み流は口軸まわりに軸対称とし、口軸からの距離を 3D で測る（魚の面の中では従来の 2D と同じ）。
        """
        pts = np.asarray(pts, float)
        n = len(pts)
        dim = pts.shape[1]
        if not self.fish:
            return np.zeros((n, dim))
        p3 = pts if dim == 3 else np.column_stack((pts, np.zeros(n)))
        u3 = self.wake.velocity3(p3)
        for f in self.fish:
            b = f.body
            c3, v3 = f.plane.point(b.pos), f.plane.vec(b.vel)
            r_vec = p3 - c3
            r = np.sqrt(np.einsum("nk,nk->n", r_vec, r_vec))
            big_r = b.sphere_radius
            inside = r <= big_r
            rs = np.where(inside, big_r, r)
            rh = r_vec / rs[:, None]
            un = rh @ v3
            coef = big_r**3 / (2.0 * rs**3)
            ub = coef[:, None] * (3.0 * un[:, None] * rh - v3[None, :])
            ub[inside] = v3
            u3 += ub
            if self.params.wake.enabled:
                u3 += self.wake.respiration_velocity3(p3, f, self.t)
            if getattr(f.suction, "_u", 1.0) != 0.0:
                # 口軸まわりに軸対称: 口軸に沿う距離 a と口軸からの距離 ρ の 2D の点で求めて 3D へ戻す
                mouth, axis, normal = b.mouth(), b.axis(), b.normal()
                m3, a3, n3 = f.plane.point(mouth), f.plane.vec(axis), f.plane.vec(normal)
                # 口から到達距離より遠い点の流れは 0 なので呼ばない。
                # reach() を持たない差し替えモデルでは全点を評価する
                reach = getattr(f.suction, "reach", None)
                rmax = 1.001 * reach() if reach is not None else math.inf
                rels = p3 - m3
                far = (rels**2).sum(axis=1) > rmax * rmax
                for i in np.flatnonzero(~far):
                    rel = rels[i]
                    a = float(rel @ a3)
                    radial = rel - a * a3
                    rho = math.sqrt(float(radial @ radial))
                    er = radial / rho if rho > 1e-12 else n3
                    u2 = f.suction.flow_at(mouth + a * axis + rho * normal, mouth, axis)
                    u3[i] += float(u2 @ axis) * a3 + float(u2 @ normal) * er
        return u3 if dim == 3 else u3[:, :2]

    def velocity_gradient(self, pt: np.ndarray, eps: float = 5e-4) -> np.ndarray:
        """流速勾配 J_ij = ∂u_i/∂x_j（中心差分）。pt の次元（2D/3D）で返す。"""
        pt = np.asarray(pt, float)
        dim = len(pt)
        ek = eps * np.eye(dim)
        u = self.water_velocity_many(np.concatenate((pt + ek, pt - ek)))
        return ((u[:dim] - u[dim:]) / (2 * eps)).T

    def _attached_point(self, b: BaitHook) -> tuple[np.ndarray, np.ndarray]:
        f = b.holder
        off = self._fish_attach[b.name]
        hp = f.body.pos + off[0] * f.body.axis() + off[1] * f.body.normal()
        return hp, f.body.point_velocity(hp)

    def _attached_point3(self, b: BaitHook) -> tuple[np.ndarray, np.ndarray]:
        hp, hv = self._attached_point(b)
        pl = b.holder.plane
        return pl.point(hp), pl.vec(hv)

    def _attach_to_fish(self, b: BaitHook, f: Fish, pt: np.ndarray) -> None:
        r = pt - f.body.pos
        self._fish_attach[b.name] = np.array([r @ f.body.axis(), r @ f.body.normal()])

    def _release(self, f: Fish, pos: np.ndarray, vel: np.ndarray, strip_bait: bool) -> None:
        b = f.held
        if b is None:
            return
        self._released_at[(b.name, f.name)] = self.t  # 吐いた直後のハリスは口から出ていく途中（接触にしない）
        # 咥えられている間は他の魚との接触を解いていないので、いま重なっている体は脇にあるとみなす（離れれば自動で外れる）
        self._beside.update((b.name, g.name) for g in self.fish)
        b.pos = np.array(pos, float)
        b.vel = np.array(vel, float)
        b._u_prev = None
        if strip_bait:
            b.strip_bait()
        b.state = BaitState.FREE
        b.holder = None
        f.held = None
        f.mouth_state = None
        f.suction.set_holding(False)
        self._s1_prev[(f.name, b.name)] = f.body.to_mouth_frame(f.plane.unpoint(b.pos))[0]

    def _alarm(self, f: Fish, reason: str) -> None:
        """魚を驚かせる（同じ出来事で何度も数えないよう 1 秒の不応期を置く）。"""
        if self.t < self._spook_until.get(f.name, -1.0):
            return
        self._spook_until[f.name] = self.t + 1.0
        # 警戒（投をまたぐウワズリ）を上げるのは釣り人が竿を動かした結果だけ。魚が自分の動きでハリを外したときは離れるだけ
        angler = reason in ("spooked", "line_touch") or self.t - self._rod_moved_t <= self.params.behavior.angler_blame_time
        handler = getattr(f.brain, "alarm", None)
        if not angler:
            handler = getattr(f.brain, "startle", handler)
        if handler is not None:
            handler()
        self._emit("alarm" if angler else "startle", fish=f.name, reason=reason)

    def set_activity(self, activity: float | None) -> None:
        """魚の活性 a ∈ [0, 1] を外から与える（ゲーム画面の活性バー）。None で空腹度 × 水温係数に戻す。"""
        for f in self.fish:
            if hasattr(f.brain, "activity_override"):
                f.brain.activity_override = None if activity is None else min(max(float(activity), 0.0), 1.0)

    def set_intake_time(self, seconds: float | None) -> None:
        """吸い込みの始まりから口を閉じ終わるまでの時間 [s] を外から与える（ゲーム画面の吸い込みバー）。None で params の値に戻す。"""
        for f in self.fish:
            f.suction.set_intake_time(seconds)

    def set_hold_median(self, seconds: float | None) -> None:
        """咥えている時間の上限の中央値 T̃_h [s] を外から与える（ゲーム画面の咥えバー）。None で params の値に戻す。

        次に咥えたときから効く。今咥えている魚の時間は変えない。
        """
        if seconds is not None and not seconds > 0.0:
            raise ValueError(f"咥えている時間は 0 より大きい値にしてください（{seconds!r}）")
        for f in self.fish:
            if hasattr(f.brain, "hold_median_override"):
                f.brain.hold_median_override = seconds

    def mood_out(self) -> FishMood:
        """この投の終わりの魚の状態（次の投へ持ち越す）。空振り等の回数だけ泳層が浮く。"""
        bp = self.params.behavior
        caution = self.mood_in.caution_extra
        alarms = 0
        for f in self.fish:
            caution = max(caution, getattr(f.brain, "caution_extra", 0.0))
            alarms = max(alarms, getattr(f.brain, "alarms", 0))
        return FishMood(caution, self.mood_in.rise + bp.miss_rise * alarms)

    def _make_main_line(self, foot: np.ndarray, rod_tip: np.ndarray) -> SinkingLine:
        """道糸: ウキ足から斜め下へ沈み、竿寄りで水面に出て竿先へ（道糸を沈めた状態から始める）。"""
        L, env = self.params.line, self.params.env
        foot, rod_tip = rod3(foot), rod3(rod_tip)
        span = foot[0] - rod_tip[0]
        zl = lambda x: rod_tip[2] + (foot[2] - rod_tip[2]) * (x - rod_tip[0]) / span if abs(span) > 1e-9 else foot[2]
        xl = foot[0] - L.main_sink_span * span
        low = np.array([xl, -max(L.main_sink_depth, -foot[1] + 0.01), zl(xl)])
        path = [foot, low]
        if rod_tip[1] > 0.0:  # 竿先が水面より上なら、竿寄りで水面に出る
            xe = rod_tip[0] + L.main_entry_span * span
            path.append(np.array([xe, 0.0, zl(xe)]))
        path.append(rod_tip)
        length = float(sum(np.linalg.norm(path[i + 1] - path[i]) for i in range(len(path) - 1)))
        line = SinkingLine("main", L.E, L.main_diameter, L.main_density, length, L.main_links,
                           L.damping_ratio, L.main_break, env.rho_w, env.g, L.normal_drag_coeff,
                           L.main_tangent_drag_coeff, L.main_added_mass_coeff,
                           L.main_cd_coeff, L.main_cd_exponent, env.nu_w, L.main_cd_white_floor)
        line.place(path)
        return line

    def _estimate_line_load(self) -> float:
        """沈んだ道糸がウキ足を下へ引く力の目安 [N]（オモリ合わせ用）: ウキ側の端の区間の半分の水中重量。

        たるんだ道糸は手前へ寄るウキと一緒に形を変え、ウキ足に掛かる下向きの力はこの程度に落ち着く
        （両端を固定して道糸だけなじませると約 10 倍の値になり、投入直後にウキが 1 目盛りほど浮き上がっていた）。
        """
        L, env = self.params.line, self.params.env
        area = math.pi * (0.5 * L.main_diameter) ** 2
        path_len = L.air_length  # 区間長の目安
        l0 = path_len / max(L.main_links, 1)
        return 0.5 * l0 * (L.main_density - env.rho_w) * area * env.g

    def _substeps(self, dt: float) -> int:
        # ウキに掛かる糸（道糸の端の区間・ウキ〜オモリ）の、回転を含むウキの見かけの質量での固有角振動数の和。
        # 細いウキは回転の慣性が小さい。ウキが速く振れているときは、この見積もりの 0.6 倍の ω·dt でも
        # 道糸の張り・たるみとウキの振れが毎刻み入れ替わって発散した（斜め合わせで確認）ので、そのときだけ
        # 余裕を 3 倍（ω で √3 倍）にする。傾いているだけのときは、法線抗力を陰的に解くようにしてからは
        # 細かくしなくても安定する（斜め 0〜90°・3 シードでガード作動 0）。傾いたウキは合わせの後や竿を
        # 下げた後に数秒続き、その間ずっと刻みが 2 倍になって計算が実時間に追いつかなくなっていた
        fl = self.float
        m_n = getattr(fl, "_m_normal", fl.mass)
        i_eff = getattr(fl, "_i_eff", fl.inertia)
        w2_float = 0.0
        for s_pt, k in ((self.main_attach_s, self.main_line.stiffness), (0.0, self.lower_line.stiffness)):
            r = s_pt - fl.s_com
            w2_float += k * (1.0 / m_n + r * r / i_eff)
        if float(fl.w @ fl.w) > 25.0:
            w2_float *= 3.0
        m_s = self.sinker.effective_mass()
        m_fl = fl.axial_mass
        w2 = self.main_line.stiffness * (1.0 / self.params.rod.tip_mass_eq + 1.0 / m_fl)
        w2 = max(w2, self.lower_line.stiffness * (1.0 / m_fl + 1.0 / m_s), w2_float)
        for b in self.baits:
            tether = self.harisu[b.name]
            if tether.broken:
                continue
            mb = b.effective_mass() if b.state is BaitState.FREE else 1.0e3
            if b.state is BaitState.FREE and not b.has_bait:
                mb += tether.stiffness * dt * dt  # 裸のハリは糸の軸方向も陰的に解く（tackle.PointBody.acceleration）
            w2 = max(w2, tether.stiffness * (1.0 / m_s + 1.0 / mb))
        return max(1, int(math.ceil(math.sqrt(w2) * dt / self.params.sim.max_omega_dt)))

    def _morison(self, tether: Tether, va: np.ndarray, vb: np.ndarray, pa: np.ndarray, pb: np.ndarray,
                 flow_key: str | None = None) -> tuple[np.ndarray, np.ndarray]:
        """水中の糸区間の法線抗力（Morison 型）を両端の力に直す。

        まっすぐな糸の速度は両端の間で直線的に変わるので、区間上の位置 s（0〜1）での抗力の線密度 f(s) を
        形状関数で配分する（仮想仕事の原理）: F_a = L∫(1−s) f ds, F_b = L∫ s f ds。
        半区間がすべて端の速度で動くとみなすと、片端だけが動くとき動く端の抗力が約 1.8 倍になり、アワセの伝達が
        約 30 ms 遅れていた（多リンクの糸との比較、調査メモ §7.25）。

        抗力は水に対する相対速度 v − u_w で求める（調査レポート「ヘラブナのアタリとウキ挙動」§2.3, §5-1）。
        u_w は魚の流れ（体の双極子流＋吸い込み流）の 5 点の標本。水面より上の部分には働かない。
        C_D は糸径基準の Re で決める（line.tether_cd_re。道糸と同じ max(山邉らの式 a·Re^b, White の近似)、§5-2）。
        flow_key を与えると、端 b の減衰係数（端 b の速度に対する、糸に垂直な成分）を self._line_damp に残す。
        """
        if max(len(va), len(vb), len(pa), len(pb)) == 3:
            va, vb, pa, pb = rod3(va), rod3(vb), rod3(pa), rod3(pb)
        d = pb - pa
        ln = math.sqrt(float(d @ d))
        if ln < 1e-9 or tether.broken:
            return np.zeros(len(d)), np.zeros(len(d))
        t = d / ln
        L, env = self.params.line, self.params.env
        v = va + _SEG_COL * (vb - va)
        if L.tether_water_flow and self.fish:
            u = getattr(self, "_seg_flow", {}).get(flow_key) if flow_key else None
            if u is None:
                u = self.water_velocity_many(pa + _SEG_COL * d)
            v = v - u
        v = v - (v @ t)[:, None] * t
        sp = np.sqrt(np.einsum("ij,ij->i", v, v))
        if L.tether_cd_re and L.main_cd_coeff > 0.0:  # 道糸と同じ Re 依存の C_D（低 Re は White の下限）
            re = np.minimum(np.maximum(sp * tether.diameter / env.nu_w, 1.0), 1.0e4)
            cd = line_cd(re, L.main_cd_coeff, L.main_cd_exponent, L.main_cd_white_floor)
        else:
            cd = L.normal_drag_coeff
        c = 0.5 * env.rho_w * tether.diameter * ln * _SEG_WEIGHTS * cd * sp  # 標本点ごとの減衰係数 [kg/s]
        if pa[1] > -0.001 or pb[1] > -0.001:  # 水面の前後 1 mm でなめらかに切り替える（mainline と同じ）
            c = c * np.minimum(np.maximum(0.5 - (pa[1] + _SEG_SAMPLES * d[1]) / 0.002, 0.0), 1.0)
        if flow_key is not None:
            self._line_damp[flow_key] = (float(c @ _SEG_SAMPLES**2), t)
        f = -c[:, None] * v
        return (1.0 - _SEG_SAMPLES) @ f, _SEG_SAMPLES @ f

    def _contact_detour(self, pa: np.ndarray, pb: np.ndarray, key: str | None = None):
        """糸の区間 pa→pb（竿の面）が魚体の楕円体を通るとき、糸が体の脇を回る点を返す（2.5D の接触）。

        魚体は自分の面の中の楕円体（半軸 = 体長/2・体高/2・体幅/2 × hull_scale、plane.py で 3D に置く）。
        区間上で楕円体に最も深く入る点 P* を、竿の面の中で区間に垂直に、近い側の表面まで押し出した点 q を
        糸が通るとみなす（摩擦なしの滑車）。近い側は楕円体の表面の外向きの法線で決める（触れた瞬間の押しのけ量は 0）。
        横腹に触れた糸（法線がほぼ面に垂直で、side_normal_cos 未満しか面内を向かない）は、面内で押し出すと
        わずかに触れただけで体高・体長の側へ数 mm 跳ぶ。このときは体の脇を滑っているとみなし、離れるまで接触にしない。
        魚が斜めを向くと断面の中心は魚の中心とずれるので、魚の中心から見た側で選ぶと糸が体の反対側へ瞬間移動する。
        魚の運動量は糸の張力より桁違いに大きいので、接触は糸の経路を決める変位の拘束として扱う（調査レポート「ヘラブナのアタリとウキ挙動」§2.4）。
        端（エサ・オモリ）が体の中にあるとき（口元のエサなど）は口の扱いに任せて接触にしない。
        端が体の中にある間や吐いた直後（release_grace）に体と重なった糸は、体の脇（面の手前か奥）を通っている。
        その扱いが終わった瞬間に押し出すと糸が数 mm 瞬間移動してハリスが急に張るので、いったん体から離れるまで接触にしない。
        戻り値: (q, 魚, q の速度, 押しのけ量 λ, 吻端からの位置の比 ξ) または None
        """
        cp = self.params.contact
        if not cp.enabled or not self.fish:
            return None
        pa, pb = rod3(pa), rod3(pb)
        d2 = pb - pa
        seg = math.sqrt(float(d2 @ d2))
        if seg < 1e-6:
            return None
        n2 = np.array([-d2[1], d2[0], 0.0]) / max(math.hypot(d2[0], d2[1]), 1e-12)  # 区間に垂直な鉛直面内の向き
        pax, pay, paz = pa.tolist()
        dx_, dy_, dz_ = d2.tolist()
        best = None
        grace = self.params.contact.release_grace
        for f in self.fish:
            beside = key is not None and self.t - self._released_at.get((key, f.name), -1e9) < grace
            b, pl, fp = f.body, f.plane, f.params.fish
            semi = cp.hull_scale * np.array([0.5 * fp.length, 0.5 * fp.body_depth, 0.5 * fp.body_width])
            r_far2 = (1.001 * float(semi.max())) ** 2
            c3 = pl.point(b.pos)
            cx, cy, cz = float(c3[0]) - pax, float(c3[1]) - pay, float(c3[2]) - paz
            s_c = min(max((cx * dx_ + cy * dy_ + cz * dz_) / (seg * seg), 0.0), 1.0)
            if (cx - s_c * dx_) ** 2 + (cy - s_c * dy_) ** 2 + (cz - s_c * dz_) ** 2 > r_far2:
                self._beside.discard((key, f.name))  # 外接球にも届かない
                continue
            e1, e2 = pl.vec(b.axis()), pl.vec(b.normal())
            e3 = np.array([e1[1] * e2[2] - e1[2] * e2[1], e1[2] * e2[0] - e1[0] * e2[2], e1[0] * e2[1] - e1[1] * e2[0]])
            E = np.vstack((e1, e2, e3)) / semi[:, None]
            q0 = E @ (pa - c3)
            qd = E @ d2
            if float(q0 @ q0) > (1.0 + math.sqrt(float(qd @ qd))) ** 2:
                self._beside.discard((key, f.name))
                continue
            q1 = q0 + qd
            if float(q0 @ q0) < 1.0 or float(q1 @ q1) < 1.0:
                beside = True  # 端が体の中（口元のエサなど）。口の扱いに任せる
            s_star = min(max(-float(q0 @ qd) / max(float(qd @ qd), 1e-18), 0.0), 1.0)
            qs = q0 + s_star * qd
            rho2 = float(qs @ qs)
            if rho2 >= 1.0:
                self._beside.discard((key, f.name))
                continue
            if beside and key is not None:
                self._beside.add((key, f.name))
            if beside or (key, f.name) in self._beside:
                continue
            p_star = pa + s_star * d2
            # 押し出す向き: 区間に垂直な鉛直面内の向き n2 のうち、近い側の表面へ向かう側（楕円体の正規化座標で
            # qs と同じ側）。魚の中心から見た側で選ぶと、魚が斜めを向いたとき糸が体の反対側へ瞬間移動する
            nn = n2
            qn = E @ nn
            if float(qs @ qn) < 0.0:
                nn, qn = -n2, -qn
            if key is not None and (key, f.name) not in self._touching:
                grad = E.T @ qs  # 触れた点での外向きの法線（正規化前）
                if float(grad @ nn) < cp.side_normal_cos * math.sqrt(float(grad @ grad)):
                    self._beside.add((key, f.name))  # 横腹に触れた: 体の脇を滑る
                    continue
            A, B = float(qn @ qn), 2.0 * float(qs @ qn)
            lam = (-B + math.sqrt(B * B - 4.0 * A * (rho2 - 1.0))) / (2.0 * A)
            if best is None or lam > best[3]:
                q = p_star + lam * nn
                q_fish = pl.unpoint(q)
                vq = pl.vec(b.point_velocity(q_fish))
                xi = (0.5 * fp.length - float((q - c3) @ e1)) / fp.length
                best = (q, f, vq, lam, xi)
        return best

    def _tether_force(self, tether: Tether, key: str, pa, va, pb, vb, fish_ext) -> tuple[np.ndarray, np.ndarray]:
        """糸の両端に働く力 (端 a, 端 b)。魚体に触れていれば体の脇を回る経路の長さで張力を求め、反力を魚に渡す。"""
        self._contact_used.add(key)
        pa, va, pb, vb = rod3(pa), rod3(va), rod3(pb), rod3(vb)
        hit = self._contact_detour(pa, pb, key) if not tether.broken else None
        if hit is None:
            for k in [k for k in self._touching if k[0] == key]:
                t0, lam_max = self._touching.pop(k)
                self._emit("line_release", line=key, fish=k[1], duration=self.t - t0, max_push=lam_max)
            fa = tether.force_on_a(pa, va, pb, vb)
            return fa, -fa
        q, f, vq, lam, xi = hit
        ra, rb = q - pa, q - pb
        la, lb = max(float(np.linalg.norm(ra)), 1e-9), max(float(np.linalg.norm(rb)), 1e-9)
        ua, ub = ra / la, rb / lb
        rate = float((vq - va) @ ua) + float((vq - vb) @ ub)
        t = tether.tension_from(la + lb, rate)
        tether.tension = t
        tether.peak_tension = max(tether.peak_tension, t)
        fa, fb = t * ua, t * ub
        if t > 0.0:
            fish_ext[f.name].append((f.plane.unpoint(q), f.plane.to_plane(-(fa + fb))))
        k = (key, f.name)
        if k not in self._touching:
            self._touching[k] = (self.t, lam)
            front = xi < self.params.contact.zeta_point
            self._emit("line_touch", line=key, fish=f.name, xi=xi, front=front)
            # ζ ポイント（Sulaeman et al. 1999）より前で触れると後退しうる。後ろで触れたときは反応しない
            if front and self._contact_rng.random() < self.params.contact.front_alarm_prob:
                self._alarm(f, "line_touch")
        else:
            t0, lam_max = self._touching[k]
            self._touching[k] = (t0, max(lam_max, lam))
        return fa, fb

    # ------------------------------------------------------------------
    # 時間発展
    # ------------------------------------------------------------------
    def step(self, dt: float | None = None) -> None:
        dt = self.params.sim.dt_phys if dt is None else dt
        n = self._substeps(dt)
        h = dt / n
        for _ in range(n):
            self._substep(h)

    def run(self, seconds: float) -> None:
        for _ in range(int(round(seconds / self.params.sim.dt_phys))):
            self.step()

    def _choose_target(self, f: Fish) -> BaitHook | None:
        mouth = self.mouth3(f)
        cands = [b for b in self.baits if b.state is BaitState.FREE and b.has_bait]
        if not cands:
            return None
        return min(cands, key=lambda b: _norm(b.pos - mouth))

    def _body_limit(self, body, pull: float) -> float:
        """質点（オモリ・エサ・ハリ）の加速度の上限 [m/s²]。

        つながった糸の切断荷重の和 pull と、いま受けている水の抗力で出せる加速度までは正当な動き（速い合わせで水から
        飛び出すバラケは 0.1 g しかなく、4 N の張力で 40000 m/s² になる）。ガードはそれを超えたときだけ働かせる。
        """
        drag = body.last_forces.get("drag")
        f_max = pull + (_norm(drag) if drag is not None else 0.0)
        return max(self.params.sim.max_acceleration, f_max / body.effective_mass())

    def _guard(self, v, limit):
        if isinstance(v, np.ndarray):
            out, tripped = _clamp(v, limit)
        else:
            out, tripped = _clamp_scalar(v, limit)
        if tripped:
            self.guard_trips += 1
        return out

    def _substep(self, h: float) -> None:
        p = self.params
        lim_a = p.sim.max_acceleration
        lim_al = p.sim.max_angular_acceleration
        self.t += h
        if abs(self.rod.hand_rate) + abs(self.rod.hand_yaw_rate) > 0.05 or float(np.abs(self.rod.pivot_vel).sum()) > 0.05:
            self._rod_moved_t = self.t

        # 1) 行動層 → 指令（行動層は物理状態を読むだけ）
        commands = {}
        for f in self.fish:
            target = self._choose_target(f)
            held_t = self.harisu[f.held.name].tension if f.held is not None else 0.0
            obs = FishObservation(
                t=self.t, pos=f.body.pos.copy(), vel=f.body.vel.copy(), psi=f.body.psi,
                mouth=f.body.mouth(), target=None if target is None else f.plane.unpoint(target.pos),
                scent=self.scent_at(self.mouth3(f)), holding=f.held is not None, held_tension=held_t,
                suction_busy=f.suction.busy, captured=f.held is not None, hooked=f.hooked, home=f.home,
                target_offset=0.0 if target is None else abs(f.plane.offset(target.pos)),
                target_speed=0.0 if target is None else _norm(target.vel),
                groundbait=self.groundbait is not None,
                nibble_particle=self.nibble_particle(f, target) if f.state_name == "品定め" else None,
            )
            cmd = f.brain.decide(obs, h)
            f.last_command = cmd
            commands[f.name] = cmd
            if cmd.strike and f.held is None and not f.hooked:
                gape_scale = 1.0 if cmd.strike_kind == "take" else None  # 本吸い込みは弱く吸うときも口は大きく開ける
                if f.suction.strike(cmd.strike_scale, gape_scale):
                    if cmd.strike_kind != "take":
                        self._emit(cmd.strike_kind, fish=f.name, scale=cmd.strike_scale)
                    elif cmd.strike_scale < 1.0:
                        self._emit("gentle_take", fish=f.name, scale=cmd.strike_scale)
            if cmd.swallow and f.held is not None and not f.hooked and f.mouth_state is not None:
                mc = f.mouth_state
                if mc.phase is HookPhase.EMBEDDED and not mc.swallowed:
                    # 飲み込み: エサとハリを口腔の奥へ運ぶ（文書 v0.2 §4.4）
                    # throat.transport_speed で奥へ運ぶ（throat 有効なら喉の狭まりの先まで、hooking の段階 5）
                    mc.transporting = True
                    mc.swallowed = True
                    self._emit("swallowed", fish=f.name, bait=f.held.name)
            if cmd.spit and f.held is not None and not f.hooked:
                if f.suction.expel():
                    self._emit("expel_start", fish=f.name, bait=f.held.name)
            if cmd.shake and f.held is not None and not f.hooked:
                # 首振り: 口の中のエサ（またはハリ）を口裂の外へ出す。エサは付いたまま
                b = f.held
                self._emit("expelled", fish=f.name, bait=b.name, phase=f.mouth_state.phase.value if f.mouth_state else None,
                           contact=None, gape=f.suction.gape(), peak_tension=f.mouth_state.peak_tension if f.mouth_state else 0.0,
                           reason="shake")
                m = f.body.mouth()
                # エサは口の中の今の位置から離す（口の前へ瞬間移動させるとハリスが一気に伸びてオモリを蹴り、
                # 吐いた後にウキが余分に沈んでいた）
                self._release(f, b.pos.copy(), f.plane.vec(f.body.point_velocity(m)), strip_bait=False)

        # 1b) 水平の向きの変化（plane.py）。狙うエサの方へ向く（寄り・品定め・吸い込み）、咥えている間は目標の向きへ回る
        for f in self.fish:
            if commands[f.name].track:
                target = self._choose_target(f)
                err = lead = 0.0
                if target is not None:
                    err = f.plane.heading_error(f.body.pos, target.pos)
                    if not f.suction.busy:
                        # エサと自分の動きを見越して向く（比例だけだと、流れるエサに 速さ/ゲイン だけ遅れ続ける）。
                        # 吸い込み中のエサの動きは自分の流れによるものなので、見越さない
                        ahead = f.plane.heading_error(f.body.pos + f.body.vel * h, target.pos + target.vel * h)
                        lead = math.remainder(ahead - err, 2.0 * math.pi) / h
                rate = min(max(p.fish.track_gain * err + lead, -p.fish.turn_rate), p.fish.turn_rate)
                f.plane.turn(f.plane.yaw + rate * h, float(f.body.pos[0]), rate)
                continue
            tgt = getattr(f, "yaw_target", None)
            if f.held is None or f.hooked or tgt is None:
                f.plane.yaw_rate = 0.0
                continue
            err = tgt - f.plane.yaw
            rate = min(max(err / h, -p.fish.turn_rate), p.fish.turn_rate) if abs(err) > 1e-9 else 0.0
            if rate != 0.0:
                f.plane.turn(f.plane.yaw + rate * h, float(f.body.pos[0]), rate)
            else:
                f.plane.yaw_rate = 0.0

        # 2) 口の運動
        for f in self.fish:
            f.suction.set_holding(f.held is not None)
            f.suction.step(h)
            f.body.protrusion = f.suction.protrusion()

        self.sinker.update_wet()
        for b in self.baits:
            b.update_wet()

        # 3) 流れ場（自由なエサ・オモリの位置と、糸の区間の標本点）。1 回の呼び出しにまとめる
        free = [b for b in self.baits if b.state is BaitState.FREE]
        seg_ends = {}
        if self.params.line.tether_water_flow and self.fish:
            seg_ends["_float_sinker"] = (self.float.bottom_point(), self.sinker.pos)
            for b in free:
                seg_ends[b.name] = (self.sinker.pos, b.pos)
        pts = [self.sinker.pos] + [b.pos for b in free]
        for pa, pb in seg_ends.values():
            pts.extend(pa + _SEG_COL * (pb - pa))
        n_near = len(pts)
        with_line = self.sinking_line and self.params.line.tether_water_flow and self.fish and not self.main_line.broken
        pa3 = np.array(pts)
        u_all = self.water_velocity_many(np.concatenate((pa3, self.main_line.x)) if with_line else pa3)
        u_line = u_all[n_near:] if with_line else None
        u_sinker = u_all[0]
        u_bait = {b.name: u_all[1 + i] for i, b in enumerate(free)}
        k = 1 + len(free)
        self._seg_flow = {}
        for key in seg_ends:
            self._seg_flow[key] = u_all[k:k + len(_SEG_SAMPLES)]
            k += len(_SEG_SAMPLES)

        # 4) 糸の張力
        rod_tip, rod_tip_v = self.rod.tip(), self.rod.tip_velocity()
        fl = self.float
        # 道糸の竿側は上側のウキゴム（足）に掛かる
        top_p, top_v = fl.point(self.main_attach_s), fl.point_velocity(self.main_attach_s)
        bot_p, bot_v = fl.bottom_point(), fl.point_velocity(0.0)
        f_main, f_rod = self.main_line.prepare(top_p, top_v, rod_tip, rod_tip_v, h)
        fish_ext: dict[str, list] = {f.name: [] for f in self.fish}
        if len(self.fish) > 1:
            self._fish_contact(fish_ext)
        self._contact_used: set[str] = set()
        f_lower, f_lower_b = self._tether_force(self.lower_line, "_float_sinker", bot_p, bot_v, self.sinker.pos,
                                                self.sinker.vel, fish_ext)
        drag_fl, drag_sk = self._morison(self.lower_line, bot_v, self.sinker.vel, bot_p, self.sinker.pos, "_float_sinker")
        f_float_bottom = f_lower + drag_fl
        f_sinker = f_lower_b + drag_sk
        f_bait: dict[str, np.ndarray] = {}
        mouth_results = {}
        for b in self.baits:
            tether = self.harisu[b.name]
            if b.state is BaitState.DETACHED or tether.broken:
                f_bait[b.name] = np.zeros(3)
                continue
            if b.state is BaitState.IN_MOUTH:
                f = b.holder
                res = self._mouths[f.name].step(f, f.mouth_state, tether, self.sinker.pos, self.sinker.vel, h)
                mouth_results[b.name] = res
                f_sinker = f_sinker + res.sinker_force
                fish_ext[f.name].extend(res.fish_forces)
                f_bait[b.name] = np.zeros(3)
                b.pos, b.vel = res.eye_world3.copy(), res.eye_velocity3.copy()
                continue
            if b.state in (BaitState.HOOKED, BaitState.FOUL):
                # 掛かった魚: オモリ〜ハリ（魚の面, plane.py）のハリスを 3D で張る
                ep, _ = self._attached_point(b)
                pl = b.holder.plane
                ep3, ev3 = self._attached_point3(b)
                fs3 = tether.force_on_a3(self.sinker.pos, self.sinker.vel, ep3, ev3)
                dm_s, _ = self._morison(tether, self.sinker.vel, ev3, self.sinker.pos, ep3)
                f_sinker = f_sinker + fs3 + dm_s
                f_bait[b.name] = np.zeros(3)
                fish_ext[b.holder.name].append((ep, pl.to_plane(-fs3)))
                continue
            ep, ev = b.pos, b.vel
            fs, fs_b = self._tether_force(tether, b.name, self.sinker.pos, self.sinker.vel, ep, ev, fish_ext)
            dm_s, dm_b = self._morison(tether, self.sinker.vel, ev, self.sinker.pos, ep, b.name)
            f_sinker = f_sinker + fs + dm_s
            f_bait[b.name] = fs_b + dm_b

        # 接触を解いていない糸（エサが口に入った・切れた等）の接触記録を閉じる
        for k in [k for k in self._touching if k[0] not in self._contact_used]:
            t0, lam_max = self._touching.pop(k)
            self._emit("line_release", line=k[0], fish=k[1], duration=self.t - t0, max_push=lam_max)

        # 5) 口内の結果（フッキング判定）
        for name, res in mouth_results.items():
            b = next(x for x in self.baits if x.name == name)
            f = b.holder
            mc = f.mouth_state
            if res.outcome is MouthOutcome.HOOKED:
                b.state = BaitState.HOOKED
                f.hooked = True
                f.held = None
                self._attach_to_fish(b, f, res.eye_world)
                self.result = self.result or "hooked"
                self._emit("hooked", fish=f.name, bait=b.name, contact=mc.contact_kind,
                           site=contact_site(mc, f.suction.gape(), f.suction.mouth_width()), yaw=f.plane.yaw,
                           rupture_speed=mc.rupture_speed, peak_tension=mc.peak_tension, swallowed=mc.swallowed)
            elif res.outcome is MouthOutcome.EXPELLED:
                # 吐出相なら通常の吐き出し、そうでなければ張力でエサごと引き抜かれた（すっぽ抜け）
                kind = "expelled" if f.suction.flow_speed() < 0.0 else "slipped"
                self._emit(kind, fish=f.name, bait=b.name, phase="embedded", contact=None,
                           gape=f.suction.gape(), peak_tension=mc.peak_tension,
                           reason="pulled_out" if kind == "slipped" else None)
                if kind == "slipped":
                    self._alarm(f, "pulled_out")
                # 口裂面を出た今の位置のまま離す（口の前へ 5 mm 瞬間移動させるとハリスが一気に伸び、
                # 約 25 mN の張力でオモリを蹴って、吐いた後にウキが約 1 目盛り余分に沈んでいた）
                self._release(f, res.eye_world3.copy(), res.eye_velocity3.copy(), strip_bait=False)
            elif res.outcome in (MouthOutcome.SLIPPED, MouthOutcome.SHALLOW):
                kind = "slipped" if res.outcome is MouthOutcome.SLIPPED else "shallow"
                # ハリはエサから抜けて口外へ。エサは魚の口に残る
                self._emit(kind, fish=f.name, bait=b.name, phase=mc.phase.value, contact=mc.contact_kind,
                           gape=f.suction.gape(), peak_tension=mc.peak_tension, reason=mc.slip_reason)
                strip = mc.phase is not HookPhase.EMBEDDED
                self._release(f, res.eye_world3.copy(), res.eye_velocity3.copy(), strip_bait=strip)
                self._alarm(f, kind)

        # 6) 積分
        alpha_rod = self.rod.angular_acceleration(f_rod)
        self.main_line.integrate(h, (lambda _x: u_line) if u_line is not None else None)
        self.rod.integrate(self._guard(np.array(alpha_rod), lim_al), h)

        acc_f, alpha_f = fl.compute([(self.main_attach_s, f_main), (0.0, f_float_bottom)], h)
        # ウキは軽い（軸方向の有効質量 約 0.5 g）ので、普通のアワセの道糸の張力（約 2 N）でも 5000 m/s² 近くになる。
        # 糸の切断荷重で決まる上限までは発散ではないので、ガードはそれを超えたときだけ働かせる（ハリと同じ）
        f_max = self.main_line.breaking_load + self.lower_line.breaking_load
        lim_fa = max(lim_a, f_max / fl.axial_mass)
        lim_fal = max(lim_al, f_max * fl.total_length / fl._i_eff)
        fl.integrate(self._guard(acc_f, lim_fa), self._guard(alpha_f, lim_fal), h)

        acc_s = self.sinker.acceleration(f_sinker, u_sinker, h)
        pull_s = self.lower_line.breaking_load + sum(t.breaking_load for t in self.harisu.values() if not t.broken)
        self.sinker.integrate(self._guard(acc_s, self._body_limit(self.sinker, pull_s)), h)

        for b in self.baits:
            if b.state in (BaitState.FREE, BaitState.DETACHED):
                u = u_bait.get(b.name)
                if u is None:
                    u = self.water_velocity(b.pos)
                # 吸い込み流の中では物質微分の対流項が大きいので勾配を評価する
                grad = self.velocity_gradient(b.pos) if any(f.suction.flow_speed() != 0.0 for f in self.fish) else None
                tether = self.harisu[b.name]
                damp = self._line_damp.get(b.name) if not tether.broken and b.state is BaitState.FREE else None
                k_line = tether.stiffness if damp is not None and not b.has_bait and tether.tension > 0.0 else 0.0
                acc_b = b.acceleration(f_bait[b.name], u, h, grad, damp, k_line)
                b.integrate(self._guard(acc_b, self._body_limit(b, 0.0 if tether.broken else tether.breaking_load)), h)

        for f in self.fish:
            cmd = commands[f.name]
            acc, alpha = f.body.compute(cmd.v_des, cmd.psi_des, fish_ext[f.name])
            f.body.integrate(self._guard(acc, lim_a), self._guard(alpha, lim_al), h)
            self.wake.accumulate(f, f.body.last_thrust, h)
        self.wake.step(h)

        for b in self.baits:
            if b.state in (BaitState.HOOKED, BaitState.FOUL):
                b.pos, b.vel = self._attached_point3(b)

        # 7) 口裂の通過（取り込み判定、文書 §3.5）
        for f in self.fish:
            if f.held is not None or f.hooked:
                continue
            sucking = f.suction.flow_speed() > 0.0  # 取り込みは吸い込み流があるときだけ
            g, w = f.suction.gape(), f.suction.mouth_width()
            for b in self.baits:
                if b.state is not BaitState.FREE:
                    continue
                s1, s2 = f.body.to_mouth_frame(f.plane.unpoint(b.pos))
                s3 = f.plane.offset(b.pos) * mouth_facing(f)  # 口の幅方向のずれ（口座標の e3）
                key = (f.name, b.name)
                s1_prev = self._s1_prev.get(key, s1)
                self._s1_prev[key] = s1
                if not (s1_prev > 0.0 >= s1) or not sucking:
                    continue
                d = b.size
                a_eff, b_eff = 0.5 * (g - d), 0.5 * (w - d)
                # エサが口裂の楕円（高さ G・幅 W_m）をエサの半径だけ縮めた内側を通れば取り込む
                if a_eff > 0.0 and b_eff > 0.0 and (s2 / a_eff) ** 2 + (s3 / b_eff) ** 2 < 1.0:
                    b.state = BaitState.IN_MOUTH
                    b.holder = f
                    f.held = b
                    # 口座標の背側は左向きの魚では 2D 法線の逆（hooking.mouth_frame）
                    # 咥えた後に向きを変える量（魚体の中心まわり）。オモリの真下から離れていれば糸が口の横から来る
                    ts = p.fish.turn_spread
                    f.yaw_target = f.plane.yaw + (float(self._yaw_rng.uniform(-ts, ts)) if ts > 0.0 else 0.0)
                    f.mouth_state = self._mouths[f.name].capture(b, s2 * mouth_facing(f), f.rng if hasattr(f, "rng") else self.rng)
                    f.mouth_state.side = s3
                    # 糸の経路長が取り込みの瞬間に跳ばないよう、エサ中心は実際の位置（口裂面のすぐ内側）から始める
                    f.mouth_state.depth = max(-s1, 1e-4)
                    rel = b.vel - f.plane.vec(f.body.point_velocity(f.body.mouth()))
                    f.mouth_state.depth_rate = max(0.0, -float(rel @ f.plane.vec(f.body.axis())))
                    self._emit("capture", fish=f.name, bait=b.name, gape=g)
                    break
                if (s2 / (0.5 * (g + d))) ** 2 + (s3 / (0.5 * (w + d))) ** 2 < 1.0:
                    # 口唇に当たって入れない（吸い込み損ね）: 口裂面の外へ押し戻す
                    e1 = f.plane.vec(f.body.axis())
                    b.pos = b.pos + (1e-5 - s1) * e1
                    vm = f.plane.vec(f.body.point_velocity(f.body.mouth()))
                    vn = float((b.vel - vm) @ e1)
                    if vn < 0.0:
                        b.vel = b.vel - vn * e1
                    self._s1_prev[key] = 1e-5
                    self._emit("lip_block", fish=f.name, bait=b.name, gape=g)

        # 7b) 目の前でエサが跳ねた（空振りのアワセなど）: 驚いて離れる（ウワズリ）
        bp = p.behavior
        any_sucking = any(x.suction.busy for x in self.fish)  # 吸い込み流でエサが動くのは驚く理由にならない
        for f in self.fish:
            if any_sucking or f.hooked or f.held is not None:
                continue
            m = self.mouth3(f)
            for b in self.baits:
                if b.state is not BaitState.FREE:
                    continue
                if _norm(b.vel) > bp.spook_speed and _norm(b.pos - m) < bp.spook_radius:
                    self._alarm(f, "spooked")
                    break

        # 8) エサの溶解・バラケの粒子
        for b in self.baits:
            if b.state is BaitState.FREE and b.dissolve(h):
                self._emit("bait_dropped", bait=b.name)
            if self.groundbait is not None and b.particle_fraction > 0.0 and b.state is BaitState.FREE:
                self.groundbait.release(b.dissolve_rate * b.particle_fraction * h, b.pos[:2], b.bait_radius)
        if self.groundbait is not None:
            self.groundbait.step(h, self.fish, self.water_velocity_many)  # 粒子は x–y 面（2D の点で呼ぶ）

        # 9) 糸切れ
        for tether in (self.main_line, self.lower_line):
            if tether.check_break():
                self.result = self.result or "line_break"
                self._emit("line_break", line=tether.name)
        for b in self.baits:
            if self.harisu[b.name].check_break():
                self._emit("tippet_break", bait=b.name, state=b.state.value)
                if b.state in (BaitState.HOOKED, BaitState.FOUL, BaitState.IN_MOUTH):
                    self.result = "tippet_break" if b.state is not BaitState.IN_MOUTH else (self.result or "tippet_break")
                if b.holder is not None:
                    b.holder.held = None
                    b.holder.mouth_state = None
                b.state = BaitState.DETACHED

        # 10) スレ掛かり（簡略）: 口外のハリが張力で魚体を通過し、張力が破断力を超えた
        for b in self.baits:
            if b.state is not BaitState.FREE:
                continue
            t_h = self.harisu[b.name].tension
            if t_h < p.tissue.f_rupture_inf:
                continue
            for f in self.fish:
                bp2 = f.plane.unpoint(b.pos)
                off = float(np.linalg.norm(b.pos - f.plane.point(bp2)))  # 魚の面からの距離
                if f.hooked or off > 0.5 * f.params.fish.body_width or not f.body.contains(bp2):
                    continue
                if np.linalg.norm(b.pos - self.mouth3(f)) < f.params.suction.gape_max:
                    continue
                v_rel = float(np.linalg.norm(b.vel - f.plane.vec(f.body.point_velocity(bp2))))
                if t_h >= rupture_force(v_rel, p.tissue.f_rupture_0, p.tissue.f_rupture_inf, p.tissue.v_sat):
                    b.state = BaitState.FOUL
                    b.holder = f
                    f.hooked = True
                    self._attach_to_fish(b, f, bp2)
                    self.result = self.result or "foul"
                    self._emit("foul", fish=f.name, bait=b.name)
                    break

        # 11) 発散検出
        if not (np.all(np.isfinite(fl.pos)) and np.all(np.isfinite(self.sinker.pos))):
            raise FloatingPointError("物理状態が発散しました（ウキまたはオモリ）")

    # ------------------------------------------------------------------
    def snapshot(self) -> Snapshot:
        fl = self.float
        baits = []
        for b in self.baits:
            mc = b.holder.mouth_state if (b.state is BaitState.IN_MOUTH and b.holder) else None
            baits.append(BaitSnapshot(
                b.name, tuple(b.pos[:2]), b.state.value, b.bait_diameter if b.has_bait else 0.0,
                self.harisu[b.name].tension,
                mc.phase.value if mc else None, mc.depth if mc else None,
                mc.contact_kind if mc else None, (mc.z if mc and mc.phase is HookPhase.CUTTING else (mc.delta if mc else None)),
                b.holder.name if b.holder is not None else None, tuple(b.pos),
            ))
        fish = [
            FishSnapshot(f.name, tuple(f.body.pos), f.body.psi, tuple(f.body.mouth()), f.state_name,
                         f.suction.gape(), f.suction.flow_speed(), f.suction.phase.value,
                         f.held.name if f.held else None, f.plane.yaw, f.plane.pivot_x,
                         tuple(f.plane.point(f.body.pos)), tuple(self.mouth3(f)))
            for f in self.fish
        ]
        tip, hinge, piv = self.rod.tip(), self.rod.hinge(), self.rod.pivot
        ftop, fbot, fln = fl.top_point(), fl.bottom_point(), fl.point(self.main_attach_s)
        mlp = self.main_line.points(fln, tip)
        return Snapshot(
            t=self.t, rod_tip=tuple(tip[:2]), rod_hinge=tuple(hinge[:2]),
            rod_pivot=tuple(piv[:2]), rod_bend=self.rod.bend,
            float_top=tuple(ftop[:2]), float_bottom=tuple(fbot[:2]), float_angle=fl.phi, float_line_point=tuple(fln[:2]),
            float_exposure_marks=fl.exposure_marks(), sinker=tuple(self.sinker.pos[:2]),
            main_line_tension=self.main_line.tension, lower_line_tension=self.lower_line.tension,
            baits=baits, fish=fish, result=self.result,
            main_line_points=tuple(tuple(q[:2]) for q in mlp),
            rod_tip3=tuple(tip), rod_hinge3=tuple(hinge), rod_pivot3=tuple(piv), rod_yaw=self.rod.hand_yaw,
            float_top3=tuple(ftop), float_bottom3=tuple(fbot), float_line_point3=tuple(fln),
            sinker3=tuple(self.sinker.pos), main_line_points3=tuple(map(tuple, mlp)),
            particles=() if self.groundbait is None else tuple(map(tuple, self.groundbait.positions())),
            particle_soluble=() if self.groundbait is None else tuple(self.groundbait.soluble[self.groundbait.alive]),
        )
