"""口内のエサ・ハリとフッキング判定（文書 §3.5, §5, §7）。

判定は物理量だけで行い、魚の内部タイマーは参照しない。4 段階:

  1. 口の中にあるか（§3.5）: 口裂面の通過で口内へ。口腔は長さ L_c・半径 R_c の円管とし、
     エサ＋ハリは管内一様流 u_in = Q/(πR_c²) と張力で深さ s 方向に動く。
     エサ径 d_b が口の開き G より大きいと口唇に当たって出られない（張力は魚体へ伝わる）。
  2. 口の開きとハリ姿勢の幾何（§5）: 張力がエサ保持力を超えるとハリがエサから抜け、
     軸がハリスの口内方向 t_in にそろう（準静的整列、ロール角は保存）。ハリ先の軌道が
     口腔壁（半径 R_c）か口裂の楕円（G/2, W_m/2）の外側に当たれば接触、内側ならすり抜け。
     接触点でハリ先の向きと組織法線のなす角 β が tanβ > μ_p なら滑る。
  3. 力の伝達（§6）: ハリの目はハリスの片側ばね端の質量 m_h として dt_strike の
     サブステップで積分する。張力は竿→道糸→ウキ→オモリ→ハリスの連成から決まる。
  4. 穿刺（§7, Mahvash & Dupont 2010 の形を借用）:
        変形相  f_t = a1 δ + a2 δ² + f_v,  ḟ_v = k_d δ̇ − f_v/τ_s
        破断    f_t ≥ f_r(δ̇) = f_r∞ + (f_r0 − f_r∞) e^{−δ̇/v_s}
        切断相  f_t = f_c + c_f z
     z ≥ δ_req で口掛かり。破断後も z < δ_req のまま T < f_c が τ_out 続けば浅掛かり（外れ）。
     破断前に口が開いて（吐出）ハリ先が口裂の内側に入れば、すっぽ抜け。
  5. 喉（飲み込まれたとき, params.throat）: エサは口腔の奥（深さ L_c）の狭まりを越えた所にあり、
     閉口保持中は狭まりより前へ戻れない（口唇でエサが止まるのと同じ扱い）。張力でハリが抜けると、
     ハリ先は狭まりの面を後ろから前へ横切る。狭まりの楕円（slit_height, slit_width）の外側なら縁の
     組織に当たり（接触の種類 "throat"）、以後は 3・4 と同じ穿刺の式で喉掛かりになるかを決める。
     内側を通れば口腔をそのまま進み、口唇の判定へ続く。

差し替え: `MouthModel` プロトコルを満たすクラスを World の hooking_factory で渡す。
"""

from __future__ import annotations

import enum
import math
from dataclasses import dataclass, field
from typing import Protocol

import numpy as np

from theawase.core import fluid
from theawase.core.line import Tether
from theawase.core.params import CoreParams
from theawase.core.plane import FishPlane, rod3
from theawase.core.tackle import BaitHook


class HookPhase(enum.Enum):
    EMBEDDED = "embedded"  # ハリはエサの中（エサごと口腔内）
    SLIDING = "sliding"  # ハリがエサから抜け、口内を t_in 方向へ移動中
    DEFORM = "deform"  # ハリ先が組織に接触（破断前）
    CUTTING = "cutting"  # 破断後、刺入中
    SEATED = "seated"  # 口掛かり成立


class MouthOutcome(enum.Enum):
    NONE = "none"
    HOOKED = "hooked"  # 口掛かり
    SLIPPED = "slipped"  # すっぽ抜け（すり抜け・滑り・吐出で外れ）
    SHALLOW = "shallow"  # 浅掛かり（破断後に抜けた）
    EXPELLED = "expelled"  # エサごと口外へ（通常の吐き出し）


@dataclass
class MouthContents:
    """口内のエサとハリの状態（口座標系: e1 前方, e2 背側, e3 左側）。"""

    bait: BaitHook
    depth: float  # エサ中心の深さ s = −s1 [m]
    lateral: float  # 口裂通過時の s2 [m]
    roll: float  # ハリのロール角 φ [rad]
    side: float = 0.0  # 口裂通過時の s3（口の幅方向のずれ）[m]
    depth_rate: float = 0.0
    phase: HookPhase = HookPhase.EMBEDDED
    eye: np.ndarray = field(default_factory=lambda: np.zeros(3))  # ハリの目（口座標）
    t_in: np.ndarray = field(default_factory=lambda: np.array([1.0, 0.0, 0.0]))
    lam_rate: float = 0.0  # ハリの t_in 方向速度（魚体に対する相対）
    contact_kind: str | None = None  # "wall" / "lip"
    contact_point: np.ndarray | None = None
    n_t: np.ndarray | None = None
    c_p: float = 1.0  # t_in・d_p（駆動の射影）
    delta: float = 0.0
    delta_rate: float = 0.0
    f_v: float = 0.0
    f_t: float = 0.0
    z: float = 0.0
    rupture_speed: float | None = None
    low_tension_time: float = 0.0
    wall_slipped: bool = False
    u_in_prev: float | None = None
    clamped_front: bool = False
    peak_tension: float = 0.0
    slip_reason: str | None = None  # through / lip_slide / opened / pulled_out
    swallowed: bool = False  # 飲み込まれて口腔の奥へ運ばれた（掛かれば「飲まれ」）
    in_throat: bool = False  # エサが喉の狭まりより奥にある（params.throat）
    transporting: bool = False  # 飲み込みでエサを奥へ運んでいる途中


