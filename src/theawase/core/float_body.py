"""ウキ: 軸対称の 3D 剛体（並進 3 自由度 + 軸の向き 2 自由度、軸まわりの自転は無視）。

ウキを軸方向に細かいスライス（円柱近似）に分け、各スライスについて
    浮力   ρ g V_i f_i           （f_i: スライスの水没率、傾きを含めて厳密に線形クリップ）
    抗力   法線: ½ρ C_d(Re) (2 r_i Δs f_i) |v_n| v_n   （円柱直交流の経験式）
           軸方向: ½ρ C_f(Re_L) (2π r_i Δs f_i) |v_a| v_a  （層流平板摩擦）
           肩（半径変化部）の形状抗力 ½ρ C_end π|Δ(r²)| |v_a| v_a
    付加質量 法線: C_a ρ π r_i² Δs f_i、軸方向: 排水質量 × 比率
を積算し、重心まわりの力とトルクを求める。浮心はスライスごとの水没部の中心に置くので、
メタセントリックな復元モーメントは形状から自然に出る（別途の「メタセンタ高さ」定数は不要）。

喫水線では表面張力（接触角 θc による鉛直成分 γ·2πr·cosθc）と接触線摩擦を加える。

ウキ軸の単位ベクトル e（3D）と角速度 ω（e に垂直）を状態とする。鉛直面内に限れば
e = (−sinφ, cosφ, 0) で、φ（鉛直上向きからの反時計回り）は従来の 2D モデルの角度に一致する。
弧長 s はウキ下端（足の先）から上向きに測る。
付加質量の並進–回転連成項は省略している（φ が小さい通常姿勢では小さい）。
"""

from __future__ import annotations

import math

import numpy as np

from theawase.core import fluid
from theawase.core.params import EnvParams, FloatParams


def _cross(a, b) -> np.ndarray:
    """3 成分ベクトルの外積（np.cross は小さな配列では遅い）。"""
    return np.array([a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]])


