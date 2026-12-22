"""ヘラブナの絵（体側から見た姿）。

体形はヘラブナ（Carassius cuvieri）の特徴に寄せる: 体高のある側扁した体、背の盛り上がり、
小さめの頭とやや受け口の口、基底の長い背びれ、深く切れ込んだ尾びれ、大きな鱗と銀白色の体側。
胴体は一度だけ高解像度で描いてキャッシュし、毎フレームは回転・縮小して貼る。
尾びれと胸びれは泳ぎに合わせて動かす（体側から見ると尾の左右の振りは尾びれの幅の伸び縮みに見える）。
"""

from __future__ import annotations

import math

import numpy as np
import pygame

# 体軸座標: x は頭が正（吻端 +0.5L）、y は背が正。単位は体長 L に対する比
_N = 48


def _profile(depth_ratio: float):
    """吻端（u=0）から尾柄（u=1）までの背側・腹側の輪郭（L 比）。"""
    us = np.linspace(0.0, 1.0, _N)
    x = 0.5 - 0.78 * us
    hd = 0.5 * depth_ratio
    # 背: 頭のすぐ後ろで急に盛り上がり（背っぱり）、尾柄へ細くなる
    dors = hd * 1.06 * np.sin(np.pi * np.clip(us, 0, 1) ** 0.62) ** 0.8 * (1.0 - 0.12 * us)
    # 腹: なだらかな弧
    vent = 0.86 * hd * np.sin(np.pi * np.clip(us, 0, 1) ** 0.95) ** 1.05
    dors = np.maximum(dors, 0.055 * hd * 2)
    vent = np.maximum(vent, 0.05 * hd * 2)
    # 吻端はやや上向き（受け口気味）
    nose_lift = 0.04 * hd * np.exp(-us / 0.05)
    return x, dors + nose_lift, -vent + nose_lift


def _lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(len(a)))


