"""沈む道糸（多リンク・陰的積分）。

竿先からウキ足までの道糸を N 本の片側ばね（引張のみの Kelvin–Voigt）でつないだ質点列として扱う。
水中の質点には見かけ重量（ナイロンは水より重い）、付加質量、Morison 型の抗力が働く。
山辺・熊本・西原（2006, 精密工学会誌 72(7):895–902）と同じ多リンクの考え方。

糸は硬く質点は軽いので、内部の質点は後退オイラー法（Baraff & Witkin 1998 型の線形化）で積分する。
両端（ウキ足と竿先）は他の要素が与える位置・速度で、端の力は刻みの始めの状態から陽的に返す。
抗力の係数は刻みの始めの相対速度で凍結し、陰的な減衰として扱う。
"""

from __future__ import annotations

import math

import numpy as np

from theawase.core.fluid import line_cd

_EYE = np.eye(3)[None, :, :]
RHO_AIR = 1.2  # kg/m^3（空中の質点の抗力にだけ使う）


class SinkingLine:
    """多リンクの道糸。端点 a = ウキ足、端点 b = 竿先。"""

    def __init__(self, name: str, E: float, diameter: float, density: float, rest_length: float, n_links: int,
                 damping_ratio: float, breaking_load: float, rho_w: float, g: float,
                 cd_normal: float, cf_tangent: float, added_mass_coeff: float,
                 cd_re_coeff: float = 0.0, cd_re_exponent: float = 0.0, nu_w: float = 1.0e-6,
                 white_floor: bool = False):
        self.name = name
        self.diameter = diameter
        self.rest_length = rest_length
        self.n_links = int(n_links)
        self.l0 = rest_length / self.n_links
        self.area = math.pi * (0.5 * diameter) ** 2
        self.k = E * self.area / self.l0
        self.rho_line = density
        self.rho_w = rho_w
        self.g = g
        self.cd_n = cd_normal
        self.cd_a, self.cd_b, self.nu = cd_re_coeff, cd_re_exponent, nu_w
        self.white_floor = bool(white_floor)
        self.cf_t = cf_tangent
        self.ca = added_mass_coeff
        self.m_line = density * self.area * self.l0  # 1 質点あたりの糸の質量
        # 区間の減衰（隣り合う 2 質点の換算質量に対する減衰比）
        self.c_link = 2.0 * damping_ratio * math.sqrt(self.k * 0.5 * self.m_line * (1.0 + self.ca))
        self.breaking_load = breaking_load
        self.broken = False
        self.tension = 0.0  # ウキ側の端の張力 [N]
        self.tip_tension = 0.0  # 竿側の端の張力 [N]
        self.peak_tension = 0.0
        n = self.n_links - 1
        self.x = np.zeros((n, 3))  # 3D（x 沖, y 上, z 右）
        self.v = np.zeros((n, 3))
        self._cache = None
        self.force_a = np.zeros(3)  # ウキ足に働く力 [N]
        N = 3 * n
        blk = np.arange(3)
        r_, c_ = (np.arange(n)[:, None, None] * 3 + blk[None, :, None]), (np.arange(n)[:, None, None] * 3 + blk[None, None, :])
        self._i_diag = r_ * N + c_
        self._i_up = r_[:-1] * N + c_[1:]
        self._i_lo = r_[1:] * N + c_[:-1]
        self._A = np.zeros((N, N))

    # ------------------------------------------------------------------
    @property
    def stiffness(self) -> float:
        """端の区間のばね定数（ウキ・竿先との連成の安定判定に使う）。"""
        return self.k

    @property
    def max_tension(self) -> float:
        return max(self.tension, self.tip_tension)

    def place(self, path: list[np.ndarray]) -> None:
        """折れ線 path（ウキ足 → … → 竿先）に沿って内部の質点を等間隔に置く。静止状態から始める。"""
        pts = np.array([p if len(p) == 3 else (p[0], p[1], 0.0) for p in path], dtype=float)
        seg = np.linalg.norm(np.diff(pts, axis=0), axis=1)
        s = np.concatenate(([0.0], np.cumsum(seg)))
        total = s[-1]
        targets = np.linspace(0.0, total, self.n_links + 1)[1:-1]
        self.x = np.column_stack([np.interp(targets, s, pts[:, k]) for k in range(3)])
        self.v = np.zeros_like(self.x)

    def points(self, pa: np.ndarray, pb: np.ndarray) -> np.ndarray:
        return np.vstack((pa, self.x, pb))

    # ------------------------------------------------------------------
    def _wet(self, y: np.ndarray) -> np.ndarray:
        """水中にある割合（水面の前後 1 mm でなめらかに切り替える）。"""
        return np.minimum(np.maximum(0.5 - y / 0.002, 0.0), 1.0)

    def prepare(self, pa: np.ndarray, va: np.ndarray, pb: np.ndarray, vb: np.ndarray,
                h: float | None = None) -> tuple[np.ndarray, np.ndarray]:
        """刻みの始めの状態で区間の張力を求め、ウキ足と竿先に働く力を返す。積分用に結果を保持する。

        h（刻み）を与えると、ウキ側の端の区間の張力を、隣の質点を 1 刻みでウキと同じ速さにするのに要る力
        （＋隣の区間の張力）で頭打ちにする。たるんだ糸が張った瞬間、硬い区間の伸びを陽的に力にすると、
        糸の質点の運動量 m·v の (ω·h)² 倍の力積がウキに加わり、ウキが 1 刻みで弾かれて横にピクッと振れた
        （数値の誤り。実際の糸が張るときの力積は、引き連れる糸の運動量の程度）。
        """
        if self.broken:
            self.tension = self.tip_tension = 0.0
            self._cache = None
            self.force_a = np.zeros(3)
            return np.zeros(3), np.zeros(3)
        P = np.concatenate((pa[None], self.x, pb[None]))
        V = np.concatenate((va[None], self.v, vb[None]))
        d = P[1:] - P[:-1]
        ln = np.maximum(np.sqrt(np.einsum("ij,ij->i", d, d)), 1e-12)
        u = d / ln[:, None]
        ext = ln - self.l0
        rate = np.einsum("ij,ij->i", V[1:] - V[:-1], u)
        T = np.where(ext > 0.0, self.k * ext + self.c_link * rate, 0.0)
        T = np.maximum(T, 0.0)
        if h is not None and len(T) > 1 and T[0] > T[1]:
            wet0 = float(self._wet(self.x[0:1, 1])[0]) if len(self.x) else 0.0
            m0 = self.m_line + wet0 * self.ca * self.rho_w * self.area * self.l0
            T[0] = min(T[0], T[1] + m0 * max(float(rate[0]), 0.0) / h)
        self.tension = float(T[0])
        self.tip_tension = float(T[-1])
        self.peak_tension = max(self.peak_tension, self.tension, self.tip_tension)
        self._cache = (P, V, u, ln, ext, T)
        self.force_a = T[0] * u[0]
        return self.force_a, -T[-1] * u[-1]

    def integrate(self, h: float, flow=None) -> None:
        """flow: 点列 (n, 3) → 流速 (n, 3)。与えると抗力を水に対する相対速度で求める（None なら静水）。"""
        if self._cache is None:
            return
        P, V, u, ln, ext, T = self._cache
        self._cache = None
        n = self.n_links - 1
        if n <= 0:
            return
        x, v = self.x, self.v
        y = x[:, 1]
        wet = self._wet(y)
        rho_f = wet * self.rho_w + (1.0 - wet) * RHO_AIR

        # 質量（糸 + 水中の付加質量）
        m = self.m_line + wet * self.ca * self.rho_w * self.area * self.l0
        # 見かけ重量
        f = np.zeros((n, 3))
        f[:, 1] = -(self.rho_line - wet * self.rho_w) * self.area * self.l0 * self.g

        # 区間の張力
        tf = T[:, None] * u  # 区間 j が P_j に及ぼす力（P_{j+1} へは逆向き）
        f += tf[1:]  # 区間 i（質点 i → i+1）が質点 i に及ぼす力
        f -= tf[:-1]  # 区間 i−1 が質点 i に及ぼす力

        # 抗力（質点の接線方向 = 両隣を結ぶ向き、係数は凍結）
        tan = P[2:] - P[:-2]
        tan /= np.maximum(np.sqrt(np.einsum("ij,ij->i", tan, tan)), 1e-12)[:, None]
        uw = flow(x) * wet[:, None] if flow is not None else 0.0
        vr = v - uw
        vpar_s = np.einsum("ij,ij->i", vr, tan)
        vperp = vr - vpar_s[:, None] * tan
        sp_perp = np.sqrt(np.einsum("ij,ij->i", vperp, vperp))
        if self.cd_a > 0.0:  # Re 依存（山邉ら 2005）
            re = np.minimum(np.maximum(sp_perp * self.diameter / self.nu, 1.0), 1.0e4)
            cd = line_cd(re, self.cd_a, self.cd_b, self.white_floor)  # 低 Re（沈降）は円柱の実測が下限
        else:
            cd = self.cd_n
        c_n = 0.5 * rho_f * cd * self.diameter * self.l0 * sp_perp + 1e-9
        c_t = 0.5 * rho_f * self.cf_t * math.pi * self.diameter * self.l0 * np.abs(vpar_s) + 1e-9
        tt = tan[:, :, None] * tan[:, None, :]
        eye = _EYE
        C = c_n[:, None, None] * (eye - tt) + c_t[:, None, None] * tt
        f -= np.einsum("nij,nj->ni", C, vr)

        # 区間の剛性・減衰の行列（張っている区間のみ）
        uu = u[:, :, None] * u[:, None, :]
        taut = (ext > 0.0) & (T > 0.0)
        Kl = (self.k * uu + (T / ln)[:, None, None] * (eye - uu)) * taut[:, None, None]
        Dl = self.c_link * uu * taut[:, None, None]
        G = h * Dl + h * h * Kl  # 区間ごとの寄与

        # 右辺: h (f0 + h Σ K (V_{j+1} − V_j))
        dV = V[1:] - V[:-1]
        kv = np.einsum("nij,nj->ni", Kl, dV)  # 区間 j の力の変化率（P_j 側、+）
        rhs = f.copy()
        rhs += h * kv[1:]
        rhs -= h * kv[:-1]
        rhs *= h

        # ブロック三重対角の行列を一度に組む（質点ごとのループは遅い）
        A = self._A  # ブロック三重対角の外は常に 0
        flat = A.reshape(-1)
        flat[self._i_diag] = m[:, None, None] * eye + h * C + G[:-1] + G[1:]
        if n > 1:
            off = -G[1:-1]
            flat[self._i_up] = off
            flat[self._i_lo] = off
        dv = np.linalg.solve(A, rhs.reshape(-1)).reshape(n, 3)
        self.v = v + dv
        self.x = x + h * self.v

    def check_break(self) -> bool:
        if not self.broken and self.max_tension > self.breaking_load:
            self.broken = True
            self.tension = self.tip_tension = 0.0
            return True
        return False


class StraightLine:
    """従来の道糸: 竿先〜ウキ足を一直線の片側ばね（質量なし）で結ぶ。SinkingLine と同じ呼び方で使う。"""

    def __init__(self, tether):
        self.t = tether
        self.force_a = np.zeros(3)
        self.tip_tension = 0.0

    def __getattr__(self, name):
        return getattr(self.t, name)

    def prepare(self, pa, va, pb, vb, h=None):
        self.force_a = self.t.force_on_a(pa, va, pb, vb)
        self.tip_tension = self.t.tension
        return self.force_a, -self.force_a

    def integrate(self, h: float, flow=None) -> None:
        pass

    def points(self, pa, pb):
        return np.zeros((0, 3))  # 形は描画側で決める（render.main_line_points）

    def check_break(self) -> bool:
        return self.t.check_break()