@dataclass
class MouthStepResult:
    outcome: MouthOutcome
    sinker_force: np.ndarray  # オモリに働くハリス張力（時間平均, 3D）
    fish_forces: list  # [(作用点, 力)]（時間平均, 魚の面の 2D）
    eye_world: np.ndarray  # ハリの目（魚の面の 2D 座標）
    eye_velocity: np.ndarray
    tension: float
    eye_world3: np.ndarray | None = None  # ハリの目の 3D 位置（plane.py の座標）
    eye_velocity3: np.ndarray | None = None


@dataclass
class MouthFrame:
    """口座標系の 3D 表現（plane.py）。e2 は常に背側（上向き成分が正）。"""

    plane: FishPlane
    e1: np.ndarray
    e2: np.ndarray
    e3: np.ndarray
    mouth: np.ndarray  # 3D
    v_mouth: np.ndarray  # 3D
    mouth2: np.ndarray  # 魚の面の 2D
    e1_2: np.ndarray
    e2_2: np.ndarray

    def unpoint(self, p3: np.ndarray) -> np.ndarray:
        return self.plane.unpoint(p3)


def mouth_frame(fish) -> MouthFrame:
    """魚の口座標系を 3D で作る。

    2D の魚体は左を向くと法線 n = (−sin ψ, cos ψ) が下を向き、腹を上にした姿になる。3D では
    左向きは鉛直軸まわりに 180° 回った姿なので、背側 e2 = facing · n（facing = sign(cos ψ)）とする。
    """
    body = fish.body
    plane = getattr(fish, "plane", None) or FishPlane()
    a2 = body.axis()
    facing = 1.0 if a2[0] >= 0.0 else -1.0
    n2 = facing * body.normal()
    m2 = body.mouth()
    e1, e2 = plane.vec(a2), plane.vec(n2)
    e3 = np.cross(e1, e2)
    m3 = plane.point(m2)
    v3 = plane.vec(body.point_velocity(m2))
    if plane.yaw_rate != 0.0:
        v3 = v3 + plane.turn_velocity(m3, plane.point(body.pos))
    return MouthFrame(plane, e1, e2, e3, m3, v3, m2, a2, n2)


def mouth_facing(fish) -> float:
    """口座標の背側 e2 と 2D 法線の符号の関係（右向き +1, 左向き −1）。"""
    return 1.0 if fish.body.axis()[0] >= 0.0 else -1.0


def contact_site(mc: "MouthContents", gape: float, width: float) -> str | None:
    """接触部位: upper（上唇）/ lower（下唇）/ corner（口角）/ wall（口腔壁）。"""
    if mc.contact_point is None:
        return None
    if mc.contact_kind == "wall":
        return "wall"
    if mc.contact_kind == "throat":
        return "throat"
    c = mc.contact_point
    u = c[1] / max(0.5 * gape, 1e-9)
    v = c[2] / max(0.5 * width, 1e-9)
    if abs(v) > abs(u):
        return "corner"
    return "upper" if u > 0.0 else "lower"


class MouthModel(Protocol):
    def capture(self, bait: BaitHook, s2: float, rng: np.random.Generator) -> MouthContents: ...

    def step(self, fish, mc: MouthContents, tether: Tether, sinker_pos: np.ndarray,
             sinker_vel: np.ndarray, dt: float) -> MouthStepResult: ...


def rupture_force(v: float, f0: float, finf: float, vs: float) -> float:
    """破断力 f_r(v)。刺入速度に対して単調非増加で、v ≫ v_s で f_r∞ に飽和。"""
    return finf + (f0 - finf) * math.exp(-max(v, 0.0) / vs)


def _unit(v: np.ndarray) -> np.ndarray:
    n = float(np.linalg.norm(v))
    return v / n if n > 1e-15 else v