class HeraSprite:
    """長さ length_px の胴体（尾びれ以外）を描いた面。中心が魚体の位置。"""

    BACK = (78, 84, 58)
    FLANK = (176, 176, 150)
    BELLY = (232, 230, 214)
    FIN = (150, 140, 110)

    def __init__(self, length_px: int, depth_ratio: float):
        self.L = float(length_px)
        self.depth_ratio = depth_ratio
        w = int(self.L * 1.08)
        h = int(self.L * depth_ratio * 1.9)
        self.surf = pygame.Surface((w, h), pygame.SRCALPHA)
        self.cx, self.cy = w / 2.0, h / 2.0
        self._draw()

    # 体軸座標（L 比）→ 面の座標
    def p(self, x: float, y: float) -> tuple[float, float]:
        return (self.cx + x * self.L, self.cy - y * self.L)

    def _draw(self) -> None:
        L = self.L
        x, d, v = _profile(self.depth_ratio)
        top = [self.p(xi, di) for xi, di in zip(x, d)]
        bot = [self.p(xi, vi) for xi, vi in zip(x, v)]
        body = top + bot[::-1]
        s = self.surf
        lw = max(1, int(L / 180))

        # --- 体の後ろにあるひれ（背びれ・臀びれ・腹びれ） ---
        def fin(base_u0, base_u1, height, dorsal=True, color=self.FIN, alpha=150):
            i0, i1 = int(base_u0 * (_N - 1)), int(base_u1 * (_N - 1))
            edge = d if dorsal else v
            sgn = 1.0 if dorsal else -1.0
            pts = [self.p(x[i], edge[i] - sgn * 0.01) for i in range(i0, i1 + 1)]
            # 前縁が高く、後ろへ低くなる丸みのある外形
            outer = []
            for k in range(9):
                t = k / 8
                i = int(i0 + (i1 - i0) * t)
                hgt = height * (1.0 - 0.65 * t) * (0.55 + 0.45 * math.sin(math.pi * min(t * 1.6 + 0.25, 1.0)))
                outer.append(self.p(x[i] - 0.03 * t - 0.015, edge[i] + sgn * hgt))
            tip_front, tip_back = outer[0], outer[-1]
            poly = pts + outer[::-1]
            layer = pygame.Surface(s.get_size(), pygame.SRCALPHA)
            pygame.draw.polygon(layer, (*color, alpha), poly)
            # ひれ条
            for k in range(1, 9):
                t = k / 9
                a = pts[int(t * (len(pts) - 1))]
                b = _lerp(tip_front, tip_back, t)
                pygame.draw.line(layer, (*_lerp(color, (40, 40, 30), 0.4), alpha), a, b, 1)
            s.blit(layer, (0, 0))

        hd = 0.5 * self.depth_ratio
        fin(0.36, 0.78, hd * 0.55, True)  # 背びれ（基底が長い）
        fin(0.70, 0.84, hd * 0.45, False)  # 臀びれ
        fin(0.44, 0.52, hd * 0.42, False, alpha=170)  # 腹びれ

        # --- 胴体: 背から腹へのグラデーションを体の形で切り抜く ---
        grad = pygame.Surface(s.get_size(), pygame.SRCALPHA)
        h = s.get_height()
        y_back = self.cy - hd * L
        y_belly = self.cy + hd * 0.9 * L
        for yy in range(h):
            t = min(max((yy - y_back) / max(y_belly - y_back, 1), 0.0), 1.0)
            c = _lerp(self.BACK, self.FLANK, t / 0.55) if t < 0.55 else _lerp(self.FLANK, self.BELLY, (t - 0.55) / 0.45)
            pygame.draw.line(grad, (*c, 255), (0, yy), (s.get_width(), yy))
        mask = pygame.Surface(s.get_size(), pygame.SRCALPHA)
        pygame.draw.polygon(mask, (255, 255, 255, 255), body)

        # 鱗: 大きめの鱗を千鳥に並べる。別の面に描いてから重ねる（直接描くと透明度で穴があく）
        scales = pygame.Surface(s.get_size(), pygame.SRCALPHA)
        scale_r = L * 0.036
        rows = int(hd * 2 * L / (scale_r * 1.1)) + 3
        cols = int(0.85 * L / (scale_r * 1.3)) + 2
        for r in range(rows):
            yy = y_back - scale_r * 0.5 + r * scale_r * 1.1
            tv = min(max((yy - y_back) / max(y_belly - y_back, 1), 0.0), 1.0)
            edge_a = int(70 - 35 * tv)  # 背側ほど鱗の縁が目立つ
            for c in range(cols):
                xx = self.cx + 0.5 * L - 0.14 * L - c * scale_r * 1.3 - (scale_r * 0.65 if r % 2 else 0.0)
                rect = pygame.Rect(0, 0, int(scale_r * 2.0), int(scale_r * 2.0))
                rect.center = (int(xx), int(yy))
                # 鱗の後縁（尾側）の弧: 暗い縁と、その内側の明るい縁
                pygame.draw.arc(scales, (40, 42, 30, edge_a), rect, math.pi * 0.62, math.pi * 1.38, max(1, lw))
                inner = rect.inflate(-max(2, int(scale_r * 0.35)), -max(2, int(scale_r * 0.35)))
                pygame.draw.arc(scales, (255, 252, 230, 38), inner, math.pi * 0.66, math.pi * 1.34, max(1, lw))
        grad.blit(scales, (0, 0))
        # 体側の光沢（背寄りの柔らかい明るい帯）
        sheen = pygame.Surface(s.get_size(), pygame.SRCALPHA)
        band = [self.p(xi, di * 0.35 + vi * 0.1) for xi, di, vi in zip(x[3:-6], d[3:-6], v[3:-6])]
        if len(band) > 1:
            pygame.draw.lines(sheen, (255, 250, 225, 60), False, band, max(2, int(L / 40)))
            pygame.draw.lines(sheen, (255, 255, 240, 70), False, band, max(1, int(L / 120)))
        grad.blit(sheen, (0, 0))
        grad.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
        s.blit(grad, (0, 0))

        # 側線
        lat = [self.p(xi, 0.18 * di + 0.12 * vi) for xi, di, vi in zip(x[6:-2], d[6:-2], v[6:-2])]
        lat_layer = pygame.Surface(s.get_size(), pygame.SRCALPHA)
        pygame.draw.lines(lat_layer, (60, 62, 44, 90), False, lat, max(1, lw))
        s.blit(lat_layer, (0, 0))
        # 鰓蓋
        gx = 0.5 - 0.78 * 0.2
        gill = [self.p(gx + 0.012 - 0.03 * math.sin(math.pi * k / 10) , hd * (0.62 - 1.2 * k / 10)) for k in range(11)]
        gl = pygame.Surface(s.get_size(), pygame.SRCALPHA)
        pygame.draw.lines(gl, (60, 58, 40, 110), False, gill, max(1, int(L / 160)))
        s.blit(gl, (0, 0))
        # 頭部をやや濃く
        head = [self.p(xi, di) for xi, di in zip(x[:10], d[:10])] + [self.p(xi, vi) for xi, vi in zip(x[:10], v[:10])][::-1]
        hl_layer = pygame.Surface(s.get_size(), pygame.SRCALPHA)
        pygame.draw.polygon(hl_layer, (60, 60, 40, 40), head)
        s.blit(hl_layer, (0, 0))
        # 口（やや受け口）
        m0 = self.p(0.5, 0.04 * hd)
        m1 = self.p(0.485, -0.06 * hd)
        pygame.draw.line(s, (70, 50, 40), m0, m1, max(1, int(L / 110)))
        # 目（金色の虹彩）
        ex, ey = self.p(0.5 - 0.78 * 0.085, hd * 0.18)
        er = max(2, int(L * 0.024))
        pygame.draw.circle(s, (205, 170, 80), (int(ex), int(ey)), er)
        pygame.draw.circle(s, (15, 15, 12), (int(ex), int(ey)), max(1, int(er * 0.62)))
        pygame.draw.circle(s, (255, 255, 250), (int(ex - er * 0.3), int(ey - er * 0.3)), max(1, int(er * 0.22)))
        # 輪郭
        pygame.draw.polygon(s, (60, 62, 44, 200), body, max(1, lw))


