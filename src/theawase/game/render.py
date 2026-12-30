"""描画（pygame-ce）。物理状態は読むだけで書き換えない。

ビュー:
    FloatView       プレイヤーの視点。水面から出たウキのトップと、その映り込み・波紋。
    OverviewView    竿・道糸・ウキ・オモリ・エサの全体を釣り人の後ろ上から見た透視図（小さく）。
    UnderwaterView  水中の断面（魚・エサ・ハリス）。口元の拡大図つき。隠すと「本番」。
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import pygame

from theawase.core.world import Snapshot
from theawase.game import fonts
from theawase.game.camera3d import PerspectiveCamera, follow_x, yaw_text
from theawase.game.fishart import make_artist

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


def line_points_of(snap, rest_length: float, n: int = 48) -> list[tuple[float, float]]:
    """道糸の描画点。物理の質点列があればそれを、なければ見た目の形（main_line_points）を使う。"""
    pts = getattr(snap, "main_line_points", ())
    if pts:
        return [tuple(p) for p in pts]
    return main_line_points(snap.rod_tip, snap.float_line_point, rest_length, n=n)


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
    SCALE = 3600.0  # px/m（1 目盛り 10 mm = 36 px）
    WIDTH_EXAGGERATION = 1.0  # 横方向の誇張なし（実物の太さ）
    WATERLINE_REST = 0.80  # 水面の画面内高さ（上からの割合）。ふだんはここ（トップ 12 目盛りまで動かさずに入る）
    WATERLINE_LOW = 0.985  # 食い上げでトップが高く出たときは、ここまで水面を下げてトップの先を入れる
    WATERLINE_HIGH = 0.55  # 消し込みでトップが沈んだときは、ここまで水面を上げて水中のウキを見せる
    HEADROOM = 30  # トップの先の上の余白 px
    GHOST_DEPTH = 0.05  # 水中のウキが見えなくなっていく深さの尺度 m（透明度の e 倍減衰）

    def __init__(self, rect: pygame.Rect, profile: FloatProfile):
        self.profile = profile
        self.ripples: list[list[float]] = []  # [x, t0, strength]
        self._last_top = None
        self._last_t = None
        self._last_ripple_t = -1.0
        self.cam_x = None
        self._cam_t = None
        self.show = None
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
        self.waterline_y = rect.top + int(rect.h * self.WATERLINE_REST)
        self._wl = float(self.waterline_y)

    def reset(self) -> None:
        self.ripples.clear()
        self._last_top = None
        self.cam_x = None
        self._cam_t = None
        self.show = None

    def celebrate(self, show: "CatchShow", x: float) -> None:
        """口掛かりの演出を始める（掛かった位置に大きな波紋）。"""
        self.show = show
        for k in range(3):
            self.ripples.append([x, show.t0 + 0.12 * k, 1.0])

    def _cam(self, snap: Snapshot) -> Camera:
        if self.show is not None and self.cam_x is not None:
            # 取り込みの演出中は視点を動かさない。魚が走る間は水面を上げて水中のウキを見せ、魚が浮く前に戻す
            frac = 0.6 if snap.t - self.show.t0 < self.show.T_SURFACE - self.show.T_FLOAT_UP else self.WATERLINE_REST
            self._wl += (self.rect.top + self.rect.h * frac - self._wl) * 0.1
            self.waterline_y = int(round(self._wl))
            cy = (self.waterline_y - self.rect.centery) / self.SCALE
            return Camera(self.rect, (self.cam_x, cy), self.SCALE)
        fx = snap.float_top[0]
        if self.cam_x is None:
            self.cam_x = fx
        # ウキが大きく動いたときだけ、はみ出した分を時間でなめらかに詰め（跳ばない）、画面の外には出さない
        dt_cam = 0.0 if self._cam_t is None else max(snap.t - self._cam_t, 0.0)
        self._cam_t = snap.t
        self.cam_x = follow_x(self.cam_x, fx, dt_cam)
        half = 0.38 * self.rect.w / self.SCALE
        self.cam_x = min(max(self.cam_x, fx - half), fx + half)
        # 食い上げ・エサ落ちでトップが高く出たら水面を下げ、消し込みで沈んだら水面を上げて水中のウキを見せる。
        # ふだんの範囲（トップ 12 目盛りまで）では水面は動かさない
        h = self.rect.h
        top_y = snap.float_top[1]
        target = self.rect.top + h * self.WATERLINE_REST
        if top_y > 0.0:
            target = max(target, self.rect.top + top_y * self.SCALE + self.HEADROOM)
        else:
            target = min(target, self.rect.bottom - min(-top_y + 0.035, 0.10) * self.SCALE)
        target = min(max(target, self.rect.top + h * self.WATERLINE_HIGH), self.rect.top + h * self.WATERLINE_LOW)
        # 見切れそうなときは速く、戻るときはゆっくり
        rate = 0.25 if (target - self._wl) * (self._wl - (self.rect.top + h * self.WATERLINE_REST)) >= 0 else 0.05
        self._wl += (target - self._wl) * rate
        self.waterline_y = int(round(self._wl))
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

    def _draw_ghost(self, surf, cam: Camera, segs, nrm, top_y: float) -> None:
        """水面下のウキ（トップと胴）を、水の色に寄せて深さとともに薄く・ぼかして描く。"""
        if not segs:
            return
        fade = min(max((0.01 - top_y) / 0.01, 0.0), 1.0)  # トップの先が水面を割ったら現れる
        polys = []
        xs, ys = [], []
        for s0, s1, p0, p1 in segs:
            d = -0.5 * (p0[1] + p1[1])
            a = 235.0 * fade * math.exp(-d / self.GHOST_DEPTH)
            if a < 4:
                continue
            r0 = self.profile.radius(s0 + 1e-7) * 2.2  # 屈折とぼけで少し太く見える
            r1 = self.profile.radius(s1 - 1e-7) * 2.2
            c = self.profile.color(0.5 * (s0 + s1))
            c = tuple(int(0.45 * v + 0.55 * w) for v, w in zip(c, (70, 110, 105)))
            pts = [cam.w2s(*(p0 + nrm * r0)), cam.w2s(*(p1 + nrm * r1)), cam.w2s(*(p1 - nrm * r1)), cam.w2s(*(p0 - nrm * r0))]
            polys.append((pts, (*c, int(a))))
            xs += [x for x, _ in pts]
            ys += [y for _, y in pts]
        if not polys:
            return
        box = pygame.Rect(int(min(xs)) - 12, int(min(ys)) - 12, int(max(xs) - min(xs)) + 24, int(max(ys) - min(ys)) + 24)
        box = box.clip(self.rect)
        if box.w <= 0 or box.h <= 0:
            return
        g = pygame.Surface(box.size, pygame.SRCALPHA)
        for pts, col in polys:
            pygame.draw.polygon(g, col, [(x - box.left, y - box.top) for x, y in pts])
        # ぼかし（縮小して戻す）と、水面のゆらぎによる横の揺れ
        k = 2
        small = pygame.transform.smoothscale(g, (max(1, box.w // k), max(1, box.h // k)))
        g = pygame.transform.smoothscale(small, box.size)
        t = self._last_t or 0.0
        for row in range(0, box.h, 4):
            dx = int(round(1.5 * math.sin(row * 0.09 + t * 2.4)))
            surf.blit(g, (box.left + dx, box.top + row), pygame.Rect(0, row, box.w, 4))

    def draw(self, surf: pygame.Surface, snap: Snapshot, line_len: float | None = None) -> None:
        if self.show is not None:
            # 取り込み中のウキは演出が動かす（魚に引かれて水中を走り、魚が浮くと道糸に引かれて水面から抜ける）
            snap = self.show.float_snapshot(snap, self)
            line_len = None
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
        ghost_segs = []
        nrm = np.array([-1.0, 0.0])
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
            ghost_segs: list = []
            xs: list[float] = []
            ys: list[float] = []
            for s0, s1 in zip(pts_s[:-1], pts_s[1:]):
                if s1 - s0 < 1e-6:
                    continue
                p0 = bot + axis * s0
                p1 = bot + axis * s1
                if 0.5 * (p0[1] + p1[1]) <= 0.0:
                    ghost_segs.append((s0, s1, p0, p1))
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

        # 消し込み: 沈んだウキが水中にうっすら見える（深いほど薄く・ぼやける）
        if L > 1e-6 and topp[1] < 0.01:
            self._draw_ghost(surf, cam, ghost_segs, nrm, topp[1])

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
            pts = line_points_of(snap, line_len, n=120)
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
        if self.show is not None:
            self.show.draw(surf, self.rect, wl, snap.t, cam=cam)
        surf.set_clip(None)


# ----------------------------------------------------------------------
# 全体の側面図
# ----------------------------------------------------------------------
class OverviewView:
    """全体図: 釣り人の後ろ上から沖のウキを見た透視図（手前から奥）。竿を左右に振ると穂先が左右へ動いて見える。

    3D の座標（Snapshot の *3 項目, x 沖・y 上・z 釣り人から見て右）を camera3d で投影する。
    手元に近い竿の元は画面の下へはみ出す（釣り人の目に入る範囲）。
    """
    show_particles = False  # バラケ粒子を描くか（計算は描かなくても続く。game.yaml input.show_particles）

    EYE = (-2.0, 1.7, -0.3)  # カメラ位置 [m]（手元の後ろ上、わずかに左）
    TARGET_FRACTION = 0.75  # 注視点の沖への距離（ウキまでの距離に対する割合）
    TARGET_DEPTH = -0.35  # 注視点の高さ [m]
    FOCAL_PER_PX = 470.0 / 170.0  # 焦点距離 / パネルの高さ
    # 注視点を置く画面の横位置（パネル幅に対する割合）。右側には結果の表示が出るので、仕掛けは左寄りに描き、
    # 竿を右へ振っても穂先と道糸が結果の表示に隠れないようにする
    SCREEN_X = 0.3

    def __init__(self, rect: pygame.Rect):
        self.rect = rect
        self.cam = None

    def reset(self) -> None:
        self.cam = None

    def _cam(self, snap: Snapshot) -> PerspectiveCamera:
        if self.cam is None:
            fx = snap.float_top3[0] if snap.float_top3 else snap.float_top[0]
            target = np.array([self.TARGET_FRACTION * fx, self.TARGET_DEPTH, 0.0])
            self.cam = PerspectiveCamera(np.array(self.EYE), target, self.FOCAL_PER_PX * self.rect.h,
                                         (self.rect.left + self.SCREEN_X * self.rect.w, self.rect.top + 0.5 * self.rect.h))
        return self.cam

    @staticmethod
    def _p3(snap_val3, snap_val2):
        return snap_val3 if snap_val3 else (snap_val2[0], snap_val2[1], 0.0)

    def draw(self, surf: pygame.Surface, snap: Snapshot, world, show_fish: bool = True) -> None:
        cam = self._cam(snap)
        r = self.rect
        surf.set_clip(r)
        surf.fill((18, 26, 30), r)
        # 水面（y = 0）: 地平線から下を水の色に。手前ほど明るい横縞と、沖へ延びる縦線で奥行きを見せる
        hy = int(max(min(cam.horizon_y(), r.bottom), r.top))
        pygame.draw.rect(surf, (16, 44, 52), pygame.Rect(r.left, hy, r.w, r.bottom - hy))
        for xg in (1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 10.0, 12.0):
            pts = cam.project_many([(xg, 0.0, z) for z in (-4.0, 4.0)])
            if len(pts) == 2:
                pygame.draw.line(surf, (28, 62, 70), pts[0], pts[1], 1)
        for zg in (-2.0, -1.0, 0.0, 1.0, 2.0):
            pts = cam.project_many([(x, 0.0, zg) for x in (0.5, 14.0)])
            if len(pts) == 2:
                pygame.draw.line(surf, (28, 62, 70), pts[0], pts[1], 1)
        # 水中（下から順に）: バラケ粒子・魚・ハリス・エサ・オモリ
        for x, y in (snap.particles if self.show_particles else ()):
            q = cam.project((x, y, 0.0))
            if q is not None:
                surf.set_at((int(q[0]), int(q[1])), (170, 150, 105))
        for f in (snap.fish if show_fish else []):
            if not f.pos3:
                continue
            c = np.array(f.pos3)
            d = np.array(f.mouth3) - c if f.mouth3 else np.array([1.0, 0.0, 0.0])
            d = d / max(float(np.linalg.norm(d)), 1e-9)
            seg = cam.project_many([c - 0.17 * d, c + 0.17 * d])
            if len(seg) == 2:
                pygame.draw.line(surf, (120, 135, 125), seg[0], seg[1], 5)
                pygame.draw.circle(surf, (160, 175, 160), [int(v) for v in seg[1]], 3)
        sk3 = self._p3(snap.sinker3, snap.sinker)
        sk = cam.project(sk3)
        for b in snap.baits:
            if world.harisu[b.name].broken:
                continue
            bq = cam.project(self._p3(b.pos3, b.pos))
            if sk is not None and bq is not None:
                pygame.draw.line(surf, TIPPET_COLOR, sk, bq, 1)
            if bq is not None:
                pygame.draw.circle(surf, (230, 200, 120), [int(v) for v in bq], 3 if b.bait_diameter > 0 else 1)
        fb3 = self._p3(snap.float_bottom3, snap.float_bottom)
        ft3 = self._p3(snap.float_top3, snap.float_top)
        seg = cam.project_many([fb3, sk3])
        if len(seg) == 2:
            pygame.draw.line(surf, LINE_COLOR, seg[0], seg[1], 1)
        if sk is not None:
            pygame.draw.circle(surf, (120, 120, 130), [int(v) for v in sk], 3)
        # 道糸（竿先〜ウキ足）
        if snap.main_line_points3:
            pts = cam.project_many(snap.main_line_points3)
        else:
            pts = cam.project_many(line_points_of(snap, world.main_line.rest_length))
        if len(pts) >= 2:
            pygame.draw.lines(surf, LINE_COLOR, False, pts, 1)
        # ウキ
        seg = cam.project_many([fb3, ft3])
        if len(seg) == 2:
            pygame.draw.line(surf, (240, 90, 60), seg[0], seg[1], 3)
        # 竿（手元→ヒンジ→竿先）。手元は画面の下へはみ出してよい
        rod = cam.project_many([self._p3(snap.rod_pivot3, snap.rod_pivot), self._p3(snap.rod_hinge3, snap.rod_hinge),
                                self._p3(snap.rod_tip3, snap.rod_tip)])
        if len(rod) == 3:
            pygame.draw.line(surf, (190, 150, 90), rod[0], rod[1], 4)
            pygame.draw.line(surf, (210, 180, 120), rod[1], rod[2], 2)
        text(surf, "全体図（釣り人の目線）", (r.left + 8, r.top + 6), 13, SUBTEXT)
        text(surf, f"竿の向き {yaw_text(snap.rod_yaw)}", (r.left + 8, r.bottom - 6), 13, SUBTEXT, anchor="bottomleft")
        surf.set_clip(None)


# ----------------------------------------------------------------------
# 水中ビュー
# ----------------------------------------------------------------------
STATE_COLOR = {
    "回遊": (150, 170, 160), "接近": (170, 190, 150), "品定め": (210, 200, 120), "吸い込み": (240, 150, 70),
    "保持": (250, 90, 60), "吐き出し": (180, 120, 200), "離脱": (140, 150, 170), "逃走": (120, 130, 200),
    "掛かり（走る）": (255, 200, 90), "スレ掛かり（走る）": (200, 160, 120), "取り込み中": (255, 225, 120),
}

# 口内のハリの段階（core.hooking.HookPhase の値）。embedded は「ハリがエサの中にあり、エサごと口内」の意味
PHASE_TEXT = {"embedded": "エサごと口内", "sliding": "ハリが移動中", "deform": "ハリ先が接触",
              "cutting": "刺入中", "seated": "刺さった"}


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
    show_particles = False  # バラケ粒子を描くか（計算は描かなくても続く。game.yaml input.show_particles）
    SCALE = 470.0
    INSET_SCALE = 5000.0

    def __init__(self, rect: pygame.Rect, params):
        self.params = params
        self._scent = None
        self.set_rect(rect)
        self.center = None
        self.outline = _fish_outline(params.fish.length, params.fish.body_depth)
        self.tail = _tail(params.fish.length, params.fish.body_depth)
        self.artist = make_artist(params.fish.length, params.fish.body_depth)
        self.closeup_artist = make_artist(params.fish.length, params.fish.body_depth)
        self._gape_range = {"gape_rest": params.suction.gape_rest, "gape_max": params.suction.gape_max}
        self._last = {}

    def set_rect(self, rect: pygame.Rect) -> None:
        self.rect = rect
        self.bg = vertical_gradient(rect.size, WATER_TOP, WATER_DEEP)
        self.inset = pygame.Rect(rect.right - 262, rect.bottom - 262, 250, 250)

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

    def _draw_mouth(self, surf, cam: Camera, f) -> None:
        """口の開き（誇張）と吸い込み流の表示。"""
        e = np.array([math.cos(f.psi), math.sin(f.psi)])
        n = np.array([-e[1], e[0]])
        m = np.array(f.mouth)
        g = f.gape * 0.5 * 3.0
        a, b = cam.w2s(*(m + n * g)), cam.w2s(*(m - n * g))
        back = cam.w2s(*(m - e * 0.012))
        if f.gape > 0.0055:
            pygame.draw.polygon(surf, (40, 20, 20), [back, a, b])
        if f.flow_speed > 0.01:
            pygame.draw.line(surf, (140, 220, 255), cam.w2s(*(m + e * 0.03)), cam.w2s(*m), 1)

    def _draw_particles(self, surf, cam: Camera, snap: Snapshot, size: int) -> None:
        """バラケ粒子（代表粒子）。溶けて可溶分が減るほど薄くする。"""
        if not snap.particles or not self.show_particles:
            return
        for (x, y), c in zip(snap.particles, snap.particle_soluble):
            sx, sy = cam.w2s(x, y)
            if not self.rect.collidepoint(sx, sy) and not self.inset.collidepoint(sx, sy):
                continue
            k = 0.35 + 0.65 * float(c)
            col = (int(120 + 110 * k), int(110 + 90 * k), int(70 + 50 * k))
            if size <= 1:
                surf.set_at((int(sx), int(sy)), col)
            else:
                pygame.draw.circle(surf, col, (int(sx), int(sy)), size)

    def _draw_tackle(self, surf, cam: Camera, snap: Snapshot, world, bait_scale: float):
        sk = np.array(snap.sinker)
        fb = np.array(snap.float_bottom)
        pygame.draw.line(surf, LINE_COLOR, cam.w2s(*fb), cam.w2s(*sk), 1)
        # 道糸（竿側）は上側のウキゴムから
        pts = line_points_of(snap, world.main_line.rest_length, n=80)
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

    # ---- 口元の拡大図 ----
    def _inset_bg(self) -> pygame.Surface:
        if getattr(self, "_inset_cache", None) is None or self._inset_cache.get_size() != self.inset.size:
            w, h = self.inset.size
            bg = vertical_gradient((w, h), (34, 70, 74), (12, 30, 36))
            # 周辺を少し暗く（のぞき窓の感じ）
            vig = pygame.Surface((w, h), pygame.SRCALPHA)
            for k in range(14):
                a = int(9 * (k + 1))
                pygame.draw.rect(vig, (0, 0, 0, a), pygame.Rect(0, 0, w, h).inflate(-2 * (14 - k), -2 * (14 - k)), 1,
                                 border_radius=12)
            bg.blit(vig, (0, 0))
            self._inset_cache = bg
        return self._inset_cache

    def _bait_sprite(self, r: int) -> pygame.Surface:
        """練りエサの玉: 陰影と粒の質感（乱数は固定）。"""
        cache = self.__dict__.setdefault("_bait_cache", {})
        sp = cache.get(r)
        if sp is None:
            d = 2 * r + 2
            sp = pygame.Surface((d, d), pygame.SRCALPHA)
            c = (r + 1, r + 1)
            for k in range(r, 0, -1):  # 中心をずらした同心円で球の陰影
                u = k / r
                col = (int(150 + 85 * (1 - u) ** 0.7), int(122 + 80 * (1 - u) ** 0.7), int(76 + 60 * (1 - u) ** 0.7))
                off = (1 - u) * r * 0.35
                pygame.draw.circle(sp, col, (int(c[0] - off), int(c[1] - off)), k)
            rng = np.random.default_rng(r)
            for _ in range(int(r * r * 0.25)):
                ang, rad = rng.uniform(0, 2 * math.pi), r * math.sqrt(rng.uniform(0, 0.85))
                x, y = c[0] + rad * math.cos(ang), c[1] + rad * math.sin(ang)
                tone = rng.uniform(-30, 30)
                col = tuple(int(max(0, min(255, v + tone))) for v in (215, 186, 128))
                pygame.draw.circle(sp, col, (int(x), int(y)), max(1, int(r * rng.uniform(0.04, 0.1))))
            # 輪郭をなじませる
            pygame.draw.circle(sp, (120, 96, 60, 110), c, r, max(1, r // 12))
            cache[r] = sp
        return sp

    def _draw_hook(self, surf, cam: Camera, pos, axis, params) -> None:
        """ハリ（軸・腰・ハリ先）を実寸で。axis はハリスの向き（チモト → ハリ先側）。"""
        u = np.asarray(axis, float)
        u = u / max(np.linalg.norm(u), 1e-9)
        n = np.array([-u[1], u[0]])
        L, gap = params.hook.shank_length, params.hook.gap
        p = np.asarray(pos, float)
        eye = p - u * 0.5 * L
        bend_c = p + u * (0.5 * L - 0.5 * gap) + n * 0.5 * gap
        pts = [eye, p + u * (0.5 * L - 0.5 * gap)]
        for k in range(1, 13):
            a = math.pi * k / 12
            pts.append(bend_c + 0.5 * gap * (-math.cos(a) * n + math.sin(a) * u))
        pts.append(pts[-1] - u * 0.45 * gap)
        sp = [cam.w2s(*q) for q in pts]
        w = max(1, int(0.0006 * cam.scale))
        pygame.draw.lines(surf, (70, 72, 80), False, sp, w + 2)
        pygame.draw.lines(surf, (196, 200, 210), False, sp, w)
        pygame.draw.circle(surf, (196, 200, 210), [int(v) for v in cam.w2s(*eye)], w + 1, 1)

    @staticmethod
    def _bait_pos(b, snap: Snapshot):
        """拡大図でのエサ・ハリの位置。口の中や掛かりのときは、その魚の口元に置く。"""
        if b.holder is not None and b.state in ("in_mouth", "hooked", "foul"):
            for f in snap.fish:
                if f.name == b.holder:
                    e = np.array([math.cos(f.psi), math.sin(f.psi)])
                    return tuple(np.array(f.mouth) - e * (0.003 if b.state != "foul" else 0.03))
        return b.pos

    def _draw_closeup(self, surf, icam: Camera, snap: Snapshot, world, main_scale: float) -> None:
        box = self.inset
        surf.set_clip(box)
        surf.blit(self._inset_bg(), box)
        self._draw_particles(surf, icam, snap, 2)
        sk = np.array(snap.sinker)
        for b in snap.baits:
            if world.harisu[b.name].broken:
                continue
            bpos = self._bait_pos(b, snap)
            pts = sag_points(sk, bpos, world.harisu[b.name].rest_length, gravity_dir=(0.6, -0.8))
            pygame.draw.aalines(surf, (225, 235, 235), False, [icam.w2s(*q) for q in pts])
            axis = np.array(bpos) - np.array(pts[-4])
            buried = b.bait_diameter > 0 and b.state in ("free", "in_mouth")
            if not buried:
                self._draw_hook(surf, icam, bpos, axis, world.params)
        for f in snap.fish:
            if hasattr(self.closeup_artist, "draw_closeup"):
                self.closeup_artist.draw_closeup(surf, box, icam.w2s(*f.mouth), f.psi, icam.scale, snap.t,
                                                 state=f.state, gape=f.gape, **self._gape_range)
            else:
                self._draw_fish(surf, icam, f)
            if f.flow_speed > 0.01:  # 吸い込み流（口へ向かう細い筋）
                e = np.array([math.cos(f.psi), math.sin(f.psi)])
                n = np.array([-e[1], e[0]])
                m = np.array(f.mouth)
                for k in (-1, 0, 1):
                    q0 = icam.w2s(*(m + e * 0.012 + n * 0.004 * k))
                    q1 = icam.w2s(*(m + e * 0.002 + n * 0.0015 * k))
                    pygame.draw.aaline(surf, (150, 215, 240), q0, q1)
        for b in snap.baits:  # エサは魚の口に入っていても見えるよう手前に（口の中は少し暗く）
            if world.harisu[b.name].broken or not (b.bait_diameter > 0 and b.state in ("free", "in_mouth")):
                continue
            bp = icam.w2s(*self._bait_pos(b, snap))
            r = max(3, int(0.5 * b.bait_diameter * icam.scale))
            if r > 120:
                continue
            sp = self._bait_sprite(r)
            if b.state == "in_mouth":
                sp = sp.copy()
                sp.set_alpha(150)
            surf.blit(sp, sp.get_rect(center=(int(bp[0]), int(bp[1]))))
        surf.set_clip(self.rect)
        pygame.draw.rect(surf, (8, 16, 20), box.inflate(4, 4), 3, border_radius=12)
        pygame.draw.rect(surf, (170, 196, 192), box.inflate(2, 2), 1, border_radius=11)
        mag = icam.scale / max(main_scale, 1e-6)
        text(surf, f"口元 拡大 ×{mag:.0f}", (box.left + 10, box.top + 8), 12, (200, 214, 210))
        # 目盛り: 1 cm
        sb = int(0.01 * icam.scale)
        if 10 < sb < box.w - 40:
            x1, y1 = box.right - 12, box.bottom - 12
            pygame.draw.line(surf, (200, 214, 210), (x1 - sb, y1), (x1, y1), 1)
            pygame.draw.line(surf, (200, 214, 210), (x1 - sb, y1 - 3), (x1 - sb, y1 + 3), 1)
            pygame.draw.line(surf, (200, 214, 210), (x1, y1 - 3), (x1, y1 + 3), 1)
            text(surf, "1 cm", (x1 - sb / 2, y1 - 5), 11, (200, 214, 210), anchor="midbottom")

    @staticmethod
    def fish_label(f, snap: Snapshot, landed: bool = False) -> str:
        """魚の状態の表示名。

        物理では、ハリが掛かった魚（口掛かり・スレ）は行動層で FLEE（頭を下げて突っ込む）に移る。これを
        「逃走」と出すと逃げられたように読めるので、ハリが掛かっている間は「掛かり（走る）」と出し、口掛かりの
        結果が出て取り込みの演出に入ったら「取り込み中」と出す（その間、物理は掛かった瞬間で止めている）。
        """
        for b in snap.baits:
            if b.holder == f.name and b.state in ("hooked", "foul"):
                if landed and b.state == "hooked":
                    return "取り込み中"
                return "掛かり（走る）" if b.state == "hooked" else "スレ掛かり（走る）"
        return f.state

    def draw(self, surf: pygame.Surface, snap: Snapshot, world, landed: bool = False) -> None:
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
        self._draw_particles(surf, cam, snap, 1)
        self._draw_tackle(surf, cam, snap, world, 3.0)
        for f in snap.fish:
            prev = self._last.get(f.name)
            speed = 0.0
            if prev is not None and snap.t > prev[0]:
                speed = math.hypot(f.pos[0] - prev[1][0], f.pos[1] - prev[1][1]) / (snap.t - prev[0])
            self._last[f.name] = (snap.t, f.pos)
            self.artist.draw(surf, cam.w2s(*f.pos), f.psi, cam.scale, snap.t, swim=min(speed / 0.1, 1.0),
                             state=f.state, gape=f.gape, **self._gape_range)
            self._draw_mouth(surf, cam, f)
            hx, hy = cam.w2s(*(np.array(f.pos) + np.array([0, self.params.fish.body_depth * 0.7])))
            label = self.fish_label(f, snap, landed)
            text(surf, label, (hx, hy), 14, STATE_COLOR.get(label, STATE_COLOR.get(f.state, TEXT)), anchor="midbottom")

        # 口元の拡大図
        target = np.array(self._bait_pos(lower, snap))
        isc = self.INSET_SCALE
        if snap.fish:
            mouth = np.array(snap.fish[0].mouth)
            dist = math.hypot(*(mouth - target))
            if dist < 0.15:  # 魚が近いときは口とエサの両方が入るように
                target = 0.5 * (target + mouth)
                isc = min(self.INSET_SCALE, max(1200.0, 0.5 * self.inset.w / max(dist, 1e-6)))
        icam = Camera(self.inset, tuple(target), isc)
        self._draw_closeup(surf, icam, snap, world, cam.scale)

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
            lines.append(f"{label}: {esa}  張力 {b.tension:.3f} N {st}{ph}")
        if snap.particles:
            lines.append(f"バラケ粒子 {len(snap.particles)} 個")
        for f in snap.fish:
            lines.append(f"魚: {self.fish_label(f, snap, landed)}  口 {f.gape * 1000:.1f} mm  吸込流 {f.flow_speed:+.2f} m/s")
            # 魚は竿の面から水平に χ 回った自分の面を泳ぐ（この図は魚の面で描いている）
            lines.append(f"   向き: 竿の面から水平に {math.degrees(f.yaw):+.0f}°")
        for ln in lines:
            text(surf, ln, (x0, y), 13, TEXT)
            y += 18
        surf.set_clip(None)


# ----------------------------------------------------------------------
# 釣れたときの演出（口掛かりの結果が出た後だけ。事前にタイミングを示すものではない）
# ----------------------------------------------------------------------
_ARTISTS: dict = {}


def _shared_artist(params):
    """演出用の魚の絵（画像の読み込みは一度だけ）。"""
    key = (params.fish.length, params.fish.body_depth)
    if key not in _ARTISTS:
        _ARTISTS[key] = make_artist(*key)
    return _ARTISTS[key]


class CatchShow:
    """口掛かり後、メイン画面（ウキの視点）にヘラブナが浮いて取り込まれる場面を出す。

    時刻は結果が出た瞬間からの物理時間。物理の結果を描くだけで、物理状態には触れない。
    """

    T_SURFACE = 1.3  # 浮き始め
    T_BREAK = 2.3  # 水面に出る
    T_NET = 3.1  # 玉網が寄る

    # 合わせで竿を右へこれ以上振ったら、取り込みを右へ寄せる [rad]（約 3°。真上や左は既定の左＝竿先の方）
    YAW_SIDE = 0.05

    def __init__(self, params, t0: float, count: int, seed: int = 0, yaw: float = 0.0):
        self.t0 = t0
        # 取り込みの向き: -1 は左（竿先の方、既定）、+1 は右。ウキの画面の左右を釣り人の左右と見て、
        # 合わせで竿を振った向きへウキが抜け、魚の口から伸びる糸もそちらへ向かい、魚の頭もそちらを向く
        self.side = 1 if yaw > self.YAW_SIDE else -1
        self.count = count
        self.text_top = 0  # 「釣れた！」をこれより上に出さない [px]（右上の結果の欄の下端。App が入れる）
        self.length = params.fish.length
        self.mass = params.fish.mass
        self.outline = _fish_outline(params.fish.length, params.fish.body_depth)
        self.tail = _tail(params.fish.length, params.fish.body_depth)
        self.artist = _shared_artist(params)
        self.gape_rest, self.gape_max = params.suction.gape_rest, params.suction.gape_max
        rng = np.random.default_rng(seed)
        self.drops = [(rng.uniform(-0.6, 0.6), rng.uniform(-1.0, -0.2), rng.uniform(0.6, 1.4)) for _ in range(46)]

    def _fish_points(self, cx, cy, sc, tilt, pts):
        c, s = math.cos(tilt), math.sin(tilt)
        return [(cx + sc * (-x * c - y * s), cy - sc * (-x * s + y * c)) for x, y in pts]  # 頭が左

    T_SCOOP = 4.3  # 網が魚の下に入りきる
    T_LIFT = 4.7  # 網ごと持ち上げる
    T_UP = 5.6  # 持ち上げ終わり

    @staticmethod
    def _smooth(x: float) -> float:
        x = max(0.0, min(1.0, x))
        return x * x * (3.0 - 2.0 * x)

    def _net_geometry(self, cx: float, rim_y: float, sc: float, bag_k: float):
        """玉網の枠（遠近で潰れた楕円）と袋の網目の線分。bag_k は袋の垂れ具合（1: 水中で開く, 0.6: 持ち上げて縮む）。"""
        wr = self.length * sc * 1.25
        hr = wr * 0.2
        depth = wr * 0.62 * bag_k
        rim = pygame.Rect(0, 0, int(wr), int(hr))
        rim.center = (int(cx), int(rim_y))
        bottom = (cx + wr * 0.04, rim_y + depth)
        meridians = []
        for i in range(17):
            a = math.pi * i / 16.0  # 枠の手前側（下半分）を左から右へ
            px = cx - 0.5 * wr * math.cos(a)
            py = rim_y + 0.5 * hr * math.sin(a)
            pts = []
            for k in range(9):
                u = k / 8.0
                # 枠の点から袋の底へ、ふくらみを持たせた二次曲線
                bx = (1 - u) ** 2 * px + 2 * (1 - u) * u * (cx + (px - cx) * 0.95) + u * u * bottom[0]
                by = (1 - u) ** 2 * py + 2 * (1 - u) * u * (rim_y + depth * 0.75) + u * u * bottom[1]
                pts.append((bx, by))
            meridians.append(pts)
        rings = []
        for k in range(1, 8):
            u = k / 8.0
            rings.append([m[int(round(u * 8))] for m in meridians])
        return rim, meridians, rings, bottom

    def _draw_net(self, layer: pygame.Surface, off, cx: float, rim_y: float, sc: float, bag_k: float,
                  part: str) -> None:
        rim, meridians, rings, bottom = self._net_geometry(cx, rim_y, sc, bag_k)
        rim = rim.move(off)
        mv = lambda pts: [(x + off[0], y + off[1]) for x, y in pts]  # noqa: E731
        if part == "back":
            # 袋の奥側（薄く）と枠の奥側
            for m in meridians[::2]:
                pygame.draw.aalines(layer, (200, 208, 200, 60), False, mv(m))
            pygame.draw.arc(layer, (60, 38, 22), rim, 0.0, math.pi, 6)
            pygame.draw.arc(layer, (128, 86, 48), rim, 0.0, math.pi, 3)
            return
        # 袋の手前側の網目（菱目）と枠の手前側、柄
        for m in meridians:
            pygame.draw.aalines(layer, (226, 232, 226, 120), False, mv(m))
        for r in rings:
            pygame.draw.aalines(layer, (226, 232, 226, 105), False, mv(r))
        pygame.draw.arc(layer, (52, 32, 18), rim, math.pi, 2 * math.pi, 7)
        pygame.draw.arc(layer, (150, 102, 58), rim, math.pi, 2 * math.pi, 4)
        pygame.draw.arc(layer, (214, 172, 120), rim.inflate(-4, -2), math.pi * 1.15, math.pi * 1.55, 1)
        # 柄: 枠の左手前から画面の左下（釣り人の手元）へ
        j = (rim.left + rim.w * 0.08, rim.centery + rim.h * 0.38)
        far = (j[0] - layer.get_width() * 0.75, j[1] + layer.get_height() * 0.9)
        d = (far[0] - j[0], far[1] - j[1])
        ln = math.hypot(*d)
        nx, ny = -d[1] / ln, d[0] / ln
        poly = [(j[0] + nx * 3, j[1] + ny * 3), (far[0] + nx * 8, far[1] + ny * 8),
                (far[0] - nx * 8, far[1] - ny * 8), (j[0] - nx * 3, j[1] - ny * 3)]
        pygame.draw.polygon(layer, (44, 28, 18), poly)
        pygame.draw.line(layer, (150, 108, 64), (j[0] + nx * 1.5, j[1] + ny * 1.5), (far[0] + nx * 4, far[1] + ny * 4), 2)
        pygame.draw.circle(layer, (190, 160, 90), (int(j[0]), int(j[1])), 5)
        pygame.draw.circle(layer, (90, 70, 40), (int(j[0]), int(j[1])), 5, 1)

    # ---- 取り込み中のウキ ----
    T_FLOAT_UP = 0.75  # 魚が見えるこの時間前からウキのトップが水面に出始める（ウキはハリよりタナの長さ上にある）
    T_FLOAT_OUT = 0.45  # 魚が見える前のこの時間で、ウキは水面を滑って竿先の方へ画面から出る

    def float_snapshot(self, snap: Snapshot, fv) -> Snapshot:
        """演出中のウキの位置と傾き。

        合わせの瞬間、ウキは魚に引かれて水中深くへ横倒しに引き込まれている（物理の最後の姿勢から始める）。
        魚が走る間は水中で左右に振られ、浅くなると水中に透けて見える。魚が浮いてくると、ハリからタナの長さ
        ぶん上にあるウキは道糸に引かれて先に水面を割り、竿先の方（既定は左、右へ合わせたら右）へ水面を滑って画面から出る。
        取り込みでは魚の口から竿先へ糸が伸びる（入門記事: 魚の口を水面に出して寄せ、空気を吸わせる）。
        """
        import dataclasses

        tau = max(snap.t - self.t0, 0.0)
        if not hasattr(self, "_fbase"):
            top = np.array(snap.float_top, float)
            bot = np.array(snap.float_bottom, float)
            d = top - bot
            L = float(np.linalg.norm(d))
            tilt0 = math.atan2(d[0], d[1]) if L > 1e-9 else 0.0
            cx = fv.cam_x if fv.cam_x is not None else top[0]
            half = 0.3 * fv.rect.w / fv.SCALE
            self._fbase = (min(max(top[0], cx - half), cx + half), min(top[1], 0.0), tilt0, L)
        x0, y0, tilt0, L = self._fbase
        t1 = self.T_SURFACE - self.T_FLOAT_UP

        def run(tt: float):
            """魚が走る間: 深い所から少し浅くなり、左右に振られる。横倒しに近い姿勢で引かれる。"""
            k = self._smooth(tt / 0.4)
            y_run = -0.015
            y = y0 + (y_run - y0) * k + 0.006 * math.sin(4.3 * tt) * k
            x = x0 + 0.04 * math.sin(1.9 * tt) * k
            tilt = tilt0 + (0.6 + 0.3 * math.sin(1.9 * tt + 1.2) - tilt0) * k
            return x, y, tilt

        if tau < t1:
            x, yt, tilt = run(tau)
        else:
            x1, y1, tilt1 = run(t1)
            # 道糸に引かれてトップが水面を割り、竿先の方へ傾く。胴は水中のまま（拡大画面で胴が大写しにならない）
            u = self._smooth((tau - t1) / 0.35)
            yt = y1 + (0.09 - y1) * u
            tilt = tilt1 + (0.6 * self.side - tilt1) * u
            # 魚が寄ってくると、ウキは水面を滑って竿先の方（左）へ画面から出ていく。ウキとハリの間はタナの長さ
            # （約 1 m）あるので、魚が画面に浮いてくる前にウキは画面の外にある
            v = self._smooth((tau - (self.T_SURFACE - self.T_FLOAT_OUT)) / self.T_FLOAT_OUT)
            x = x1 + 0.32 * self.side * v
        axis = np.array([math.sin(tilt), math.cos(tilt)])
        top = np.array([x, yt])
        bot = top - axis * L
        self._float_bottom_world = bot
        return dataclasses.replace(snap, float_top=tuple(top), float_bottom=tuple(bot), float_line_point=tuple(bot))

    def _draw_line_to_fish(self, surf, rect, waterline, mouth, cam) -> None:
        """魚の口から上（ウキ、さらに竿先）へ伸びる糸。"""
        fb = getattr(self, "_float_bottom_world", None)
        if cam is not None and fb is not None:
            end = cam.w2s(*fb)
        else:
            end = (rect.left - rect.w * 0.1, rect.top - 20)
        if not rect.collidepoint(end):  # ウキが画面の外へ抜けたら、竿先の方（左上）へ
            end = (rect.centerx + self.side * rect.w * 0.38, rect.top - 4)
        mid = ((mouth[0] + end[0]) / 2 + 6 * self.side, (mouth[1] + end[1]) / 2)
        pts = [mouth, mid, end]
        pygame.draw.aalines(surf, (205, 215, 210), False, pts)

    def draw(self, surf: pygame.Surface, rect: pygame.Rect, waterline: int, t: float, cam=None) -> None:
        tau = t - self.t0
        if tau < 0:
            return
        sc = min(rect.w * 0.5 / self.length, 1300.0)
        cx = rect.centerx
        depth = self.outline and max(y for _, y in self.outline) * sc
        if tau < self.T_SURFACE:
            return self._draw_text(surf, rect, tau)
        # 浮上: 水中から水面へ。水面では背と頭だけを出して横たわり、空気を吸う
        u = min((tau - self.T_SURFACE) / (self.T_BREAK - self.T_SURFACE), 1.0)
        ease = 1.0 - (1.0 - u) ** 3
        cy = waterline + depth * 2.6 * (1.0 - ease) + depth * 0.3
        bob = math.sin(tau * 3.1) * 2.5 if u >= 1.0 else 0.0
        tilt = 0.1 + 0.05 * math.sin(tau * 2.3)  # 頭を少し上げる
        # 網: 左手前から水面を滑ってきて魚の下へ入り、持ち上げる
        net_on = tau > self.T_NET
        k_in = self._smooth((tau - self.T_NET) / (self.T_SCOOP - self.T_NET))
        k_up = self._smooth((tau - self.T_LIFT) / (self.T_UP - self.T_LIFT))
        # 網は手前で構えて止め、魚を頭から寄せて入れる（口を水面に出して空気を吸わせてから。入門記事の手順）
        k_net = self._smooth((tau - self.T_NET) / (0.55 * (self.T_SCOOP - self.T_NET)))
        k_fish = self._smooth((tau - self.T_NET - 0.35 * (self.T_SCOOP - self.T_NET)) / (0.65 * (self.T_SCOOP - self.T_NET)))
        net_stop = cx - rect.w * 0.14
        net_cx = rect.left - rect.w * 0.25 + k_net * (net_stop - rect.left + rect.w * 0.25)
        rim_y = waterline + 4 - k_up * depth * 2.4
        cxf = cx + k_fish * (net_stop + rect.w * 0.03 - cx)
        if net_on and k_up > 0:
            cy = cy + (rim_y + depth * 1.05 - cy) * k_up  # 網の中に収まって持ち上がる
            tilt = tilt + 0.22 * k_up
            bob = bob * (1 - k_up)
        layer = pygame.Surface(rect.size, pygame.SRCALPHA)
        off = (-rect.left, -rect.top)
        bag_k = 1.0 - 0.35 * k_up
        if net_on:
            self._draw_net(layer, off, net_cx, rim_y, sc, bag_k, "back")
        self.artist.draw(layer, (cxf - rect.left, cy + bob - rect.top), math.pi - tilt, sc, tau,
                         swim=(0.8 if u < 1.0 else 0.35) + 0.6 * k_up, state="回遊",
                         gape=self.gape_rest + (self.gape_max - self.gape_rest) * 0.3 * (1 + math.sin(tau * 4.0)) / 2,
                         gape_rest=self.gape_rest, gape_max=self.gape_max)
        if net_on:
            self._draw_net(layer, off, net_cx, rim_y, sc, bag_k, "front")
        # 水面より下は水の色を重ねて沈んで見せる
        wl = waterline - rect.top
        under = pygame.Rect(0, wl, rect.w, rect.h - wl)
        if under.h > 0:
            layer.subsurface(under).fill((120, 160, 150, 150), special_flags=pygame.BLEND_RGBA_MULT)
        # 右へ合わせたときは魚と網を左右反転して描く（網は右手前から、魚の頭は右）
        mx = (lambda x: rect.left + rect.right - x) if self.side > 0 else (lambda x: x)  # noqa: E731
        if self.side > 0:
            layer = pygame.transform.flip(layer, True, False)
        surf.blit(layer, rect)
        pygame.draw.line(surf, (205, 225, 220), (rect.left, waterline), (rect.right, waterline), 1)
        psi = math.pi - tilt
        mouth = (mx(cxf + math.cos(psi) * 0.5 * self.length * sc), cy + bob - math.sin(psi) * 0.5 * self.length * sc)
        self._draw_line_to_fish(surf, rect, waterline, mouth, cam)

        # しぶき（水面に出た瞬間）
        if tau >= self.T_BREAK:
            k = tau - self.T_BREAK
            for vx, vy, life in self.drops:
                if k > life:
                    continue
                x = cx + vx * sc * 0.25 * k
                y = waterline - (-vy * sc * 0.35 * k - 0.5 * 9.81 * sc * 0.06 * k * k)
                if y > waterline:
                    continue
                a = int(220 * (1.0 - k / life))
                pygame.draw.circle(surf, (225, 240, 240), (int(x), int(y)), 2 if a > 100 else 1)
        # 持ち上げた網の袋から落ちる水
        if net_on and k_up > 0.05:
            _, _, _, bottom = self._net_geometry(net_cx, rim_y, sc, bag_k)
            for i, (vx, vy, life) in enumerate(self.drops[:24]):
                ph = (tau * (1.3 + 0.4 * life) + i * 0.37) % 1.0
                x = mx(bottom[0] + vx * depth * 0.9)
                y0 = bottom[1] - depth * 0.15 * abs(vy)
                y = y0 + ph * ph * (waterline - y0)
                if y < waterline:
                    pygame.draw.line(surf, (215, 235, 240), (int(x), int(y)), (int(x), int(y + 4)), 1)
        # 網が入るところの波紋
        if net_on and k_up < 1.0:
            rip = pygame.Surface(rect.size, pygame.SRCALPHA)
            for j, grow in enumerate((0.0, 0.18)):
                rr = int(self.length * sc * (0.68 + grow + 0.1 * math.sin(tau * 2.0 + j)) * (0.6 + 0.4 * k_net))
                ring = pygame.Rect(0, 0, 2 * rr, max(4, rr // 7))
                ring.center = (int(mx(net_cx) - rect.left), waterline + 2 - rect.top)
                pygame.draw.ellipse(rip, (200, 222, 220, int(60 * (1 - k_up) * k_net / (1 + j))), ring, 1)
            surf.blit(rip, rect)
        self._draw_text(surf, rect, tau)

    def _draw_text(self, surf: pygame.Surface, rect: pygame.Rect, tau: float) -> None:
        if tau < 0.4:
            return
        pop = min((tau - 0.4) / 0.25, 1.0)
        size = int(20 + 26 * pop)
        y = max(rect.top + max(92, int(rect.h * 0.27)), self.text_top)
        text(surf, "釣れた！", (rect.centerx, y), size, (255, 225, 120), anchor="midtop")
        if tau > 1.0:
            text(surf, f"ヘラブナ {self.length * 100:.0f} cm・{self.mass:.2f} kg", (rect.centerx, y + 56), 17, TEXT, anchor="midtop")
            text(surf, f"釣果 {self.count} 枚目", (rect.centerx, y + 80), 15, (240, 215, 150), anchor="midtop")