class GeometricPunctureMouth:
    """文書 v0.1 の 4 段階モデル。"""

    def __init__(self, params: CoreParams):
        self.p = params

    # ------------------------------------------------------------------
    def capture(self, bait: BaitHook, s2: float, rng: np.random.Generator) -> MouthContents:
        roll = float(rng.uniform(0.0, 2.0 * math.pi))  # 文書 §5.1: φ ~ U[0, 2π)
        return MouthContents(bait=bait, depth=max(0.5 * bait.size, 1e-4), lateral=s2, roll=roll)

    # -- ハリの幾何 ---------------------------------------------------------
    def hook_frame(self, t_in: np.ndarray, roll: float) -> tuple[np.ndarray, np.ndarray]:
        """整列後のハリ軸 e_s = −t_in とふところ方向 e_n（ロール角 φ は背側 e2 から測る）。"""
        e_s = -t_in
        e2 = np.array([0.0, 1.0, 0.0])
        u = e2 - (e2 @ e_s) * e_s
        if np.linalg.norm(u) < 1e-6:
            e3 = np.array([0.0, 0.0, 1.0])
            u = e3 - (e3 @ e_s) * e_s
        u = _unit(u)
        v = np.cross(e_s, u)
        e_n = math.cos(roll) * u + math.sin(roll) * v
        return e_s, e_n

    def point_offset(self, t_in: np.ndarray, roll: float) -> tuple[np.ndarray, np.ndarray]:
        """目からハリ先への相対位置 Δ と、ハリ先の向き d_p。"""
        hp = self.p.hook
        e_s, e_n = self.hook_frame(t_in, roll)
        delta = (hp.shank_length - hp.point_length) * e_s + hp.gap * e_n
        d_p = -math.cos(hp.point_angle) * e_s - math.sin(hp.point_angle) * e_n
        return delta, d_p

    def wrap_point(self, eye: np.ndarray, t_hat_m: np.ndarray, gape: float, width: float) -> np.ndarray | None:
        """ハリスが口裂の縁に巻きかかる点 q（文書 §5.2）。口裂の内側をまっすぐ通れるなら None。"""
        a, b = 0.5 * gape, 0.5 * width
        if t_hat_m[0] > 1e-9:
            mu = -eye[0] / t_hat_m[0]
            c = eye + mu * t_hat_m
            if (c[1] / a) ** 2 + (c[2] / b) ** 2 < 1.0:
                return None
        d2, d3 = t_hat_m[1], t_hat_m[2]
        if math.hypot(d2, d3) < 1e-9:
            d2, d3 = 1.0, 0.0
        s = 1.0 / math.sqrt((d2 / a) ** 2 + (d3 / b) ** 2)
        return np.array([0.0, s * d2, s * d3])

    def inside_direction(self, eye: np.ndarray, t_hat_m: np.ndarray, gape: float, width: float) -> np.ndarray:
        """口内でのハリスの向き t_in（文書 §5.2）。口裂の内側を通れなければ縁 q へ向かう。"""
        q = self.wrap_point(eye, t_hat_m, gape, width)
        return _unit(t_hat_m) if q is None else _unit(q - eye)

    def lip_threshold(self, gape: float, width: float) -> float:
        r_tip = 0.5 * self.p.hook.wire_diameter
        return (1.0 - r_tip / min(gape, width)) ** -2

    def throat_depth(self) -> float:
        """喉の狭まりの深さ（口裂から測る）。"""
        return self.p.suction.cavity_length

    def swallow_target(self, bait: BaitHook) -> float:
        """飲み込んだエサの中心の深さ。喉の狭まりを越えた所（throat 無効なら口腔の奥）。"""
        if self.p.throat.enabled:
            return self.throat_depth() + max(self.p.throat.swallow_depth, 0.5 * bait.size)
        return self.p.suction.cavity_length - 0.5 * bait.size

    def lip_normal(self, c: np.ndarray, gape: float, width: float, r_lip: float | None = None) -> np.ndarray:
        """口唇の縁（半径 r_lip の丸い縁）に当たった点での、組織へ向かう法線。

        縁のすぐ外側に当たると法線は半径方向（外向き）へ傾き、縁から r_lip 以上離れた
        口唇の内側面に当たると口の前方 e1 を向く。
        """
        a, b = 0.5 * gape, 0.5 * width
        r = math.hypot(c[1], c[2])
        if r < 1e-12:
            return np.array([1.0, 0.0, 0.0])
        n_ell = np.array([0.0, c[1] / a**2, c[2] / b**2])
        n_ell = _unit(n_ell)
        e_idx = math.sqrt(self.ellipse_index(c, gape, width))
        edge_r = r / max(e_idx, 1e-9)  # 同じ方向の楕円上の点までの距離
        eps = r - edge_r  # 縁からの外側への距離
        if r_lip is None:
            r_lip = self.p.tissue.lip_radius
        sin_a = min(max((r_lip - eps) / r_lip, 0.0), 1.0)
        cos_a = math.sqrt(1.0 - sin_a * sin_a)
        return _unit(cos_a * np.array([1.0, 0.0, 0.0]) + sin_a * n_ell)

    @staticmethod
    def line_end(mouth: np.ndarray, v_mouth: np.ndarray, e1: np.ndarray, e2: np.ndarray, mc: "MouthContents",
                 gape: float, sinker_pos: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """口内のエサから出るハリスの、張力計算用の仮想端点（位置・速度）を返す。

        糸は口裂（中心 mouth、口軸 e1 に垂直な幅 G の開口）を通る最短経路
            L = |a − eye| + |sinker − a|,   a = mouth + η e2,  |η| ≤ G/2
        をとる。η は、オモリを口裂面で折り返した点と目を結ぶ直線が口裂面と交わる位置
        （鏡像法）を開口幅で切ったもので、オモリが口の前でも後ろでも連続に変わる。
        エサが口の幅方向に mc.side ずれて入ったときは、a も同じだけずらす（取り込みの瞬間に経路の長さが跳ばない）。
        目→オモリの直線距離を使うと、オモリが口の後ろ側にあるとき（魚が頭を下げて潜る・離れる）
        エサが口裂へ向かうほど糸が伸びることになり、張力が暴走する。
        仮想端点は a からオモリと反対向きに |a − eye| 離れた点（糸の全長が L になる）。
        速度は a を口と一緒に動く点として求める（L は η について最小なので一次の誤差がない）。
        """
        mouth = mouth + mc.side * np.cross(e1, e2)
        eye = mouth - mc.depth * e1 + mc.lateral * e2
        rel = sinker_pos - mouth
        s1, s2 = float(rel @ e1), float(rel @ e2)
        d = max(mc.depth, 1e-6)
        eta = mc.lateral + (s2 - mc.lateral) * d / (d + abs(s1))
        eta = min(max(eta, -0.5 * gape), 0.5 * gape)
        a = mouth + eta * e2
        r1 = a - eye
        l1 = math.sqrt(float(r1 @ r1))
        l1_dot = mc.depth_rate * float(e1 @ r1) / l1 if l1 > 1e-12 else mc.depth_rate
        u = _unit(sinker_pos - a)
        return a - u * l1, v_mouth - u * l1_dot

    @staticmethod
    def ellipse_index(c: np.ndarray, gape: float, width: float) -> float:
        return (c[1] / (0.5 * gape)) ** 2 + (c[2] / (0.5 * width)) ** 2

    def cavity_blocks(self, mc: "MouthContents", eye: np.ndarray, delta: np.ndarray) -> bool:
        """奥へ戻るハリが目を eye へ動かすと、口腔の壁にさらに食い込むか。

        口腔は半径 R_c・深さ L_c の筒（飲み込まれたハリは喉の先の swallow_target まで）。目とハリ先のうち深い方が
        奥に、または目が側壁に突き当たる。もともと外側にある分（喉の奥でハリ先が後ろに出ているなど）は、深くなる動きだけを止める。
        """
        back = self.throat_depth()
        if mc.in_throat:
            back = max(back, self.swallow_target(mc.bait))
        deep, deep_old = min(eye[0], eye[0] + delta[0]), min(mc.eye[0], mc.eye[0] + delta[0])
        if deep < -back and deep < deep_old:
            return True
        if eye[0] >= 0.0:
            return False
        r, r_old = math.hypot(eye[1], eye[2]), math.hypot(mc.eye[1], mc.eye[2])
        return r > self.p.suction.cavity_radius and r > r_old

    # ------------------------------------------------------------------
    def step(self, fish, mc: MouthContents, tether: Tether, sinker_pos: np.ndarray,
             sinker_vel: np.ndarray, dt: float) -> MouthStepResult:
        if mc.phase is HookPhase.EMBEDDED:
            return self._step_embedded(fish, mc, tether, sinker_pos, sinker_vel, dt)
        return self._step_hook(fish, mc, tether, sinker_pos, sinker_vel, dt)

    # -- 段階 1: エサごと口腔内 -------------------------------------------------
    def _step_embedded(self, fish, mc, tether, sinker_pos, sinker_vel, dt) -> MouthStepResult:
        p = self.p
        suction = fish.suction
        fr = mouth_frame(fish)
        e1, e2, mouth, v_mouth = fr.e1, fr.e2, fr.mouth, fr.v_mouth
        sp3, sv3 = rod3(sinker_pos), rod3(sinker_vel)
        b = mc.bait
        # ハリスは口裂を通って口の外へ出る（経路の扱いは line_end）。オモリ〜口は 3D で張る
        vend, vend_v = self.line_end(mouth, v_mouth, e1, e2, mc, suction.gape(), sp3)
        f_sinker3 = tether.force_on_a3(sp3, sv3, vend, vend_v)
        t_mag = tether.tension
        mc.peak_tension = max(mc.peak_tension, t_mag)

        # 管内一様流による深さ方向の運動（奥向き正）
        rho = p.env.rho_w
        u_in = suction.cavity_flow()
        du = 0.0 if mc.u_in_prev is None else (u_in - mc.u_in_prev) / dt
        mc.u_in_prev = u_in
        m_eff = b.mass + b.added_mass_coeff * rho * b.volume
        f = (1.0 + b.added_mass_coeff) * rho * b.volume * du
        v_rel = mc.depth_rate - u_in
        f += float(fluid.sphere_drag(np.array([v_rel, 0.0]), b.drag_radius, rho, p.env.nu_w)[0])
        if suction.phase.value == "hold":  # 閉口保持中は口腔壁・咽頭でエサを保持（暫定）
            f -= p.suction.cavity_wall_damping * mc.depth_rate
        f -= t_mag  # 糸は口裂を通るので張力は常に開口部向き
        f += (b.mass - rho * b.volume) * p.env.g * float(e1[1])  # 見かけ重量の口腔軸成分（奥向き=−e1）
        mc.depth_rate += f / m_eff * dt
        swallow_to = self.swallow_target(b)
        if mc.transporting and suction.phase.value == "hold":
            # 飲み込み: 咽頭がエサを一定の速さで奥へ運ぶ（張力より強く保持する前提の運動学的な扱い）
            mc.depth_rate = p.throat.transport_speed
            if mc.depth + mc.depth_rate * dt >= swallow_to:
                mc.depth_rate = (swallow_to - mc.depth) / dt
                mc.transporting = False
                mc.in_throat = p.throat.enabled
        else:
            mc.transporting = False
        mc.depth += mc.depth_rate * dt

        back = p.suction.cavity_length - 0.5 * b.size
        if mc.in_throat or mc.transporting:
            back = swallow_to
        if mc.depth > back:
            mc.depth, mc.depth_rate = back, min(mc.depth_rate, 0.0)
        g = suction.gape()
        mc.clamped_front = False
        outcome = MouthOutcome.NONE
        if mc.in_throat:
            # 喉の狭まり: 閉口保持中はエサが狭まりより前へ戻れない。吐出などで開いていれば通り、口腔へ戻る
            front = self.throat_depth() + 0.5 * b.size
            if suction.phase.value == "hold" and b.size > p.throat.slit_height:
                if mc.depth < front:
                    mc.depth, mc.depth_rate = front, max(mc.depth_rate, 0.0)
                    mc.clamped_front = True
            elif mc.depth < self.throat_depth():
                mc.in_throat = False
        if mc.in_throat:
            pass  # 喉の奥にあるエサは口唇まで来ない
        elif b.size > g:
            # 閉じる唇がエサを押し込む深さ。開きがエサの径まで狭まったときは 0、保持の開き G_h で半径（全体が口裂の内側）になる。
            # いきなり半径まで押し込むと、浅く入ったエサが 1 刻みで約 4 mm 動き、ハリスが張ってハリが抜ける
            g_h = p.hold.gape_hold
            x = min(max((g - g_h) / (b.size - g_h), 0.0), 1.0) if b.size > g_h else 0.0
            front = 0.5 * b.size * math.sqrt(1.0 - x * x)
            if mc.depth < front:
                mc.depth, mc.depth_rate = front, max(mc.depth_rate, 0.0)
                mc.clamped_front = True
        elif mc.depth < 0.0:
            outcome = MouthOutcome.EXPELLED

        eye3 = mouth - mc.depth * e1 + mc.lateral * e2 + mc.side * fr.e3
        eye_v3 = v_mouth - mc.depth_rate * e1
        eye = fr.mouth2 - mc.depth * fr.e1_2 + mc.lateral * fr.e2_2
        eye_v = fish.body.point_velocity(fr.mouth2) - mc.depth_rate * fr.e1_2
        f_sinker = f_sinker3.copy()
        f_fish = fr.plane.to_plane(-f_sinker3)
        result = MouthStepResult(outcome, f_sinker, [(fr.mouth2, f_fish)], eye, eye_v, t_mag, eye3, eye_v3)

        # 張力がエサ保持力を超えるとハリがエサから抜ける（口唇でエサが止まっているとき）。
        # 抜ける瞬間を dt_strike の分解能で求め、残りの時間はハリの運動として解く
        if outcome is MouthOutcome.NONE and mc.clamped_front:
            n_sub = max(1, int(math.ceil(dt / p.sim.dt_strike - 1e-9)))
            h = dt / n_sub
            for k in range(1, n_sub + 1):
                tau = k * h
                sp = sp3 + sv3 * tau
                dvec = sp - (vend + vend_v * tau)
                d = math.sqrt(float(dvec @ dvec))
                rate = float((sv3 - vend_v) @ (dvec / d)) if d > 1e-12 else 0.0
                if tether.tension_from(d, rate) > b.bait_p.hook_hold_force:
                    mc.phase = HookPhase.SLIDING
                    mc.eye = np.array([-mc.depth, mc.lateral, mc.side])
                    mc.lam_rate = 0.0
                    rest = dt - (k - 1) * h
                    sub = self._step_hook(fish, mc, tether, sinker_pos + sinker_vel * (dt - rest), sinker_vel, rest)
                    wa, wb = (dt - rest) / dt, rest / dt
                    sub.sinker_force = wa * f_sinker + wb * sub.sinker_force
                    sub.fish_forces = [(at, wb * fv) for at, fv in sub.fish_forces] + [(fr.mouth2, wa * f_fish)]
                    return sub
        return result

    # -- 段階 2〜4: ハリの移動・接触・穿刺 -----------------------------------------
    def _step_hook(self, fish, mc, tether, sinker_pos, sinker_vel, dt) -> MouthStepResult:
        p = self.p
        hp, tp = p.hook, p.tissue
        suction = fish.suction
        fr = mouth_frame(fish)
        e1, e2, e3, mouth, v_mouth = fr.e1, fr.e2, fr.e3, fr.mouth, fr.v_mouth
        sinker_pos, sinker_vel = rod3(sinker_pos), rod3(sinker_vel)
        g, w = suction.gape(), suction.mouth_width()
        hook_volume = hp.mass / hp.density
        m_h = hp.mass + 0.5 * p.env.rho_w * hook_volume
        r_h = fluid.sphere_radius(hook_volume)

        n_sub = max(1, int(math.ceil(dt / p.sim.dt_strike - 1e-9)))
        h = dt / n_sub
        f_sink_acc = np.zeros(3)
        f_fish_acc = np.zeros(3)
        outcome = MouthOutcome.NONE
        t_mag = 0.0

        def world_of(v3: np.ndarray) -> np.ndarray:
            return mouth + v3[0] * e1 + v3[1] * e2 + v3[2] * e3

        def world_dir(v3: np.ndarray) -> np.ndarray:
            return v3[0] * e1 + v3[1] * e2 + v3[2] * e3

        # ハリスの口外方向（目→オモリ）。目が口内にある間だけ口内方向 t_in を更新する
        eye_w = world_of(mc.eye)
        dvec = sinker_pos - eye_w
        t_hat = _unit(dvec)
        t_hat_m = np.array([t_hat @ e1, t_hat @ e2, t_hat @ e3])  # 左右成分も通す（3D の糸の向き）
        thr = p.throat
        x_t = self.throat_depth()
        q = None  # ハリスが折れ曲がる縁の点（口座標）
        if mc.eye[0] < 0.0:
            if thr.enabled and mc.eye[0] < -x_t:  # 目が喉の狭まりより奥: ハリスは狭まりのすき間を通る
                off = np.array([x_t, 0.0, 0.0])
                q = self.wrap_point(mc.eye + off, t_hat_m, thr.slit_height, thr.slit_width)
                q = None if q is None else q - off
            else:
                q = self.wrap_point(mc.eye, t_hat_m, g, w)
            if mc.phase is HookPhase.SLIDING:
                mc.t_in = _unit(t_hat_m) if q is None else _unit(q - mc.eye)
        delta_off, d_p = self.point_offset(mc.t_in, mc.roll)
        tin_w = world_dir(mc.t_in)
        # 糸は縁 q で折れ曲がっても摩擦なしで滑る。張力は 目→q→オモリ の経路の長さで決める（目とオモリの直線距離を
        # 使うと、目が q へ寄るほど糸が伸びることになり、張力が自分で増えてハリを弾き飛ばす）。
        # ハリは t_in 方向だけに動くので、駆動は張力の t_in 成分。残りの反力は口唇（魚体）が受ける
        q_w = None if q is None else world_of(q)
        f_bend_acc = np.zeros(3)
        # ハリのまわりの水の、口に対する t_in 方向の速度（口内は口腔の流れ、口の外は静水）
        u_w = -suction.cavity_flow() * float(mc.t_in[0]) if mc.eye[0] < 0.0 else -float(v_mouth @ tin_w)

        i = 0
        for i in range(n_sub):
            eye_w = world_of(mc.eye) + v_mouth * (i * h)
            eye_v = v_mouth + mc.lam_rate * tin_w
            if q_w is None:
                dvec = sinker_pos + sinker_vel * (i * h) - eye_w
                d = math.sqrt(float(dvec @ dvec))
                uvec = dvec / d if d > 1e-12 else t_hat
                rate = float((sinker_vel - eye_v) @ uvec)
                u_eye = uvec  # 目での糸の向き
            else:
                q_now = q_w + v_mouth * (i * h)
                dvec, inner = sinker_pos + sinker_vel * (i * h) - q_now, q_now - eye_w
                d_out, d_in = math.sqrt(float(dvec @ dvec)), math.sqrt(float(inner @ inner))
                d = d_out + d_in
                uvec = dvec / d_out if d_out > 1e-12 else t_hat
                u_eye = inner / d_in if d_in > 1e-12 else tin_w
                rate = float((sinker_vel - v_mouth) @ uvec) - mc.lam_rate * float(tin_w @ u_eye)
            t_mag = tether.tension_from(d, rate)
            drive = t_mag * max(float(u_eye @ tin_w), 0.0)
            resist = 0.0
            if mc.phase in (HookPhase.DEFORM, HookPhase.CUTTING):
                resist = mc.c_p * mc.f_t
            # 切断相で駆動が切断抵抗に届かなければ静止（静摩擦）
            if mc.phase is HookPhase.CUTTING and mc.lam_rate <= 0.0 and drive * mc.c_p <= tp.cutting_force + tp.friction_per_depth * mc.z:
                mc.lam_rate = 0.0
                resist = drive
                stuck = True
            else:
                stuck = False
            if mc.phase is HookPhase.SLIDING:  # 口の中を動くハリの水の抵抗（糸がたるめばこれで止まる）
                v_rel = np.array([mc.lam_rate - u_w, 0.0])
                resist = -float(fluid.sphere_drag(v_rel, r_h, p.env.rho_w, p.env.nu_w)[0])
            mc.lam_rate += (drive - resist) / m_h * h
            step = mc.lam_rate * h
            if mc.phase is HookPhase.SLIDING and step < 0.0 and self.cavity_blocks(mc, mc.eye + step * mc.t_in, delta_off):
                # 組織に跳ね返されて奥へ戻ったハリは口腔の壁で止まる（柔らかい組織なので跳ね返らない）
                mc.lam_rate = step = 0.0
            pt_prev = mc.eye + delta_off
            mc.eye = mc.eye + step * mc.t_in
            pt = mc.eye + delta_off
            f_sink_acc += -t_mag * uvec
            f_bend_acc += t_mag * uvec - drive * tin_w
            mc.peak_tension = max(mc.peak_tension, t_mag)

            if mc.phase is HookPhase.SLIDING:
                hit = None
                radial = math.hypot(pt[1], pt[2])
                crossed_throat = thr.enabled and pt_prev[0] < -x_t <= pt[0]
                if crossed_throat:
                    lam = (-x_t - pt_prev[0]) / (pt[0] - pt_prev[0])
                    c = pt_prev + lam * (pt - pt_prev)
                    if self.ellipse_index(c, thr.slit_height, thr.slit_width) >= self.lip_threshold(thr.slit_height, thr.slit_width):
                        hit = ("throat", c, self.lip_normal(c, thr.slit_height, thr.slit_width, thr.edge_radius))
                elif thr.enabled and pt[0] < -x_t:
                    pass  # 狭まりより奥（食道側）は壁の判定をしない
                elif pt[0] < 0.0 and radial >= p.suction.cavity_radius and not mc.wall_slipped:
                    hit = ("wall", pt.copy(), np.array([0.0, pt[1] / radial, pt[2] / radial]))
                elif pt_prev[0] < 0.0 <= pt[0]:
                    lam = -pt_prev[0] / (pt[0] - pt_prev[0])
                    c = pt_prev + lam * (pt - pt_prev)
                    if self.ellipse_index(c, g, w) >= self.lip_threshold(g, w):
                        hit = ("lip", c, self.lip_normal(c, g, w))
                    else:
                        outcome = MouthOutcome.SLIPPED  # すり抜け
                        mc.slip_reason = "through"
                if mc.eye[0] > 0.0 and pt[0] > 0.0 and outcome is MouthOutcome.NONE and hit is None:
                    outcome = MouthOutcome.SLIPPED
                    mc.slip_reason = "through"
                if hit is not None:
                    kind, c, n_t = hit
                    cos_b = float(d_p @ n_t)
                    beta = math.acos(min(max(cos_b, -1.0), 1.0))
                    c_p = float(mc.t_in @ d_p)
                    if c_p <= 0.0 or math.tan(beta) > hp.mu_point or cos_b <= 0.0:
                        if kind == "wall":
                            mc.wall_slipped = True  # 壁に沿って滑り、次の接触へ
                        elif kind == "throat":
                            pass  # 狭まりの縁を滑って口腔へ抜け、口唇の判定へ続く
                        else:
                            outcome = MouthOutcome.SLIPPED
                            mc.slip_reason = f"lip_slide(beta={math.degrees(beta):.0f}deg)"
                    else:
                        mc.phase = HookPhase.DEFORM
                        mc.contact_kind, mc.contact_point, mc.n_t = kind, c, n_t
                        mc.c_p = c_p
                        mc.delta = mc.delta_rate = mc.f_v = mc.f_t = 0.0
                if outcome is not MouthOutcome.NONE:
                    break
                continue

            # 接触中: 組織の変形・破断・切断
            mc.delta_rate = mc.c_p * mc.lam_rate
            if mc.phase is HookPhase.DEFORM:
                mc.delta += mc.delta_rate * h
                mc.f_v += (tp.k_dynamic * mc.delta_rate - mc.f_v / tp.tau_s) * h
                mc.f_t = max(0.0, tp.k_static_1 * mc.delta + tp.k_static_2 * mc.delta**2 + mc.f_v)
                if mc.delta < 0.0:  # 引き戻されて接触が外れた
                    mc.phase = HookPhase.SLIDING
                    mc.f_t = 0.0
                elif mc.f_t >= rupture_force(mc.delta_rate, tp.f_rupture_0, tp.f_rupture_inf, tp.v_sat):
                    mc.phase = HookPhase.CUTTING
                    mc.rupture_speed = mc.delta_rate
                    mc.z = 0.0
                # 吐出などで口が開き、ハリ先が口裂の内側に入ると外れる
                if mc.contact_kind == "lip" and self.ellipse_index(mc.contact_point, g, w) < self.lip_threshold(g, w):
                    outcome = MouthOutcome.SLIPPED
                    mc.slip_reason = "opened"
                    break
            else:  # CUTTING
                mc.z = max(0.0, mc.z + mc.delta_rate * h)
                mc.f_t = tp.cutting_force + tp.friction_per_depth * mc.z
                if mc.z >= hp.seat_depth:
                    mc.phase = HookPhase.SEATED
                    outcome = MouthOutcome.HOOKED
                    break
                if t_mag < tp.cutting_force:
                    mc.low_tension_time += h
                    if mc.low_tension_time >= tp.shallow_timeout:
                        outcome = MouthOutcome.SHALLOW
                        break
                else:
                    mc.low_tension_time = 0.0
            d_p_w = world_dir(d_p)
            # 静止中に組織（魚）が受けるのは駆動とつり合う分だけ（切断抵抗をそのまま渡すと、糸がたるんでも魚が引かれる）
            f_fish_acc += (drive / mc.c_p if stuck else mc.f_t) * d_p_w

        n_done = i + 1
        tether.tension = t_mag
        tether.peak_tension = max(tether.peak_tension, t_mag)
        eye_w = world_of(mc.eye)
        eye_v = v_mouth + mc.lam_rate * tin_w
        contact = world_of(mc.contact_point) if mc.contact_point is not None else mouth
        to2 = fr.plane.to_plane
        fish_forces = [(fr.mouth2, to2(f_bend_acc / n_done))]
        if mc.phase in (HookPhase.DEFORM, HookPhase.CUTTING, HookPhase.SEATED):
            fish_forces.append((fr.unpoint(contact), to2(f_fish_acc / n_done)))
        eye2 = fr.unpoint(eye_w)
        eye_v2 = to2(eye_v)
        return MouthStepResult(outcome, (f_sink_acc / n_done).copy(), fish_forces, eye2, eye_v2, t_mag, eye_w, eye_v)


# ---------------------------------------------------------------------------
# アワセの結果分類（文書 §7.6）
# ---------------------------------------------------------------------------
RESULT_LABELS = {
    "hooked": "掛かり（口掛かり）",
    "foul": "スレ掛かり",
    "shallow": "浅掛かり（外れ）",
    "slipped": "すっぽ抜け",
    "miss": "空振り",
    "tippet_break": "合わせ切れ",
}


def classify_awase(events, t_start: float, t_eval: float = 0.5) -> str:
    """アワセ開始 t_start から t_eval 秒の物理イベントで結果を分類する。"""
    window = [e for e in events if t_start <= e.t <= t_start + t_eval]
    kinds = [e.kind for e in window]
    for k in ("tippet_break", "hooked", "foul", "shallow", "slipped"):
        if k in kinds:
            return k
    return "miss"