class HeraArtist:
    """魚の絵を描く。胴体の面を体長の px ごとにキャッシュし、回転はおおまかに量子化してキャッシュする。"""

    def __init__(self, length_m: float, depth_m: float):
        self.length = length_m
        self.depth_ratio = depth_m / length_m
        self._sprites: dict[int, HeraSprite] = {}
        self._rot: dict[tuple[int, int, bool], pygame.Surface] = {}

    def _sprite(self, length_px: int) -> HeraSprite:
        key = max(8, int(round(length_px / 4.0)) * 4)
        sp = self._sprites.get(key)
        if sp is None:
            sp = HeraSprite(key, self.depth_ratio)
            self._sprites[key] = sp
            if len(self._sprites) > 8:
                self._sprites.pop(next(iter(self._sprites)))
        return sp

    def draw(self, surf: pygame.Surface, center: tuple[float, float], psi: float, scale: float,
             t: float, swim: float = 0.3, outline_color=None, **_pose) -> None:
        """center は画面座標、psi はワールドの体軸角（反時計回り、頭の向き）、scale は px/m。"""
        Lpx = self.length * scale
        sp = self._sprite(int(Lpx))
        # 2D 鉛直面: 左向き（cos psi < 0）は画像を左右反転してから仰角だけ回す
        facing_left = math.cos(psi) < 0.0
        pitch = math.atan2(math.sin(psi), abs(math.cos(psi)))
        deg = int(round(math.degrees(pitch) / 2.0)) * 2
        key = (id(sp), deg, facing_left)
        body = self._rot.get(key)
        if body is None:
            base = pygame.transform.flip(sp.surf, True, False) if facing_left else sp.surf
            body = pygame.transform.rotozoom(base, deg if not facing_left else -deg, 1.0)
            self._rot[key] = body
            if len(self._rot) > 400:
                self._rot.clear()
        zoom = Lpx / sp.L

        # 尾びれ（体の後ろに描く）: 尾の左右の振りは、体側から見ると尾びれの幅の伸び縮みに見える
        fx = -1.0 if facing_left else 1.0
        e = np.array([math.cos(psi), math.sin(psi)])
        n = np.array([-e[1], e[0]]) * (1.0 if not facing_left else -1.0)  # 背の方向
        phase = t * (6.0 + 10.0 * swim)
        stretch = 0.72 + 0.28 * abs(math.cos(phase))
        hd = 0.5 * self.depth_ratio * self.length
        base_x = -0.27 * self.length
        tail_len = 0.24 * self.length * stretch
        c = np.array(center, float)

        def w2(xb, yb):
            pnt = xb * e + yb * n
            return (c[0] + pnt[0] * scale, c[1] - pnt[1] * scale)

        flutter = 0.06 * math.sin(phase * 0.5)
        tl = tail_len
        tail = [w2(base_x + 0.01 * self.length, hd * 0.2), w2(base_x - tl * 0.55, hd * 0.62), w2(base_x - tl, hd * (1.0 + flutter)),
                w2(base_x - tl * 0.78, hd * 0.42), w2(base_x - tl * 0.62, 0.0), w2(base_x - tl * 0.78, -hd * 0.42),
                w2(base_x - tl, -hd * (0.95 - flutter)), w2(base_x - tl * 0.55, -hd * 0.6), w2(base_x + 0.01 * self.length, -hd * 0.2)]
        xs = [q[0] for q in tail]
        ys = [q[1] for q in tail]
        bb = pygame.Rect(int(min(xs)) - 2, int(min(ys)) - 2, int(max(xs) - min(xs)) + 4, int(max(ys) - min(ys)) + 4)
        if bb.w > 0 and bb.h > 0:
            tl_s = pygame.Surface(bb.size, pygame.SRCALPHA)
            loc = [(q[0] - bb.left, q[1] - bb.top) for q in tail]
            pygame.draw.polygon(tl_s, (150, 138, 104, 175), loc)
            root = (w2(base_x, 0.0)[0] - bb.left, w2(base_x, 0.0)[1] - bb.top)
            for k in (1, 2, 3, 5, 6, 7):
                pygame.draw.line(tl_s, (100, 92, 66, 120), root, loc[k], 1)
            pygame.draw.polygon(tl_s, (90, 84, 60, 160), loc, 1)
            surf.blit(tl_s, bb)

        img = body if abs(zoom - 1.0) < 0.02 else pygame.transform.smoothscale(
            body, (max(1, int(body.get_width() * zoom)), max(1, int(body.get_height() * zoom))))
        r = img.get_rect(center=(int(center[0]), int(center[1])))
        surf.blit(img, r)

        # 胸びれ（体の手前、ゆらゆら）
        pf = 0.5 + 0.5 * math.sin(t * 5.0)
        a = w2(0.5 * self.length - 0.78 * 0.24 * self.length, -hd * 0.35)
        b = w2(0.5 * self.length - 0.78 * 0.24 * self.length - 0.12 * self.length, -hd * (0.75 + 0.15 * pf))
        cpt = w2(0.5 * self.length - 0.78 * 0.24 * self.length - 0.06 * self.length, -hd * (0.38 + 0.05 * pf))
        layer_pts = [a, b, cpt]
        pygame.draw.polygon(surf, (190, 180, 140), layer_pts)
        pygame.draw.polygon(surf, (110, 100, 70), layer_pts, 1)
        if outline_color is not None:
            pygame.draw.circle(surf, outline_color, (int(c[0] + e[0] * 0.5 * self.length * scale),
                                                    int(c[1] - e[1] * 0.5 * self.length * scale)), 3)
        del fx


