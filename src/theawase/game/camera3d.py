"""全体図の透視投影（描画ライブラリに依存しない）。

座標は物理コアと同じ: x 沖, y 上, z 釣り人から見て右。カメラは釣り人の頭の後ろ上から沖のウキの方を見る。
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np


@dataclass
class PerspectiveCamera:
    eye: np.ndarray  # カメラ位置 [m]
    target: np.ndarray  # 注視点 [m]
    focal: float  # 焦点距離 [px]（距離 1 m で 1 m が何 px か）
    center: tuple[float, float]  # 画面上の注視点の位置 [px]
    near: float = 0.1  # これより手前（カメラ座標の奥行き [m]）は描かない

    def __post_init__(self):
        self.eye = np.asarray(self.eye, float)
        self.target = np.asarray(self.target, float)
        f = self.target - self.eye
        self.fwd = f / np.linalg.norm(f)
        r = np.cross(self.fwd, np.array([0.0, 1.0, 0.0]))  # 前 × 上 = 右（+z 側）
        self.right = r / np.linalg.norm(r)
        self.up = np.cross(self.right, self.fwd)

    def depth(self, p) -> float:
        return float((np.asarray(p, float) - self.eye) @ self.fwd)

    def project(self, p) -> tuple[float, float] | None:
        """3D 点 → 画面 [px]。カメラの後ろ（near より手前）なら None。2D の点は z = 0 とみなす。"""
        p = np.asarray(p, float)
        if len(p) == 2:
            p = np.array([p[0], p[1], 0.0])
        d = p - self.eye
        zc = float(d @ self.fwd)
        if zc < self.near:
            return None
        s = self.focal / zc
        return (self.center[0] + s * float(d @ self.right), self.center[1] - s * float(d @ self.up))

    def project_many(self, pts) -> list[tuple[float, float]]:
        """点列を投影し、カメラの後ろの点は落とす。"""
        out = []
        for p in pts:
            q = self.project(p)
            if q is not None:
                out.append(q)
        return out

    def horizon_y(self) -> float:
        """水面（y = 0）の無限遠の線の画面の高さ [px]。"""
        f = np.array([self.fwd[0], 0.0, self.fwd[2]])
        n = float(np.linalg.norm(f))
        if n < 1e-9:
            return -1e9
        far = np.array([self.eye[0], 0.0, self.eye[2]]) + 1e5 * f / n
        q = self.project(far)
        return q[1] if q is not None else -1e9


def angler_camera(rect_size: tuple[int, int], rect_origin: tuple[int, int], float_x: float,
                  eye_back: float = 1.6, eye_height: float = 1.7, half_width: float = 1.4,
                  target_depth: float = -0.35) -> PerspectiveCamera:
    """釣り人の目線（手元の後ろ上）から、ウキの手前を見るカメラ。

    float_x の距離で左右 ±half_width [m] が画面の幅に収まるよう焦点距離を決める。
    """
    w, h = rect_size
    eye = np.array([-eye_back, eye_height, 0.0])
    target = np.array([0.55 * float_x, target_depth, 0.0])
    dist = float(np.linalg.norm(np.array([float_x, 0.0, 0.0]) - eye))
    focal = 0.5 * (w - 16) * dist / half_width
    cx, cy = rect_origin[0] + 0.5 * w, rect_origin[1] + 0.55 * h
    return PerspectiveCamera(eye, target, focal, (cx, cy))


def yaw_text(yaw: float) -> str:
    """竿を左右に振った角の言葉。"""
    deg = math.degrees(yaw)
    if abs(deg) < 1.0:
        return "正面"
    return f"{'右' if deg > 0 else '左'} {abs(deg):.0f}°"


def follow_x(cam_x: float, target_x: float, dt: float, dead: float = 0.02, tau: float = 0.5) -> float:
    """ウキの画面の視点の横位置を、ウキ（target_x）に遅れてなめらかについていかせる。

    視点からのずれが dead [m] を超えた分だけを、時定数 tau [s] で詰める。ずれ全体の割合で一度に動かすと、
    ウキがゆっくり寄るとき、ずれが dead を超えるたびに視点が数 mm 跳び（画面で約 7 px）、ウキが横にピクッと動いて見えた。
    """
    d = target_x - cam_x
    excess = d - min(max(d, -dead), dead)
    if excess == 0.0 or dt <= 0.0:
        return cam_x
    return cam_x + excess * (1.0 - math.exp(-dt / tau))
