"""TheAwase ゲーム本体（pygame-ce）。

操作:
    マウスの上下      竿を立てる／寝かせる（画面の上へ動かすほど竿が立つ）
    素早く上へ        アワセ
    Tab              水中ビューの表示／非表示（隠すとウキだけで勝負する「本番」）
    R                打ち返し（エサを付け直す）
    P / Space        一時停止
    F                フルスクリーン切り替え
    H                操作説明の表示切り替え
    Esc / Q          終了

    theawase                         # 起動
    theawase --params my.yaml        # 物理パラメータを重ねがけ
    theawase --hide-underwater       # 本番モードで起動
"""

from __future__ import annotations

import argparse
import os
import sys
import time

import pygame

from theawase.core.params import CoreParams, load_params
from theawase.game import fonts
from theawase.game.render import SUBTEXT, TEXT, FloatProfile, FloatView, OverviewView, UnderwaterView, text
from theawase.game.session import GameSession, Phase, SessionConfig

WINDOW = (1280, 720)
OVERVIEW_H = 210
RESULT_COLOR = {
    "hooked": (120, 240, 140), "self_hooked": (200, 220, 140), "foul": (240, 200, 100),
    "tippet_break": (250, 110, 90), "line_break": (250, 110, 90),
}

HELP_LINES = [
    "マウスを上へ動かすと竿が立つ。素早く上げるとアワセ。",
    "ウキのトップの動き（ナジミ・サワリ・アタリ）を読んで合わせる。",
    "Tab: 水中ビュー切替　R: 打ち返し　P: 一時停止　F: 全画面　H: 説明　Esc: 終了",
]


class DemoBot:
    """動作確認用の自動アワセ（--demo）。魚がエサを吸い込んだら少し待って竿を立てる。"""

    def __init__(self, delay: float = 0.15, d_angle: float = 0.14, duration: float = 0.08):
        self.delay, self.d_angle, self.duration = delay, d_angle, duration
        self.t_cap = None
        self.t_lift = None

    def angle(self, session: GameSession) -> float:
        w = session.world
        rest = session.rest_angle
        if session.phase is Phase.RESULT:
            self.t_cap = self.t_lift = None
            return rest
        if self.t_cap is None and any(e.kind == "capture" for e in w.events):
            self.t_cap = next(e.t for e in w.events if e.kind == "capture")
        if self.t_cap is not None and self.t_lift is None and w.t >= self.t_cap + self.delay:
            self.t_lift = w.t
        if self.t_lift is None:
            return rest
        u = min((w.t - self.t_lift) / self.duration, 1.0)
        return rest + self.d_angle * u