# ---------------------------------------------------------------------------
# 画像スプライト版（ユーザー提供のヘラブナ画像を切り抜いたもの、assets/fish/）
# ---------------------------------------------------------------------------

def find_asset_dir() -> "Path | None":
    """assets/fish を探す。環境変数 THEAWASE_ASSETS、リポジトリ直下の順。"""
    import os
    from pathlib import Path

    cands = []
    env = os.environ.get("THEAWASE_ASSETS")
    if env:
        cands.append(Path(env) / "fish")
    here = Path(__file__).resolve()
    for up in here.parents[:5]:
        cands.append(up / "assets" / "fish")
    for c in cands:
        if (c / "hera_sprites.json").is_file():
            return c
    return None


class PhotoHeraArtist:
    """切り抜き画像で魚を描く。

    - 画像は頭が左・体軸が水平にそろえてある（tools/cut_fish_sprites.py）。
    - 姿勢ごとの絵（side: 通常, approach: 餌に寄る, suck: 口を開けて吸い込む）を状態と口の開きで重ねて切り替える。
    - 体の後半を縦の短冊に分け、尾柄から後ろを少しずつずらして体の曲げを出す。
      体側から見た尾の左右の振りは、尾びれの幅の伸び縮みとして見せる。
    - 右向きは左右反転し、仰角だけ回す（2D 鉛直面）。
    """

    POSES = ("side", "approach", "suck")
    STRIP = 4  # 短冊の幅（基準解像度の px）

    def __init__(self, length_m: float, asset_dir):
        import json

        self.length = length_m
        meta = json.loads((asset_dir / "hera_sprites.json").read_text())
        raw = {k: pygame.image.load(str(asset_dir / f"hera_{k}.png")) for k in self.POSES}
        try:
            raw = {k: v.convert_alpha() for k, v in raw.items()}
        except pygame.error:
            pass
        # 口先の高さをそろえて同じ大きさの画布に置く
        above = max(meta[k]["nose"][1] for k in self.POSES)
        below = max(meta[k]["height"] - meta[k]["nose"][1] for k in self.POSES)
        self.W = max(meta[k]["width"] for k in self.POSES)
        self.H = int(math.ceil(above + below))
        self.nose = (0.0, float(above))
        self.peduncle = int(np.mean([meta[k]["peduncle_x"] for k in self.POSES]))
        self.base = {}
        for k in self.POSES:
            c = pygame.Surface((self.W, self.H), pygame.SRCALPHA)
            c.blit(raw[k], (0, int(round(above - meta[k]["nose"][1]))))
            self.base[k] = c
        self._scaled: dict[tuple[str, int], pygame.Surface] = {}
        self._w = {"side": 1.0, "approach": 0.0, "suck": 0.0}
        self._t_last = None
        self._psi_last = None
        self._bend = 0.0

    def _get(self, pose: str, wpx: int) -> pygame.Surface:
        key = (pose, wpx)
        s = self._scaled.get(key)
        if s is None:
            h = max(1, int(round(self.H * wpx / self.W)))
            s = pygame.transform.smoothscale(self.base[pose], (wpx, h))
            self._scaled[key] = s
            if len(self._scaled) > 30:
                self._scaled.pop(next(iter(self._scaled)))
        return s

    def _update_weights(self, t: float, state: str, gape: float, gape_rest: float, gape_max: float):
        dt = 0.0 if self._t_last is None else max(0.0, min(t - self._t_last, 0.1))
        g = (gape - gape_rest) / max(gape_max - gape_rest, 1e-6)
        g = max(0.0, min(1.0, (g - 0.15) / 0.45))
        g = g * g * (3.0 - 2.0 * g)
        target = {"side": 1.0, "approach": 0.0, "suck": 0.0}
        if state in ("接近", "品定め", "吸い込み", "保持", "吐き出し"):
            target = {"side": 0.0, "approach": 1.0, "suck": 0.0}
        # 口の開きは物理の値そのもの（遅れなし）。姿勢の切り替えは 0.15 s ほどでなめらかに
        k = 1.0 - math.exp(-dt / 0.15) if dt > 0 else 1.0
        for p in ("side", "approach"):
            self._w[p] += (target[p] - self._w[p]) * k
        self._w["suck"] = g

    def draw(self, surf: pygame.Surface, center, psi: float, scale: float, t: float, swim: float = 0.3,
             state: str = "回遊", gape: float = 0.005, gape_rest: float = 0.005, gape_max: float = 0.015,
             outline_color=None) -> None:
        """center は魚の重心の画面座標。口先が重心から体軸方向に L/2 の点に来るように貼る。"""
        Lpx = self.length * scale
        wpx = max(16, int(round(Lpx / 4.0)) * 4)
        zoom = wpx / self.W
        self._update_weights(t, state, gape, gape_rest, gape_max)
        # 向きの変化率から体の曲げ（頭を下げながら曲がるとき尾が遅れてついてくる）
        if self._psi_last is not None and self._t_last is not None and t > self._t_last:
            dpsi = math.atan2(math.sin(psi - self._psi_last), math.cos(psi - self._psi_last))
            rate = dpsi / (t - self._t_last)
            self._bend += (max(-1.0, min(1.0, rate / 2.0)) - self._bend) * min(1.0, (t - self._t_last) / 0.2)
        self._psi_last, self._t_last = psi, t

        # 姿勢の重ね合わせ: 吸い込みの絵は口の開き g の重み、残り (1-g) を通常・接近で分ける。
        # 最も重い絵を不透明で敷き、ほかを重みに応じた透明度で重ねる（重ね絵の二重のひれを避ける）
        h = max(1, int(round(self.H * zoom)))
        g = self._w["suck"]
        wts = {"side": (1 - g) * (1 - self._w["approach"]), "approach": (1 - g) * self._w["approach"], "suck": g}
        order = sorted(wts, key=wts.get, reverse=True)
        comp = self._get(order[0], wpx)
        extra = [(k, wts[k] / max(wts[order[0]] + wts[k], 1e-6)) for k in order[1:] if wts[k] > 0.08]
        if extra:
            comp = comp.copy()
            for k, a in extra:
                s2 = self._get(k, wpx).copy()
                s2.set_alpha(int(255 * a))
                comp.blit(s2, (0, 0))

        # 体の曲げと尾の振り（短冊に分けてずらす）
        phase = t * (5.0 + 9.0 * swim)
        amp = (0.006 + 0.012 * swim) * wpx  # 縦方向のしなり（体側から見えるわずかな上下）
        bend_px = -0.05 * wpx * self._bend
        x0 = int(0.45 * wpx)
        xp = int(self.peduncle * zoom)
        stretch = 0.8 + 0.2 * abs(math.cos(phase))  # 尾の左右の振り → 尾びれの見かけの幅
        tail_w = wpx - xp
        new_tail_w = max(2, int(tail_w * stretch))
        margin = int(0.08 * wpx) + 2
        out = pygame.Surface((xp + new_tail_w + 2, h + 2 * margin), pygame.SRCALPHA)
        out.blit(comp, (0, margin), pygame.Rect(0, 0, x0, h))

        def dy(x: float) -> float:
            u = max(0.0, (x - x0) / max(wpx - x0, 1))
            return amp * u * u * math.sin(phase - 2.5 * u) + bend_px * u * u

        step = max(2, int(self.STRIP * zoom * 2))
        for x in range(x0, xp, step):
            w = min(step, xp - x)
            out.blit(comp, (x, margin + dy(x + 0.5 * w)), pygame.Rect(x, 0, w + 1, h))
        tail = pygame.transform.smoothscale(comp.subsurface(pygame.Rect(xp, 0, tail_w, h)), (new_tail_w, h))
        for x in range(0, new_tail_w, step):
            w = min(step, new_tail_w - x)
            out.blit(tail, (xp + x, margin + dy(xp + (x + 0.5 * w) / stretch)), pygame.Rect(x, 0, w + 1, h))

        # 向き: 画像は左向き。右向き（cos psi > 0）は左右反転
        facing_left = math.cos(psi) < 0.0
        nose = (self.nose[0] * zoom, self.nose[1] * zoom + margin)
        if not facing_left:
            out = pygame.transform.flip(out, True, False)
            nose = (out.get_width() - nose[0], nose[1])
        pitch = math.atan2(math.sin(psi), abs(math.cos(psi)))  # 頭上げが正
        deg = math.degrees(pitch) * (1.0 if not facing_left else -1.0)
        cx, cy = out.get_width() / 2, out.get_height() / 2
        vx, vy = nose[0] - cx, nose[1] - cy
        img = pygame.transform.rotozoom(out, deg, 1.0) if abs(deg) > 0.3 else out
        th = math.radians(deg)
        rvx = vx * math.cos(th) + vy * math.sin(th)
        rvy = -vx * math.sin(th) + vy * math.cos(th)
        e = (math.cos(psi), math.sin(psi))
        mx = center[0] + e[0] * 0.5 * Lpx
        my = center[1] - e[1] * 0.5 * Lpx
        r = img.get_rect(center=(int(round(mx - rvx)), int(round(my - rvy))))
        surf.blit(img, r)
        if outline_color is not None:
            pygame.draw.circle(surf, outline_color, (int(mx), int(my)), 3)


    def draw_closeup(self, surf: pygame.Surface, view: pygame.Rect, mouth_screen, psi: float, scale: float,
                     t: float, state: str = "回遊", gape: float = 0.005, gape_rest: float = 0.005,
                     gape_max: float = 0.015) -> None:
        """拡大図用: 口先が mouth_screen に来るように、view に入る部分だけを切り出して描く。

        拡大率が高いと魚全体は数千 px になるので、画面に入る範囲だけを回してから貼る。
        体の曲げは頭まわりには効かないので省く。scale は 64 段階ほどに丸めて縮小画像をキャッシュする。
        """
        self._update_weights(t, state, gape, gape_rest, gape_max)
        self._psi_last, self._t_last = psi, t
        Lpx = self.length * scale
        wpx = int(round(16 * 1.06 ** round(math.log(max(Lpx, 16) / 16.0) / math.log(1.06))))
        zoom = wpx / self.W
        g = self._w["suck"]
        pose = "suck" if g > 0.5 else ("approach" if self._w["approach"] > 0.5 else "side")
        key = ("closeup", pose, wpx)
        big = self._scaled.get(key)
        if big is None:
            for k in [k for k in self._scaled if k[0] == "closeup"]:
                del self._scaled[k]  # 大きい画像は 1 枚だけ持つ
            h = max(1, int(round(self.H * zoom)))
            big = pygame.transform.smoothscale(self.base[pose], (wpx, h))
            self._scaled[key] = big
        facing_left = math.cos(psi) < 0.0
        pitch = math.atan2(math.sin(psi), abs(math.cos(psi)))
        deg = math.degrees(pitch) * (1.0 if not facing_left else -1.0)
        th = math.radians(deg)
        # 画面上の「口先 → 拡大図の中心」を、回転・反転を戻した画像座標へ
        cx, cy = view.center
        dx, dy = cx - mouth_screen[0], cy - mouth_screen[1]
        ux = dx * math.cos(th) - dy * math.sin(th)
        uy = dx * math.sin(th) + dy * math.cos(th)
        if not facing_left:
            ux = -ux
        sx = self.nose[0] * zoom + ux
        sy = self.nose[1] * zoom + uy
        D = int(math.hypot(view.w, view.h)) + 4
        crop = pygame.Surface((D, D), pygame.SRCALPHA)
        crop.blit(big, (int(round(D / 2 - sx)), int(round(D / 2 - sy))))
        if not facing_left:
            crop = pygame.transform.flip(crop, True, False)
        if abs(deg) > 0.3:
            crop = pygame.transform.rotate(crop, deg)
        surf.blit(crop, crop.get_rect(center=view.center))


def make_artist(length_m: float, depth_m: float):
    """画像があれば画像スプライト、なければ手続き生成の絵を使う。"""
    d = find_asset_dir()
    if d is not None:
        try:
            return PhotoHeraArtist(length_m, d)
        except (pygame.error, OSError, KeyError, ValueError):
            pass
    return HeraArtist(length_m, depth_m)
