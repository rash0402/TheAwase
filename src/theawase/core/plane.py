"""魚の鉛直面と竿の鉛直面をつなぐ 2.5 次元の幾何（合わせの向きの 3D 化）。

ワールドは竿・道糸・ウキ・オモリを含む鉛直面（竿の面, z = 0）の 2D で解く。魚は、竿の面を
鉛直軸（x = x_p の直線）まわりに水平角 χ だけ回した、自分の鉛直面の中を 2D で動く:

    3D 位置   X = (x_p + (x − x_p) cos χ,  y,  (x − x_p) sin χ)
    3D ベクトル V = (v_x cos χ,  v_y,  v_x sin χ)

χ = 0 なら魚の面は竿の面に一致し、従来の 2D モデルと同じになる。

ハリスはオモリからほぼ鉛直に垂れるので、取り込んだ点を通る鉛直軸まわりに面を回しただけでは、
オモリはいつも魚の面の中にあり、χ はハリの向きに効かない。糸が口の横から来るのは、魚がオモリの
真下から離れたうえで向きを変えたとき（turn）で、そのとき面は魚体の中心まわりに回り、オモリが面の外に出る。両方の面にまたがるのは
オモリ（竿の面）と口内のハリ（魚の面）を結ぶハリスだけで、その張力は 3D の距離から計算する。

力の受け渡しの仮定［モデル］:
- オモリは竿の面に拘束されているとみなし、ハリス張力の面外成分（z）は捨てる。
- 魚には張力の魚の面内の成分だけを与え、面に垂直な水平成分は胸びれ・体側の抵抗が受け止める
  とみなして捨てる（魚体は面外へ動かない）。
これらは「ハリの向き（口内の幾何）」を 3D にすることを優先した近似で、面外の運動は解いていない。
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np


@dataclass
class FishPlane:
    """魚の鉛直面。

    yaw = χ [rad]（竿の面 +x から +z へ水平に測る）。魚の面の 2D 座標 x は、3D の点
    (pivot_x, ·, origin_z) を x = x_ref として、方位 (cos χ, 0, sin χ) に沿って測る。
    魚が向きを変える（turn）と、面は魚体の中心を通る鉛直軸まわりに回る。寄る間は狙うエサの方へ回るので
    （heading_error）、エサは吸い込む前に面の上へ来る。面を平行移動させることはない（魚体が跳ぶため）。
    """

    yaw: float = 0.0
    pivot_x: float = 0.0
    x_ref: float | None = None
    origin_z: float = 0.0
    yaw_rate: float = 0.0  # 向きを変えている速さ dχ/dt [rad/s]（口の速度に効く）

    @property
    def cs(self) -> tuple[float, float]:
        c = self.__dict__.get("_cs")
        if c is None or c[0] != self.yaw:
            c = self.__dict__["_cs"] = (self.yaw, (math.cos(self.yaw), math.sin(self.yaw)))
        return c[1]

    @property
    def xr(self) -> float:
        return self.pivot_x if self.x_ref is None else self.x_ref

    def offset(self, p3: np.ndarray) -> float:
        """3D 点の、面からの水平のずれ（面の法線 (−sin χ, 0, cos χ) の側が正）。"""
        c, s = self.cs
        return -(float(p3[0]) - self.pivot_x) * s + (float(p3[2]) - self.origin_z) * c

    def heading_error(self, body2: np.ndarray, p3: np.ndarray) -> float:
        """魚体の中心 body2（2D）から見て、点 p3 が面に入るまでに要る水平の回転角 [rad]（±π/2 以内）。"""
        along = float(self.unpoint(p3)[0]) - float(body2[0])
        return math.remainder(math.atan2(self.offset(p3), along), math.pi)

    def turn(self, new_yaw: float, about_x: float, rate: float = 0.0) -> None:
        """面を 2D の x = about_x の点（魚体の中心）を通る鉛直軸まわりに回し、向きを new_yaw にする。"""
        q = self.point(np.array([about_x, 0.0]))
        self.pivot_x, self.x_ref, self.origin_z = float(q[0]), float(about_x), float(q[2])
        self.yaw = float(new_yaw)
        self.yaw_rate = float(rate)

    def point(self, p2: np.ndarray) -> np.ndarray:
        """魚の面の 2D 点 → 3D。"""
        c, s = self.cs
        dx = float(p2[0]) - self.xr
        return np.array([self.pivot_x + dx * c, float(p2[1]), self.origin_z + dx * s])

    def vec(self, v2: np.ndarray) -> np.ndarray:
        """魚の面の 2D ベクトル → 3D。"""
        c, s = self.cs
        return np.array([float(v2[0]) * c, float(v2[1]), float(v2[0]) * s])

    def turn_velocity(self, p3: np.ndarray, center3: np.ndarray) -> np.ndarray:
        """向きを変えていることによる点の速度（鉛直軸まわりの回転, χ が増える向き）。"""
        r = p3 - center3
        return self.yaw_rate * np.array([-r[2], 0.0, r[0]])

    def to_plane(self, f3: np.ndarray) -> np.ndarray:
        """3D ベクトルの、魚の面内の成分（2D）。面に垂直な水平成分は捨てる。"""
        c, s = self.cs
        return np.array([float(f3[0]) * c + float(f3[2]) * s, float(f3[1])])

    def unpoint(self, p3: np.ndarray) -> np.ndarray:
        """3D 点を魚の面へ射影した 2D 点。"""
        c, s = self.cs
        return np.array([self.xr + (float(p3[0]) - self.pivot_x) * c + (float(p3[2]) - self.origin_z) * s, float(p3[1])])


def rod3(v2: np.ndarray) -> np.ndarray:
    """2D の点・ベクトル（竿の面, z = 0）→ 3D。3D ならそのまま（コピー）。"""
    if len(v2) == 3:
        return np.array(v2, dtype=float)
    return np.array([float(v2[0]), float(v2[1]), 0.0])


def swing_into_rod_plane(p3: np.ndarray, v3: np.ndarray, center: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """3D 点を、center（竿の面の点）を通る鉛直軸まわりに回して竿の面へ移す。

    center からの距離（ハリスの長さ）が変わらないので、魚の面から竿の面へエサを戻しても
    張力が跳ばない。速度も同じ回転で移す。
    """
    dx, dz = float(p3[0]) - float(center[0]), float(p3[2])
    r = math.hypot(dx, dz)
    if r < 1e-12:
        return np.array([float(p3[0]), float(p3[1])]), np.array([float(v3[0]), float(v3[1])])
    c, s = dx / r, dz / r
    sign = 1.0 if dx >= 0.0 else -1.0
    # 回転角 θ: (dx, dz) → (sign·r, 0)
    ct, st = sign * c, -sign * s
    x = float(center[0]) + sign * r
    vx = ct * float(v3[0]) - st * float(v3[2])
    return np.array([x, float(p3[1])]), np.array([vx, float(v3[1])])