class App:
    def __init__(self, session: GameSession, show_underwater: bool = True, sensitivity: float = 600.0):
        self.session = session
        self.show_underwater = show_underwater
        self.sensitivity = sensitivity  # px/rad
        self.show_help = True
        self.paused = False
        flags = pygame.SCALED | pygame.RESIZABLE
        self.screen = pygame.display.set_mode(WINDOW, flags)
        pygame.display.set_caption("TheAwase — ヘラブナのアワセ")
        p = session.world.params
        self.profile = FloatProfile(p.float)
        self.float_view = FloatView(pygame.Rect(0, 0, 640, WINDOW[1] - OVERVIEW_H), self.profile)
        self.overview = OverviewView(pygame.Rect(0, WINDOW[1] - OVERVIEW_H, 640, OVERVIEW_H))
        self.underwater = UnderwaterView(pygame.Rect(640, 0, 640, WINDOW[1]), p)
        self._layout()
        self.ref_y = WINDOW[1] - 40  # この高さが既定の竿角
        pygame.mouse.set_pos((WINDOW[0] // 4, self.ref_y))
        self._round_seen = session.round_no
        self.fps = 0.0
        self.rt_ratio = 1.0
        # 起動直後はマウスの位置が分からないので、竿を既定角まで下ろすまで入力を使わない
        self.armed = abs(self.mouse_angle() - session.rest_angle) <= session.cfg.reset_tolerance

    def _layout(self) -> None:
        w = 640 if self.show_underwater else WINDOW[0]
        self.float_view.set_rect(pygame.Rect(0, 0, w, WINDOW[1] - OVERVIEW_H))
        self.overview.rect = pygame.Rect(0, WINDOW[1] - OVERVIEW_H, w, OVERVIEW_H)
        self.overview.reset()

    # ------------------------------------------------------------------
    def mouse_angle(self) -> float:
        _, my = pygame.mouse.get_pos()
        return self.session.rest_angle + (self.ref_y - my) / self.sensitivity

    def handle_event(self, ev) -> bool:
        if ev.type == pygame.QUIT:
            return False
        if ev.type == pygame.KEYDOWN:
            k = ev.key
            if k in (pygame.K_ESCAPE, pygame.K_q):
                return False
            if k == pygame.K_TAB:
                self.show_underwater = not self.show_underwater
                self._layout()
            elif k == pygame.K_r:
                self.session.recast()
            elif k in (pygame.K_p, pygame.K_SPACE):
                self.paused = not self.paused
            elif k == pygame.K_h:
                self.show_help = not self.show_help
            elif k == pygame.K_f:
                pygame.display.toggle_fullscreen()
        return True

    def update(self, dt: float, angle: float) -> None:
        if self.paused:
            return
        t_sim0 = self.session.world.t
        self.session.update(dt, angle)
        if self.session.round_no != self._round_seen:
            self._round_seen = self.session.round_no
            self.float_view.reset()
            self.overview.reset()
            self.underwater.reset()
        elif dt > 0:
            self.rt_ratio = 0.9 * self.rt_ratio + 0.1 * ((self.session.world.t - t_sim0) / dt)

    # ------------------------------------------------------------------
    def draw(self) -> None:
        s = self.session
        snap = s.snapshot
        scr = self.screen
        scr.fill((0, 0, 0))
        self.float_view.draw(scr, snap, line_to=snap.rod_tip)
        self.overview.draw(scr, snap, s.world, show_fish=self.show_underwater)
        if self.show_underwater:
            self.underwater.draw(scr, snap, s.world)
            pygame.draw.line(scr, (0, 0, 0), (640, 0), (640, WINDOW[1]), 2)
        self._draw_hud(scr)
        pygame.display.flip()

    def _draw_rod_meter(self, scr) -> None:
        """手元の竿角（プレイヤー自身の手の位置。タイミングの表示ではない）。"""
        s = self.session
        lo, hi = s.angle_limits
        r = pygame.Rect(16, 110, 10, self.float_view.rect.h - 150)
        pygame.draw.rect(scr, (40, 50, 50), r)
        a = s.world.rod.hand_angle
        u = (a - lo) / (hi - lo)
        y = r.bottom - u * r.h
        y_rest = r.bottom - (s.rest_angle - lo) / (hi - lo) * r.h
        pygame.draw.line(scr, (120, 140, 140), (r.left - 4, y_rest), (r.right + 4, y_rest), 1)
        pygame.draw.rect(scr, (220, 200, 150), pygame.Rect(r.left - 3, int(y) - 3, r.w + 6, 6))
        text(scr, "竿", (r.centerx, r.top - 4), 13, SUBTEXT, anchor="midbottom")

    def _draw_hud(self, scr) -> None:
        s = self.session
        fv = self.float_view.rect
        text(scr, "TheAwase", (12, 10), 22, TEXT)
        rate = f"{100 * s.hits / s.attempts:.0f}%" if s.attempts else "-"
        text(scr, f"{s.round_no + 1} 投目　アワセ {s.attempts} 回　口掛かり {s.hits}（{rate}）", (12, 40), 15, TEXT)
        sc = s.score
        miss_line = "　".join(f"{k} {sc[key]}" for k, key in (("空振り", "miss"), ("すっぽ抜け", "slipped"), ("浅掛かり", "shallow"),
                                                              ("スレ", "foul"), ("切れ", "tippet_break")) if sc[key])
        if miss_line:
            text(scr, miss_line, (12, 62), 13, SUBTEXT)
        if s.baits_left() == 0 and s.phase is Phase.FISHING:
            text(scr, "エサがなくなった。R で打ち返し", (fv.centerx, fv.top + 90), 18, (250, 220, 140), anchor="center")
        self._draw_rod_meter(scr)

        if s.phase is Phase.RESULT and s.result is not None:
            res = s.result
            col = RESULT_COLOR.get(res.kind, (230, 230, 230))
            box = pygame.Rect(0, 0, min(fv.w - 60, 560), 70 + 22 * len(res.details) + 30)
            box.center = (fv.centerx, fv.top + 150 + box.h // 2 - 40)
            panel = pygame.Surface(box.size, pygame.SRCALPHA)
            panel.fill((0, 0, 0, 150))
            scr.blit(panel, box)
            text(scr, res.title, (box.centerx, box.top + 10), 30, col, anchor="midtop")
            text(scr, res.subtitle, (box.centerx, box.top + 48), 15, SUBTEXT, anchor="midtop")
            y = box.top + 74
            for d in res.details:
                text(scr, d, (box.centerx, y), 14, TEXT, anchor="midtop")
                y += 22
            waiting = s.world.t - s.result_t >= s.cfg.result_hold
            text(scr, "竿を下ろすと打ち返し" if waiting else "", (box.centerx, box.bottom - 24), 14, (250, 220, 140), anchor="midtop")
        elif s.phase is Phase.AWASE:
            text(scr, "アワセ！", (fv.centerx, fv.top + 110), 26, (250, 240, 200), anchor="center")

        if not self.armed:
            text(scr, "マウスを画面の下のほうへ動かして竿を構えてください", (fv.centerx, fv.top + 130), 18, (250, 220, 140), anchor="center")
        if self.paused:
            text(scr, "一時停止中（P で再開）", (fv.centerx, fv.centery), 24, (250, 250, 250), anchor="center")
        if self.show_help:
            ov = self.overview.rect
            y = ov.bottom - 8 - 17 * len(HELP_LINES)
            for ln in HELP_LINES:
                text(scr, ln, (ov.right - 10, y), 12, SUBTEXT, anchor="topright")
                y += 17
        slow = " 処理落ち" if self.rt_ratio < 0.9 and not self.paused else ""
        text(scr, f"{self.fps:.0f} fps  実時間比 {self.rt_ratio:.2f}{slow}", (fv.right - 40, 12), 12, SUBTEXT, anchor="topright")

    # ------------------------------------------------------------------
    def run(self, max_frames: int | None = None, screenshot: str | None = None, demo: DemoBot | None = None,
            fixed_dt: float | None = None, screenshot_at: list[int] | None = None) -> None:
        clock = pygame.time.Clock()
        frame = 0
        last = time.perf_counter()
        running = True
        while running:
            for ev in pygame.event.get():
                running = self.handle_event(ev) and running
            now = time.perf_counter()
            dt = fixed_dt if fixed_dt is not None else now - last
            last = now
            if demo:
                angle = demo.angle(self.session)
            else:
                angle = self.mouse_angle()
                if not self.armed:
                    self.armed = abs(angle - self.session.rest_angle) <= self.session.cfg.reset_tolerance
                    angle = self.session.rest_angle
            self.update(dt, angle)
            self.draw()
            clock.tick(60 if fixed_dt is None else 0)
            self.fps = clock.get_fps()
            frame += 1
            if screenshot and screenshot_at and frame in screenshot_at:
                root, ext = os.path.splitext(screenshot)
                pygame.image.save(self.screen, f"{root}_{frame:05d}{ext or '.png'}")
            if max_frames is not None and frame >= max_frames:
                running = False
        if screenshot and not screenshot_at:
            pygame.image.save(self.screen, screenshot)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="TheAwase: ヘラブナのアワセ特化ゲーム")
    ap.add_argument("--params", nargs="*", default=[], help="物理パラメータ YAML / JSON（複数指定で後のものが優先）")
    ap.add_argument("--seed", type=int, default=None, help="乱数シード（省略時は時刻から）")
    ap.add_argument("--hide-underwater", action="store_true", help="水中ビューを隠して起動（本番モード）")
    ap.add_argument("--sensitivity", type=float, default=600.0, help="マウス感度: 竿 1 rad あたりの移動量 [px]（小さいほど敏感）")
    # 動作確認用
    ap.add_argument("--demo", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--frames", type=int, default=None, help=argparse.SUPPRESS)
    ap.add_argument("--fixed-dt", type=float, default=None, help=argparse.SUPPRESS)
    ap.add_argument("--screenshot", default=None, help=argparse.SUPPRESS)
    ap.add_argument("--screenshot-at", type=int, nargs="*", default=None, help=argparse.SUPPRESS)
    a = ap.parse_args(argv)

    params = load_params(*a.params) if a.params else CoreParams()
    seed = a.seed if a.seed is not None else int(time.time()) % 100000
    pygame.init()
    session = GameSession(params, SessionConfig(), seed=seed)
    app = App(session, show_underwater=not a.hide_underwater, sensitivity=a.sensitivity)
    try:
        app.run(max_frames=a.frames, screenshot=a.screenshot, demo=DemoBot() if a.demo else None,
                fixed_dt=a.fixed_dt, screenshot_at=a.screenshot_at)
    finally:
        pygame.quit()
    return 0


if __name__ == "__main__":
    sys.exit(main())