class FloatBody:
    def __init__(self, p: FloatParams, env: EnvParams):
        self.p = p
        self.env = env
        s0, s1, r, seg_idx = [], [], [], []
        s = 0.0
        top_start = None
        for k, seg in enumerate(p.segments):
            n = max(1, int(math.ceil(seg.length / p.slice_length - 1e-9)))
            ds = seg.length / n
            if seg.name == p.top_segment:
                top_start = s
            for j in range(n):
                a = s + j * ds
                b = a + ds
                mid = 0.5 * (a + b)
                frac = (mid - s) / seg.length
                s0.append(a)
                s1.append(b)
                r.append(seg.r_bottom + (seg.r_top - seg.r_bottom) * frac)
                seg_idx.append(k)
            s += seg.length
        if top_start is None:
            raise ValueError(f"top_segment '{p.top_segment}' がウキの部位にありません")
        self.total_length = s
        self.top_start = top_start
        self.top_length = self.total_length - top_start
        self.s0 = np.array(s0)
        self.s1 = np.array(s1)
        self.ds = self.s1 - self.s0
        self.s_mid = 0.5 * (self.s0 + self.s1)
        self.r = np.array(r)
        self.vol = math.pi * self.r**2 * self.ds
        dens = np.array([p.segments[k].density for k in seg_idx])
        m_i = dens * self.vol
        self.mass = float(m_i.sum())
        self.s_com = float((m_i * self.s_mid).sum() / self.mass)
        self.inertia = float((m_i * ((self.s_mid - self.s_com) ** 2 + self.ds**2 / 12.0)).sum())
        self.total_volume = float(self.vol.sum())
        # 肩（半径変化部）の面積: スライス下面で直前スライスとの r² 差、最上面は r²
        r2 = self.r**2
        prev = np.concatenate(([0.0], r2[:-1]))
        self.end_area_low = math.pi * np.abs(r2 - prev)
        self.end_area_top = math.pi * r2[-1]
        rho = env.rho_w
        self._rho_g_vol = rho * env.g * self.vol
        self._d2 = 2.0 * self.r
        self._d2ds = 2.0 * self.r * self.ds
        self._wet_ds = 2.0 * math.pi * self.r * self.ds
        self._am = p.added_mass_coeff_normal * rho * math.pi * self.r**2 * self.ds
        self._s0c, self._s1c = self.s0 - self.s_com, self.s1 - self.s_com
        self._arm2 = (self.s_mid - self.s_com) ** 2
        # 状態
        self.pos = np.zeros(3)  # 重心位置
        self.vel = np.zeros(3)
        self.e = np.array([0.0, 1.0, 0.0])  # 軸の向き（足→トップ）
        self.w = np.zeros(3)  # 角速度（e に垂直）
        # 直近の診断量
        self.buoyancy = 0.0
        self.submerged_volume = 0.0

    # -- 幾何 -------------------------------------------------------------------
    @property
    def phi(self) -> float:
        """鉛直面（x–y）内の傾き [rad]（2D モデルの角度）。"""
        return math.atan2(-self.e[0], self.e[1])

    @phi.setter
    def phi(self, value: float) -> None:
        self.e = np.array([-math.sin(value), math.cos(value), 0.0])

    @property
    def omega(self) -> float:
        """鉛直面内の角速度（ω の z 成分）。"""
        return float(self.w[2])

    @omega.setter
    def omega(self, value: float) -> None:
        self.w = np.array([0.0, 0.0, float(value)])

    def axis(self) -> np.ndarray:
        return self.e.copy()

    def point(self, s: float) -> np.ndarray:
        return self.pos + (s - self.s_com) * self.e

    def point_velocity(self, s: float) -> np.ndarray:
        r = (s - self.s_com) * self.e
        return self.vel + _cross(self.w, r)

    def top_point(self) -> np.ndarray:
        return self.point(self.total_length)

    def bottom_point(self) -> np.ndarray:
        return self.point(0.0)

    def place_upright(self, tip_y: float, x: float = 0.0, z: float = 0.0) -> None:
        """直立させ、トップ先端の高さを tip_y にする。"""
        self.e = np.array([0.0, 1.0, 0.0])
        self.w = np.zeros(3)
        self.vel = np.zeros(3)
        self.pos = np.array([x, tip_y - (self.total_length - self.s_com), z])

    def waterline_s(self) -> float:
        """喫水線の弧長位置（ウキ軸上で y=0 となる s）。"""
        c = float(self.e[1])
        if abs(c) < 1e-9:
            return float("nan")
        return self.s_com - self.pos[1] / c

    def exposure_length(self) -> float:
        """トップの水面上に出ている長さ [m]。"""
        s_wl = self.waterline_s()
        if not math.isfinite(s_wl):
            return 0.0
        return float(np.clip(self.total_length - s_wl, 0.0, self.top_length))

    def exposure_marks(self) -> float:
        return self.exposure_length() / self.p.mark_spacing

    # -- 力 ---------------------------------------------------------------------
    def compute(self, point_forces: list[tuple[float, np.ndarray]], dt: float | None = None) -> tuple[np.ndarray, np.ndarray]:
        """重心加速度と角加速度（ベクトル）を返す。point_forces は (弧長 s, 力ベクトル) の並び。"""
        env, p = self.env, self.p
        rho, g, nu = env.rho_w, env.g, env.nu_w
        e = self.e
        # スライス両端の y 座標
        cy = self.pos[1]
        y0 = cy + self._s0c * e[1]
        y1 = cy + self._s1c * e[1]
        ylo = np.minimum(y0, y1)
        yhi = np.maximum(y0, y1)
        span = yhi - ylo
        if span.min() > 1e-12:
            f = (0.0 - ylo) / span
        else:
            with np.errstate(divide="ignore", invalid="ignore"):
                f = np.where(span > 1e-12, (0.0 - ylo) / span, (ylo < 0.0).astype(float))
        f = np.minimum(np.maximum(f, 0.0), 1.0)
        # 浮心（水没部の中心）の弧長: 下側の端から f/2
        low_is_s0 = y0 <= y1
        s_c = np.where(low_is_s0, self.s0 + 0.5 * f * self.ds, self.s1 - 0.5 * f * self.ds)

        force = np.array([0.0, -self.mass * g, 0.0])
        torque = np.zeros(3)

        # 浮力
        fb = self._rho_g_vol * f
        self.buoyancy = float(fb.sum())
        self.submerged_volume = float((self.vol * f).sum())
        force[1] += self.buoyancy
        fb_vec = np.zeros((len(fb), 3))
        fb_vec[:, 1] = fb
        lever = s_c - self.s_com  # 重心からの弧長（rel = lever·e なので r × F = e × (lever·F)）
        torque += _cross(e, lever @ fb_vec)

        # 抗力（スライス速度 = 重心速度 + ω × r）
        sub = f > 0.0
        rot_damp = 0.0
        trans_damp = 0.0
        if np.any(sub):
            v = self.vel[None, :] + lever[:, None] * _cross(self.w, e)[None, :]
            va = v @ e
            vn_vec = v - va[:, None] * e[None, :]
            vn = np.sqrt(np.einsum("ij,ij->i", vn_vec, vn_vec))
            # 法線（円柱直交流）
            re_n = vn * 2.0 * self.r / nu
            cd = fluid.cylinder_cd(re_n)
            fn = -0.5 * rho * cd * (self._d2ds * f) * vn  # × vn_vec
            # 法線抗力の回転への減衰係数 D = Σ c_i |v_n,i| r_i²（積分で陰的に使う。細いウキは慣性が小さく、
            # 速く傾くと陽的な抗力で角速度が毎刻み反転して発散するため）
            fn_wet = np.where(sub, -fn, 0.0)
            rot_damp = float((fn_wet * lever ** 2).sum())
            trans_damp = float(fn_wet.sum())  # 軸に垂直な並進への減衰係数 [kg/s]
            # 軸方向: 摩擦 + 肩の形状抗力
            l_sub = max(float((self.ds * f).sum()), 1e-3)
            cf = fluid.flat_plate_cf((ava := np.abs(va)) * l_sub / nu)
            wet_a = self._wet_ds * f
            fa = -0.5 * rho * cf * wet_a * ava * va
            fa += -0.5 * rho * p.end_drag_coeff * self.end_area_low * (f > 0.5) * ava * va
            # 線形の側面減衰（濡れ面積あたり）。山邉ら（2007）がウキの応答から同定した c/A ≈ 2.35 N·s/m³。
            # 低速では Blasius の摩擦（速度の 1.5 乗）より大きく、なじみ・戻りの揺れを減衰させる
            fa += -p.side_damping_per_area * wet_a * va
            fvec = fn[:, None] * vn_vec + fa[:, None] * e[None, :]
            fvec = np.where(sub[:, None], fvec, 0.0)
            force += fvec.sum(axis=0)
            torque += _cross(e, lever @ fvec)
            # 最上端の面（トップ先端が水没した場合のみ）
            if f[-1] >= 1.0:
                fe = -0.5 * rho * p.end_drag_coeff * self.end_area_top * abs(va[-1]) * va[-1]
                force += fe * e
                torque += _cross((s_c[-1] - self.s_com) * e, fe * e)

        # 喫水線: 表面張力と接触線摩擦
        s_wl = self.waterline_s()
        if math.isfinite(s_wl) and 0.0 < s_wl < self.total_length:
            idx = int(np.searchsorted(self.s1, s_wl))
            idx = min(idx, len(self.r) - 1)
            perim = 2.0 * math.pi * self.r[idx]
            v_wl = self.point_velocity(s_wl)
            f_wl = np.array([0.0, -env.surface_tension * perim * math.cos(p.contact_angle), 0.0])
            f_wl += -p.contact_line_friction * perim * float(v_wl @ e) * e
            force += f_wl
            r_wl = (s_wl - self.s_com) * e
            torque += _cross(r_wl, f_wl)
            wl_cap = env.surface_tension * perim * p.meniscus_hysteresis
        else:
            wl_cap, r_wl = 0.0, None

        # 外力（糸）
        for s, fv in point_forces:
            fv = fv if len(fv) == 3 else np.array([fv[0], fv[1], 0.0])
            force += fv
            torque += _cross((s - self.s_com) * e, fv)

        # 付加質量・付加慣性
        am_f = self._am * f
        m_n = self.mass + float(am_f.sum())
        m_a = self.mass + p.added_mass_ratio_axial * rho * self.submerged_volume

        # 喫水線の接触角ヒステリシス（メニスカスの不感帯）: 接触線を動かすには最大 F_h = γ·πd·Δcosθ の力が要る。
        # 軸方向の他の力と慣性で接触線を止められるなら止め（静止摩擦）、止められなければ F_h で逆らう（動摩擦）。
        # 細いトップでは F_h/k が 0.1〜1 目盛りの不感帯になる（調査レポート「ヘラブナのアタリとウキ挙動」§1.5）
        if wl_cap > 0.0 and dt is not None and dt > 0.0:
            f_need = -(float(force @ e) + m_a * float(self.vel @ e) / dt)
            f_fr = min(max(f_need, -wl_cap), wl_cap)
            force = force + f_fr * e
            torque += _cross(r_wl, f_fr * e)
        i_eff = self.inertia + float((am_f * self._arm2).sum())
        fa_tot = float(force @ e)
        acc = fa_tot / m_a * e + (force - fa_tot * e) / m_n
        alpha = (torque - float(torque @ e) * e) / i_eff  # 軸まわりの自転は無視
        self._m_axial = m_a
        self._m_normal = m_n
        self._i_eff = i_eff
        self._rot_damp = rot_damp / i_eff  # [1/s]
        self._trans_damp = trans_damp / m_n  # [1/s]
        return acc, alpha

    def integrate(self, acc: np.ndarray, alpha, dt: float) -> None:
        # 軸に垂直な並進の法線抗力も陰的に（回転と同じ理由）
        dt_n = getattr(self, "_trans_damp", 0.0)
        e = self.e
        v_ax = float(self.vel @ e) * e
        v_n = self.vel - v_ax
        a_ax = float(acc @ e) * e
        a_n = acc - a_ax
        v_n = (v_n + (a_n + dt_n * v_n) * dt) / (1.0 + dt_n * dt)
        self.vel = v_ax + a_ax * dt + v_n
        self.pos = self.pos + self.vel * dt
        if np.ndim(alpha) == 0:
            alpha = np.array([0.0, 0.0, float(alpha)])
        # 回転の抗力は陰的に: w' = (w + dt(α + D w)) / (1 + dt D)（α には陽的な抗力トルク −D w が含まれる）
        dmp = getattr(self, "_rot_damp", 0.0)
        w = (self.w + (alpha + dmp * self.w) * dt) / (1.0 + dmp * dt)
        w = w - float(w @ self.e) * self.e
        self.w = w
        ang = math.sqrt(float(w @ w)) * dt
        if ang > 0.0:
            k = w / math.sqrt(float(w @ w))
            e = self.e
            e = e * math.cos(ang) + _cross(k, e) * math.sin(ang) + k * float(k @ e) * (1.0 - math.cos(ang))
            self.e = e / math.sqrt(float(e @ e))

    @property
    def axial_mass(self) -> float:
        return getattr(self, "_m_axial", self.mass)

    def point_mass(self, s: float) -> float:
        """弧長 s の点を軸に垂直に押したときの見かけの質量 1/(1/m_n + r²/I)（傾いたウキを糸が横に引くとき）。"""
        m_n = getattr(self, "_m_normal", self.mass)
        i_eff = getattr(self, "_i_eff", self.inertia)
        r = s - self.s_com
        return 1.0 / (1.0 / m_n + r * r / max(i_eff, 1e-12))
