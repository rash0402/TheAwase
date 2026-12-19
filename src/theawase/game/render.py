"""描画（pygame-ce）。物理状態は読むだけで書き換えない。

ビュー:
    FloatView       プレイヤーの視点。水面から出たウキのトップと、その映り込み・波紋。
    OverviewView    竿・道糸・ウキ・オモリ・エサの全体の側面図（小さく）。
    UnderwaterView  水中の断面（魚・エサ・ハリス）。口元の拡大図つき。隠すと「本番」。
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import pygame

from theawase.core.world import Snapshot
from theawase.game import fonts

# 色
SKY_TOP = (22, 40, 38)
SKY_BOTTOM = (48, 74, 66)
WATER_TOP = (30, 58, 56)
WATER_DEEP = (10, 24, 28)
LINE_COLOR = (230, 230, 220)
TIPPET_COLOR = (200, 220, 230)
TEXT = (235, 235, 225)
SUBTEXT = (170, 185, 180)
BAND_COLORS = [(235, 40, 30), (250, 200, 20), (40, 200, 70), (30, 30, 30)]
BODY_COLOR = (120, 40, 25)
FOOT_COLOR = (60, 60, 60)


@dataclass
class Camera:
    rect: pygame.Rect
    center: tuple[float, float]  # ワールド座標 [m]
    scale: float  # px/m

    def w2s(self, x: float, y: float) -> tuple[float, float]:
        return (self.rect.centerx + (x - self.center[0]) * self.scale,
                self.rect.centery - (y - self.center[1]) * self.scale)

    def s2w(self, sx: float, sy: float) -> tuple[float, float]:
        return (self.center[0] + (sx - self.rect.centerx) / self.scale,
                self.center[1] - (sy - self.rect.centery) / self.scale)


def vertical_gradient(size: tuple[int, int], top, bottom) -> pygame.Surface:
    w, h = size
    surf = pygame.Surface((max(w, 1), max(h, 1)))
    for y in range(h):
        s = y / max(h - 1, 1)
        c = tuple(int(top[i] + (bottom[i] - top[i]) * s) for i in range(3))
        pygame.draw.line(surf, c, (0, y), (w, y))
    return surf


def text(surf: pygame.Surface, s: str, pos, size: int = 16, color=TEXT, anchor: str = "topleft", shadow: bool = True):
    key = (s, size, color)
    hit = _TEXT_CACHE.get(key)
    if hit is None:
        f = fonts.get(size)
        hit = (f.render(s, True, color), f.render(s, True, (0, 0, 0)))
        if len(_TEXT_CACHE) > 600:
            _TEXT_CACHE.clear()
        _TEXT_CACHE[key] = hit
    img, sh = hit
    r = img.get_rect(**{anchor: pos})
    if shadow:
        surf.blit(sh, r.move(1, 1))
    surf.blit(img, r)
    return r


_TEXT_CACHE: dict = {}


def sag_points(a, b, rest_length: float, n: int = 16, gravity_dir=(0.0, -1.0)) -> list[tuple[float, float]]:
    """たるんだ糸の形（放物線近似）。張っていれば直線。"""
    a = np.asarray(a, float)
    b = np.asarray(b, float)
    d = float(np.linalg.norm(b - a))
    if d < 1e-9:
        return [tuple(a), tuple(b)]
    extra = max(rest_length - d, 0.0)
    sag = math.sqrt(max(3.0 * d * extra / 8.0, 0.0))  # 放物線の弧長近似 L ≈ d + 8 s^2 / (3 d)
    g = np.asarray(gravity_dir, float)
    pts = []
    for i in range(n + 1):
        s = i / n
        p = a + (b - a) * s + g * sag * 4.0 * s * (1.0 - s)
        pts.append((float(p[0]), float(p[1])))
    return pts


def main_line_points(rod_tip, attach, rest_length: float, n: int = 48) -> list[tuple[float, float]]:
    """道糸（竿先→上側のウキゴム）の見た目の形。

    物理では道糸は質量のない張力要素（たるみ中は張力ゼロ）なので、形は描画で決める。
    空中はたるみの放物線、水面より下へ垂れる分は水面で支えられて水面に乗り、
    ウキの近くで水中のウキゴムへ向かって入る（張ったときの直線に沿う）。
    """
    pts = sag_points(rod_tip, attach, rest_length, n=n)
    a = np.asarray(attach, float)
    t = np.asarray(rod_tip, float)
    if a[1] >= 0.0 or t[1] <= 0.0:
        return pts
    # 張ったときの直線が水面を切る点 Q
    u = -a[1] / (t[1] - a[1])
    qx = a[0] + (t[0] - a[0]) * u
    out = []
    for x, y in pts:
        if (x - qx) * (a[0] - qx) > 0.0:  # Q よりウキ側: 水中へ入る直線
            w = (x - qx) / (a[0] - qx) if abs(a[0] - qx) > 1e-9 else 1.0
            y_floor = a[1] * w
        else:
            y_floor = 0.0
        out.append((x, max(y, y_floor)))
    return out


class FloatProfile:
    """ウキの形状（下端からの距離 s に対する半径と色）。"""

    def __init__(self, float_params):
        self.p = float_params
        self.segs = []
        s0 = 0.0
        for seg in float_params.segments:
            self.segs.append((s0, s0 + seg.length, seg))
            s0 += seg.length
        self.total = s0
        top = [x for x in self.segs if x[2].name == float_params.top_segment]
        self.top_start = top[0][0] if top else self.total
        self.mark = float_params.mark_spacing

    def radius(self, s: float) -> float:
        for a, b, seg in self.segs:
            if a <= s <= b:
                u = (s - a) / max(b - a, 1e-9)
                return seg.r_bottom + (seg.r_top - seg.r_bottom) * u
        return 0.0

    def color(self, s: float):
        if s >= self.top_start:
            k = int((s - self.top_start) / self.mark)
            # 上から 2 本は黒っぽい「先端」、それ以外は 3 色の繰り返し
            n_top = int(round((self.total - self.top_start) / self.mark))
            if k >= n_top - 1:
                return (240, 240, 235)
            return BAND_COLORS[k % 3]
        for a, b, seg in self.segs:
            if a <= s <= b:
                return FOOT_COLOR if seg.name.startswith("foot") else BODY_COLOR
        return BODY_COLOR


# ----------------------------------------------------------------------
# プレイヤー視点
# ----------------------------------------------------------------------
class FloatView:
    SCALE = 4800.0  # px/m
    WIDTH_EXAGGERATION = 1.0  # 横方向の誇張なし（実物の太さ）

    def __init__(self, rect: pygame.Rect, profile: FloatProfile):
        self.profile = profile
        self.ripples: list[list[float]] = []  # [x, t0, strength]
        self._last_top = None
        self._last_t = None
        self._last_ripple_t = -1.0
        self.cam_x = None
        self._layer = None
        self._rip = None
        self.set_rect(rect)

    def set_rect(self, rect: pygame.Rect) -> None:
        self.rect = rect
        self.bg = vertical_gradient(rect.size, SKY_TOP, SKY_BOTTOM)
        # 遠景の水面のきらめき（固定の横縞）
        rng = np.random.default_rng(7)
        for _ in range(140):
            y = int(rng.uniform(0, rect.h))
            x = int(rng.uniform(0, rect.w))
            ln = int(rng.uniform(10, 80) * (0.3 + y / rect.h))
            a = int(rng.uniform(8, 28))
            c = tuple(min(255, v + a) for v in SKY_BOTTOM)
            pygame.draw.line(self.bg, c, (x, y), (x + ln, y))
        self.waterline_y = rect.top + int(rect.h * 0.78)

    def reset(self) -> None:
        self.ripples.clear()
        self._last_top = None
        self.cam_x = None

    def _cam(self, snap: Snapshot) -> Camera:
        fx = snap.float_top[0]
        if self.cam_x is None:
            self.cam_x = fx
        # ウキが大きく動いたときだけ遅れてついていき、画面の外には出さない
        if abs(fx - self.cam_x) > 0.02:
            self.cam_x += (fx - self.cam_x) * 0.1
        half = 0.38 * self.rect.w / self.SCALE
        self.cam_x = min(max(self.cam_x, fx - half), fx + half)
        cy = (self.waterline_y - self.rect.centery) / self.SCALE
        return Camera(self.rect, (self.cam_x, cy), self.SCALE)

    def _update_ripples(self, snap: Snapshot) -> None:
        top = snap.float_top
        if self._last_top is not None and snap.t > self._last_t:
            vy = (top[1] - self._last_top[1]) / (snap.t - self._last_t)
            if abs(vy) > 0.012 and snap.t - self._last_ripple_t > 0.12 and snap.float_bottom[1] < 0 < top[1]:
                self.ripples.append([top[0], snap.t, min(abs(vy) / 0.08, 1.0)])
                self._last_ripple_t = snap.t
        self._last_top, self._last_t = top, snap.t
        self.ripples = [r for r in self.ripples if snap.t - r[1] < 2.0 and snap.t >= r[1]]

    def draw(self, surf: pygame.Surface, snap: Snapshot, line_len: float | None = None) -> None:
        self._update_ripples(snap)
        cam = self._cam(snap)
        surf.set_clip(self.rect)
        surf.blit(self.bg, self.rect)
        wl = self.waterline_y

        # ウキ本体（水面より上だけ）を一時面に描く
        if self._layer is None or self._layer.get_size() != self.rect.size:
            self._layer = pygame.Surface(self.rect.size, pygame.SRCALPHA)
            self._rip = pygame.Surface(self.rect.size, pygame.SRCALPHA)
        layer = self._layer
        layer.fill((0, 0, 0, 0))
        off = (-self.rect.left, -self.rect.top)
        bot = np.array(snap.float_bottom)
        topp = np.array(snap.float_top)
        axis = topp - bot
        L = float(np.linalg.norm(axis))
        if L > 1e-6:
            axis /= L
            nrm = np.array([-axis[1], axis[0]])
            # 形状・色が変わる位置で区切って台形を描く（区間内は半径が線形・色が一定）
            brk = {0.0, L}
            for a, b, _ in self.profile.segs:
                brk.update((a, b))
            k = self.profile.top_start
            while k < L:
                brk.add(k)
                k += self.profile.mark
            if axis[1] > 1e-9 and bot[1] < 0.0 < topp[1]:
                brk.add(-bot[1] / axis[1])
            pts_s = sorted(x for x in brk if 0.0 <= x <= L)
            xs: list[float] = []
            ys: list[float] = []
            for s0, s1 in zip(pts_s[:-1], pts_s[1:]):
                if s1 - s0 < 1e-6:
                    continue
                p0 = bot + axis * s0
                p1 = bot + axis * s1
                if 0.5 * (p0[1] + p1[1]) <= 0.0:
                    continue
                ex = self.WIDTH_EXAGGERATION
                r0 = self.profile.radius(s0 + 1e-7) * ex
                r1 = self.profile.radius(s1 - 1e-7) * ex
                c = self.profile.color(0.5 * (s0 + s1))
                pts = [cam.w2s(*(p0 + nrm * r0)), cam.w2s(*(p1 + nrm * r1)), cam.w2s(*(p1 - nrm * r1)), cam.w2s(*(p0 - nrm * r0))]
                pts = [(x + off[0], y + off[1]) for x, y in pts]
                pygame.draw.polygon(layer, c, pts)
                if s0 >= self.profile.top_start - 1e-9:
                    pygame.draw.line(layer, (25, 25, 25), pts[0], pts[3], 1)
                xs.extend(x for x, _ in pts)
                ys.extend(y for _, y in pts)
            # 立体感のハイライト
            hl0 = topp - axis * min(L, 0.2)
            if topp[1] > 0:
                if hl0[1] < 0:
                    u = -hl0[1] / max(topp[1] - hl0[1], 1e-12)
                    hl0 = hl0 + (topp - hl0) * u
                a = cam.w2s(*(hl0 + nrm * 0.0003))
                b = cam.w2s(*(topp + nrm * 0.0003 - axis * 0.001))
                pygame.draw.line(layer, (255, 255, 255, 90), (a[0] + off[0], a[1] + off[1]), (b[0] + off[0], b[1] + off[1]), 1)

        # 映り込み（上下反転・減光・少し縮める）
        if L > 1e-6 and xs:
            bbox = pygame.Rect(int(min(xs)) - 2, int(min(ys)) - 2, int(max(xs) - min(xs)) + 4, int(max(ys) - min(ys)) + 4)
            bbox = bbox.clip(pygame.Rect(0, 0, *self.rect.size))
        else:
            bbox = pygame.Rect(0, 0, 0, 0)
        above_h = wl - self.rect.top
        if bbox.w > 0 and bbox.top < above_h:
            bx = max(bbox.left - 8, 0)
            bw = min(bbox.w + 16, self.rect.w - bx)
            src = pygame.Rect(bx, bbox.top, bw, above_h - bbox.top)
            refl = pygame.transform.flip(layer.subsurface(src), False, True)
            refl_h = int(refl.get_height() * 0.8)
            if refl_h > 0:
                refl = pygame.transform.smoothscale(refl, (bw, refl_h))
                refl.fill((255, 255, 255, 70), special_flags=pygame.BLEND_RGBA_MULT)
                # 波で揺れる映り込み
                t = snap.t
                for row in range(0, refl_h, 3):
                    dx = int(2.0 * math.sin(row * 0.15 + t * 3.0) * (row / max(refl_h, 1)) * 3)
                    surf.blit(refl, (self.rect.left + bx + dx, wl + row), pygame.Rect(0, row, bw, 3))

        # 波紋（つぶれた楕円）
        rip = self._rip
        rip.fill((0, 0, 0, 0))
        for x, t0, k in self.ripples:
            age = snap.t - t0
            rad = (0.004 + 0.06 * age) * self.SCALE
            alpha = int(150 * k * max(0.0, 1.0 - age / 2.0))
            if alpha <= 2:
                continue
            cx, _ = cam.w2s(x, 0.0)
            rr = pygame.Rect(0, 0, int(2 * rad), max(int(2 * rad * 0.16), 2))
            rr.center = (int(cx + off[0]), int(wl + off[1]))
            pygame.draw.ellipse(rip, (210, 230, 225, alpha), rr, 1)
        surf.blit(rip, self.rect)

        # 水面のライン（メニスカス）
        if L > 1e-6 and topp[1] > 0.0 and bot[1] < 0.0:
            u = -bot[1] / (topp[1] - bot[1])
            wp = bot + (topp - bot) * u
            cx, cy = cam.w2s(*wp)
            pygame.draw.ellipse(surf, (200, 220, 215), pygame.Rect(int(cx - 9), int(cy - 2), 18, 4), 1)
        surf.blit(layer, self.rect)
        if line_len is not None:
            # 道糸: 足のウキゴムから水中を通って竿先へ。見えるのは水面より上の部分だけ
            pts = main_line_points(snap.rod_tip, snap.float_line_point, line_len, n=120)
            seg = []
            for p in pts:
                if p[1] > 0.0:
                    seg.append(cam.w2s(*p))
                elif len(seg) >= 2:
                    pygame.draw.aalines(surf, (190, 200, 195), False, seg)
                    seg = []
                else:
                    seg = []
            if len(seg) >= 2:
                pygame.draw.aalines(surf, (190, 200, 195), False, seg)
        surf.set_clip(None)


# ----------------------------------------------------------------------
# 全体の側面図
# ----------------------------------------------------------------------
class OverviewView:
    def __init__(self, rect: pygame.Rect):
        self.rect = rect
        self.frame = None

    def reset(self) -> None:
        self.frame = None

    def _cam(self, snap: Snapshot) -> Camera:
        if self.frame is None:
            x0, x1 = -0.4, snap.float_top[0] + 0.9
            y0, y1 = min(snap.baits[1].pos[1], snap.sinker[1]) - 0.4, 2.7
            sc = min((self.rect.w - 16) / (x1 - x0), (self.rect.h - 16) / (y1 - y0))
            self.frame = ((0.5 * (x0 + x1), 0.5 * (y0 + y1)), sc)
        c, sc = self.frame
        return Camera(self.rect, c, sc)

    def draw(self, surf: pygame.Surface, snap: Snapshot, world, show_fish: bool = True) -> None:
        cam = self._cam(snap)
        surf.set_clip(self.rect)
        surf.fill((18, 26, 30), self.rect)
        wy = int(cam.w2s(0, 0)[1])
        pygame.draw.rect(surf, (16, 44, 52), pygame.Rect(self.rect.left, wy, self.rect.w, self.rect.bottom - wy))
        pygame.draw.line(surf, (90, 140, 140), (self.rect.left, wy), (self.rect.right, wy))
        # 竿（手元→ヒンジ→竿先）
        piv, hin, tip = cam.w2s(*snap.rod_pivot), cam.w2s(*snap.rod_hinge), cam.w2s(*snap.rod_tip)
        pygame.draw.line(surf, (190, 150, 90), piv, hin, 3)
        pygame.draw.line(surf, (210, 180, 120), hin, tip, 2)
        pygame.draw.circle(surf, (230, 200, 150), (int(piv[0]), int(piv[1])), 4)
        # 道糸
        pts = main_line_points(snap.rod_tip, snap.float_line_point, world.main_line.rest_length)
        pygame.draw.lines(surf, LINE_COLOR, False, [cam.w2s(*p) for p in pts], 1)
        pygame.draw.line(surf, LINE_COLOR, cam.w2s(*snap.float_bottom), cam.w2s(*snap.sinker), 1)
        # ウキ
        pygame.draw.line(surf, (240, 90, 60), cam.w2s(*snap.float_bottom), cam.w2s(*snap.float_top), 3)
        # オモリ・ハリス・エサ
        sk = cam.w2s(*snap.sinker)
        for b in snap.baits:
            if world.harisu[b.name].broken:
                continue
            pygame.draw.line(surf, TIPPET_COLOR, sk, cam.w2s(*b.pos), 1)
            pygame.draw.circle(surf, (230, 200, 120), [int(v) for v in cam.w2s(*b.pos)], 3 if b.bait_diameter > 0 else 1)
        pygame.draw.circle(surf, (120, 120, 130), (int(sk[0]), int(sk[1])), 3)
        for f in (snap.fish if show_fish else []):
            fx, fy = cam.w2s(*f.pos)
            e = np.array([math.cos(f.psi), math.sin(f.psi)])
            tail = cam.w2s(*(np.array(f.pos) - e * 0.17))
            head = cam.w2s(*(np.array(f.pos) + e * 0.17))
            pygame.draw.line(surf, (150, 160, 150), tail, head, 4)
        text(surf, "全体図", (self.rect.left + 8, self.rect.top + 6), 13, SUBTEXT)
        surf.set_clip(None)


# ----------------------------------------------------------------------
# 水中ビュー
# ----------------------------------------------------------------------
STATE_COLOR = {
    "回遊": (150, 170, 160), "接近": (170, 190, 150), "品定め": (210, 200, 120), "吸い込み": (240, 150, 70),
    "保持": (250, 90, 60), "吐き出し": (180, 120, 200), "離脱": (140, 150, 170), "逃走": (120, 130, 200),
}

PHASE_TEXT = {"inserted": "口内", "contact": "接触", "cutting": "刺入中", "embedded": "貫通"}


def _fish_outline(length: float, depth: float) -> list[tuple[float, float]]:
    """ヘラブナ風の体側シルエット（体軸座標、頭が +x）。"""
    pts = []
    n = 24
    for i in range(n + 1):
        u = i / n  # 0: 吻端 → 1: 尾柄
        x = 0.5 * length - u * 0.82 * length
        h = depth * 0.5 * (math.sin(math.pi * min(u / 0.85, 1.0)) ** 0.7) * (1.0 - 0.15 * u)
        h = max(h, depth * 0.06)
        pts.append((x, h))
    lower = [(x, -h * 0.92) for x, h in reversed(pts)]
    return pts + lower


def _tail(length: float, depth: float) -> list[tuple[float, float]]:
    x0 = -0.32 * length
    return [(x0, depth * 0.05), (-0.5 * length, depth * 0.32), (-0.44 * length, 0.0), (-0.5 * length, -depth * 0.3), (x0, -depth * 0.05)]


class UnderwaterView:
    SCALE = 470.0
    INSET_SCALE = 5000.0

    def __init__(self, rect: pygame.Rect, params):
        self.params = params
        self._scent = None
        self.set_rect(rect)
        self.center = None
        self.outline = _fish_outline(params.fish.length, params.fish.body_depth)
        self.tail = _tail(params.fish.length, params.fish.body_depth)

    def set_rect(self, rect: pygame.Rect) -> None:
        self.rect = rect
        self.bg = vertical_gradient(rect.size, WATER_TOP, WATER_DEEP)
        self.inset = pygame.Rect(rect.right - 230, rect.bottom - 230, 220, 220)

    def reset(self) -> None:
        self.center = None

    def _cam(self, snap: Snapshot) -> Camera:
        target = (snap.sinker[0] + 0.2, snap.sinker[1] - 0.42)
        if self.center is None:
            self.center = target
        else:
            self.center = (self.center[0] + (target[0] - self.center[0]) * 0.02,
                           self.center[1] + (target[1] - self.center[1]) * 0.02)
        return Camera(self.rect, self.center, self.SCALE)

    def _draw_fish(self, surf, cam: Camera, f, width_scale: float = 1.0):
        e = np.array([math.cos(f.psi), math.sin(f.psi)])
        n = np.array([-e[1], e[0]])
        base = np.array(f.pos)
        col = STATE_COLOR.get(f.state, (160, 170, 160))
        body = [cam.w2s(*(base + e * x + n * y)) for x, y in self.outline]
        tail = [cam.w2s(*(base + e * x + n * y)) for x, y in self.tail]
        pygame.draw.polygon(surf, (88, 96, 84), tail)
        pygame.draw.polygon(surf, (128, 138, 120), body)
        # 背側を少し暗く
        dorsal = [cam.w2s(*(base + e * x + n * y)) for x, y in self.outline[: len(self.outline) // 2]]
        dorsal += [cam.w2s(*(base + e * x + n * (y * 0.35))) for x, y in reversed(self.outline[: len(self.outline) // 2])]
        pygame.draw.polygon(surf, (98, 108, 92), dorsal)
        pygame.draw.polygon(surf, col, body, 2)
        # 目
        eye = cam.w2s(*(base + e * (0.36 * self.params.fish.length) + n * 0.012))
        pygame.draw.circle(surf, (20, 20, 20), (int(eye[0]), int(eye[1])), max(2, int(0.006 * cam.scale)))
        # 口（開きを誇張して表示）
        m = np.array(f.mouth)
        g = f.gape * 0.5 * (3.0 if cam.scale < 1000 else 1.0)
        a = cam.w2s(*(m + n * g))
        b = cam.w2s(*(m - n * g))
        back = cam.w2s(*(m - e * 0.004 * (3.0 if cam.scale < 1000 else 1.0)))
        pygame.draw.line(surf, (255, 220, 200), back, a, 2)
        pygame.draw.line(surf, (255, 220, 200), back, b, 2)
        if f.flow_speed > 0.01:  # 吸い込み流
            p0 = cam.w2s(*(m + e * 0.03))
            pygame.draw.line(surf, (140, 220, 255), p0, cam.w2s(*m), 1)

    def _draw_tackle(self, surf, cam: Camera, snap: Snapshot, world, bait_scale: float):
        sk = np.array(snap.sinker)
        fb = np.array(snap.float_bottom)
        pygame.draw.line(surf, LINE_COLOR, cam.w2s(*fb), cam.w2s(*sk), 1)
        # 道糸（竿側）は上側のウキゴムから
        pts = main_line_points(snap.rod_tip, snap.float_line_point, world.main_line.rest_length, n=80)
        pygame.draw.lines(surf, LINE_COLOR, False, [cam.w2s(*p) for p in pts], 1)
        pygame.draw.line(surf, (240, 90, 60), cam.w2s(*fb), cam.w2s(*snap.float_top), 2)
        for b in snap.baits:
            if world.harisu[b.name].broken:
                continue
            rest = world.harisu[b.name].rest_length
            pts = sag_points(sk, b.pos, rest, gravity_dir=(0.6, -0.8))
            pygame.draw.lines(surf, TIPPET_COLOR, False, [cam.w2s(*p) for p in pts], 1)
            bp = cam.w2s(*b.pos)
            # ハリ（小さなフック形）
            hk = max(2, int(world.params.hook.gap * cam.scale * 0.5 * bait_scale))
            pygame.draw.arc(surf, (200, 200, 210), pygame.Rect(int(bp[0] - hk), int(bp[1] - hk), 2 * hk, 2 * hk), math.pi, 2 * math.pi, 1)
            if b.bait_diameter > 0 and b.state in ("free", "in_mouth"):
                r = max(2, int(0.5 * b.bait_diameter * cam.scale * bait_scale))
                pygame.draw.circle(surf, (232, 205, 140), (int(bp[0]), int(bp[1])), r)
                pygame.draw.circle(surf, (255, 235, 180), (int(bp[0] - r * 0.3), int(bp[1] - r * 0.3)), max(1, r // 3))
        r_s = max(3, int(0.004 * cam.scale))
        pygame.draw.circle(surf, (110, 110, 120), [int(v) for v in cam.w2s(*sk)], r_s)

    def draw(self, surf: pygame.Surface, snap: Snapshot, world) -> None:
        cam = self._cam(snap)
        surf.set_clip(self.rect)
        surf.blit(self.bg, self.rect)
        wy = cam.w2s(0, 0)[1]
        if wy > self.rect.top:
            pygame.draw.rect(surf, (40, 60, 70), pygame.Rect(self.rect.left, self.rect.top, self.rect.w, int(wy - self.rect.top)))
        # 匂いの場（薄く）
        lower = snap.baits[1]
        c0 = world.scent_at(np.array(lower.pos) + np.array([0.05, 0.0]))
        if c0 > 0:
            if self._scent is None:
                self._scent = []
                for rr in (0.05, 0.1, 0.2, 0.35):
                    r = int(rr * cam.scale)
                    sf = pygame.Surface((2 * r, 2 * r), pygame.SRCALPHA)
                    pygame.draw.circle(sf, (220, 200, 120, 10), (r, r), r)
                    self._scent.append((r, sf))
            bp = cam.w2s(*lower.pos)
            for r, sf in self._scent:
                surf.blit(sf, (bp[0] - r, bp[1] - r))
        self._draw_tackle(surf, cam, snap, world, 3.0)
        for f in snap.fish:
            self._draw_fish(surf, cam, f)
            hx, hy = cam.w2s(*(np.array(f.pos) + np.array([0, self.params.fish.body_depth * 0.7])))
            text(surf, f.state, (hx, hy), 14, STATE_COLOR.get(f.state, TEXT), anchor="midbottom")

        # 口元の拡大図
        target = np.array(lower.pos)
        isc = self.INSET_SCALE
        if snap.fish:
            mouth = np.array(snap.fish[0].mouth)
            dist = math.hypot(*(mouth - target))
            if dist < 0.15:  # 魚が近いときは口とエサの両方が入るように
                target = 0.5 * (target + mouth)
                isc = min(self.INSET_SCALE, max(1200.0, 0.75 * self.inset.w / max(dist, 1e-6)))
        icam = Camera(self.inset, tuple(target), isc)
        surf.set_clip(self.inset)
        surf.fill((20, 44, 50), self.inset)
        self._draw_tackle(surf, icam, snap, world, 1.0)
        for f in snap.fish:
            self._draw_fish(surf, icam, f)
        surf.set_clip(self.rect)
        pygame.draw.rect(surf, (150, 180, 180), self.inset, 1)
        text(surf, "口元 拡大", (self.inset.left + 6, self.inset.top + 4), 12, SUBTEXT)

        # 物理状態の文字表示
        x0, y0 = self.rect.left + 10, self.rect.top + 8
        text(surf, "水中ビュー（Tab で隠すと本番）", (x0, y0), 15, SUBTEXT)
        y = y0 + 24
        lines = [f"なじみ: ウキのトップ {snap.float_exposure_marks:.1f} 目盛り出し",
                 f"道糸張力 {snap.main_line_tension:.3f} N"]
        for b in snap.baits:
            label = "上バリ" if b.name == "upper" else "下バリ"
            st = {"free": "", "in_mouth": "口の中", "hooked": "掛かり", "foul": "スレ", "detached": "切れ"}.get(b.state, b.state)
            ph = f" {PHASE_TEXT.get(b.hook_phase, b.hook_phase)}" if b.hook_phase else ""
            esa = f"エサ {b.bait_diameter * 1000:.1f} mm" if b.bait_diameter > 0 else "エサなし"
            lines.append(f"{label}: {esa}  ハリス {b.tension:.3f} N  {st}{ph}")
        for f in snap.fish:
            lines.append(f"魚: {f.state}  口 {f.gape * 1000:.1f} mm  吸込流 {f.flow_speed:+.2f} m/s")
        for ln in lines:
            text(surf, ln, (x0, y), 13, TEXT)
            y += 18
        surf.set_clip(None)
