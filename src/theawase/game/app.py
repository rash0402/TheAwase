"""TheAwase ゲーム本体（pygame-ce）。

操作:
    マウスの上下      竿を立てる／寝かせる（画面の上へ動かすほど竿が立つ）
    マウスの左右      竿を左右に振る（右へ動かすと釣り人から見て右へ）
    素早く上へ        アワセ（斜め上でも合わせになる。横だけ・下げる・戻すだけではならない）
    ← →              動かすバーを選ぶ（活性・吸込・咥え）
    ↑ ↓              選んだバーを上げる／下げる
    Tab              水中ビューの表示／非表示（隠すとウキだけで勝負する「本番」）
    Space / R        回収して打ち返し（毎回新しいエサが付く）
    P                一時停止
    B                iPhone アプリ（Bluetooth、振動つき）とマウスを切り替え
    C                iPhone のブラウザで操作する方式とマウスを切り替え
    F                フルスクリーン切り替え
    H                操作説明の表示切り替え
    Esc / Q          終了

    theawase                         # 起動
    theawase --params my.yaml        # 物理パラメータを重ねがけ
    theawase --hide-underwater       # 本番モードで起動
    theawase --phone-app             # 専用の iPhone アプリを竿にして起動
    theawase --phone                 # iPhone のブラウザを竿にして起動
"""

from __future__ import annotations

import argparse
import math
import os
import sys
import time

import pygame

from theawase.core.params import CoreParams, load_params
from theawase.game import fonts
from theawase.game.render import SUBTEXT, TEXT, CatchShow, FloatProfile, FloatView, OverviewView, UnderwaterView, text
from theawase.game.camera3d import yaw_text
from theawase.game.config import InputConfig, load_game_config
from theawase.game.phone import PhoneRod, PhoneStream, PhoneView
from theawase.game.pointer import PointerRod
from theawase.game.replay import ReplayRecorder
from theawase.game.session import GameSession, Phase, SessionConfig
from theawase.game.tailscale import is_tailscale_address


def build_label() -> str:
    """動いているコードの版（ブランチ・コミット）。別のブランチで遊んでいた取り違えを防ぐため画面と起動時に出す。"""
    import subprocess
    from pathlib import Path

    root = Path(__file__).resolve().parents[3]
    try:
        def git(*args):
            return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, timeout=2).stdout.strip()
        commit, branch = git("rev-parse", "--short", "HEAD"), git("rev-parse", "--abbrev-ref", "HEAD")
        dirty = "+変更あり" if git("status", "--porcelain", "--untracked-files=no") else ""
        return f"{branch} {commit}{dirty}" if commit else "版不明"
    except Exception:
        return "版不明"

WINDOW = (1280, 720)
OVERVIEW_H = 170
RESULT_COLOR = {
    "hooked": (120, 240, 140), "self_hooked": (200, 220, 140), "foul": (240, 200, 100),
    "tippet_break": (250, 110, 90), "line_break": (250, 110, 90),
}

HELP_LINES = [
    "マウス上下: 竿を立てる・下げる",
    "マウス左右: 竿を左右に振る",
    "素早く上げるとアワセ（斜め上も可、横だけは不可）",
    "トップの動き（ナジミ・サワリ・アタリ）を読む",
    "←→: 左のバーを選ぶ　↑↓: 上げ下げ",
    "Space: 回収→打ち返し",
    "Tab: 水中ビュー　O: 全体図　P: 一時停止",
    "B: iPhone アプリで操作　C: iPhone のブラウザで操作",
    "F: 全画面　H: 説明　Esc: 終了",
]
PHONE_HELP_LINES = [
    "iPhone の上端を竿先に見立てて持つ",
    "素早く立てるとアワセ（斜め上も可、横だけは不可）",
    "iPhone の長押し: 打ち返し・構え直し",
    "トップの動き（ナジミ・サワリ・アタリ）を読む",
    "←→: 左のバーを選ぶ　↑↓: 上げ下げ",
    "Tab: 水中ビュー　O: 全体図　P: 一時停止",
    "{key}: マウスで操作　F: 全画面　H: 説明　Esc: 終了",
]
# 結果 → 手に返す振動（phone_ble.HAPTICS）。空振りは何も返さない（竿が軽いまま、が空振りの手応え）
RESULT_FEEL = {"hooked": "catch", "slipped": "slip", "shallow": "slip", "tippet_break": "snap", "line_break": "snap",
               "foul": "heavy", "self_hooked": "heavy"}
EVENT_FEEL = {k: RESULT_FEEL[k] for k in ("slipped", "shallow", "foul")}
# 接続の段階（phone_server.STAGES）ごとに、いまの状態と次にすること
PHONE_STAGE = {
    "none": ("iPhone からまだ何も届いていません", "下の手順 1 から。届かないときは README の「つながらないとき」"),
    "tcp": ("iPhone は Mac に届いています（ページはまだ）", "警告を越えて進む。進めなければ Safari で開く"),
    "page": ("ページは送りましたが、返事がありません", "このまま変わらなければ Safari で開く"),
    "open": ("iPhone とつながりました", "iPhone で「はじめる」を押してください"),
    "ask": ("傾きの許可を待っています", "許可の窓が出なければ Safari で開く"),
    "denied": ("傾きの利用が許可されていません", "Safari を終了して開き直し、「許可」を選ぶ"),
    "silent": ("許可されましたが、傾きが届きません", "iPhone のページを開き直す。だめなら Safari で開く"),
    "ready": ("接続が切れました", "iPhone の画面を確かめてください"),
}
# 専用アプリ（Bluetooth）の段階（phone_ble）
APP_STAGE = {
    "starting": ("Bluetooth を準備しています", "Mac が Bluetooth の許可を尋ねたら「許可」を選ぶ"),
    "scan": ("iPhone のアプリを探しています", "iPhone で「TheAwase 竿」を開いてください"),
    "link": ("iPhone を見つけました。つないでいます", "変わらなければ iPhone のアプリを開き直す"),
    "ready": ("接続が切れました", "iPhone のアプリを画面に出してください"),
    "old": ("iPhone のアプリの版が合いません", "ios/README.md の手順 2 で、アプリを入れ直してください"),
    "off": ("Mac の Bluetooth が使えません", "Bluetooth を入れ、B キーを 2 回押す"),
    "denied": ("Bluetooth の利用が許可されていません", "下の「許可のしかた」のあと、B キーを 2 回押す"),
    "missing": ("Bluetooth 用の部品 bleak がありません", "pip install -e . のあと、ゲームを起動し直す"),
    "crash": ("Bluetooth の処理が止まりました", "macOS 標準の「ターミナル」からゲームを起動し直す"),
}
APP_STEPS = [
    "1. Mac と iPhone の Bluetooth を入れる（ペアリングは不要）",
    "2. iPhone で「TheAwase 竿」を開き、Bluetooth を許可",
    "3. 上端を画面へ向けて、竿のように持って止める",
    "許可のしかた: システム設定 → プライバシーとセキュリティ →",
    "Bluetooth で、ゲームを起動したアプリ（ターミナルなど）を入れる",
]
PHONE_STEPS = [
    "1. 同じ Wi-Fi で、カメラで QR を読む（または Safari に入力）",
    "2. 警告が出たら「詳細を表示」→「このWebサイトを閲覧」",
    "3. 「はじめる」を押し、動作と方向へのアクセスを許可",
    "4. 上端を画面へ向けて、竿のように持って止める",
]


def qr_surface(url: str, size: int = 200):
    """URL の QR コードの画像。segno がなければ None（アドレスを手で打つ）。"""
    try:
        import segno
    except ImportError:
        return None
    m = [list(row) for row in segno.make(url, micro=False).matrix_iter(border=4)]
    scale = max(size // len(m), 1)
    surf = pygame.Surface((len(m) * scale, len(m) * scale))
    surf.fill((255, 255, 255))
    for j, row in enumerate(m):
        for i, dark in enumerate(row):
            if dark:
                surf.fill((0, 0, 0), pygame.Rect(i * scale, j * scale, scale, scale))
    return surf


class DemoBot:
    """動作確認用の自動アワセ（--demo）。魚がエサを吸い込んだら少し待って竿を立てる。"""

    def __init__(self, delay: float = 0.15, d_angle: float = 0.3, duration: float = 0.15):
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


class PhoneInput:
    """iPhone の操作一式: 受信サーバ・標本の読み出し・竿の角度。"""

    def __init__(self, cfg: InputConfig, host: str | None = None, clock=time.perf_counter, use_serve: bool = False,
                 app: bool = False):
        self.clock = clock
        self.stream = PhoneStream(cfg.phone_delay)
        self.rod = PhoneRod(cfg.phone_gain, cfg.phone_band)
        if app:
            from theawase.game.phone_ble import BleLink

            self.server = BleLink(self.stream)
        else:
            from theawase.game.phone_server import PhoneServer

            self.server = PhoneServer(self.stream, host, int(cfg.phone_port), clock=clock, use_serve=use_serve)
        self.connected = False

    def poll(self, dt: float) -> list[str]:
        """毎フレーム呼ぶ。竿の角度を進め、iPhone のボタン操作を返す。つながり直したら構えから始める。"""
        d = self.stream.read(self.clock())
        if d is None:
            self.connected = False
        else:
            if not self.connected:
                self.connected = True
                self.rod.request_arm(recalibrate=True)
            self.rod.update(dt, d)
        return self.stream.take_commands()


class App:
    def __init__(self, session: GameSession, show_underwater: bool = True, sensitivity: float = 350.0,
                 rest_band: float = 14.0, yaw_sensitivity: float = 350.0, yaw_band: float = 14.0,
                 show_overview: bool = False, phone_factory=None, app_factory=None):
        self.session = session
        # iPhone の受信を始める関数（B・C キーで初めて使うときに呼ぶ）。"app" は専用アプリ、"web" はブラウザ
        self.phone_factories = {"app": app_factory, "web": phone_factory}
        self.phones: dict[str, PhoneInput] = {}
        self.phone: PhoneInput | None = None  # いま使っている（最後に使った）もの
        self.use_phone = False
        self.phone_error = ""
        self.replay = ReplayRecorder()
        self._felt: set[str] = set()  # この合わせで、もう手に返した結果
        self._armed_seen = False
        self._qr = None
        self.show_overview = show_overview  # 全体図（既定は出さず、ウキの画面を縦いっぱいに使う。O キーで切り替え）
        self.show_underwater = show_underwater
        self.pointer = PointerRod(sensitivity, rest_band, yaw_sensitivity, yaw_band)
        self.show_help = True
        self.bar = 0  # ↑↓ で動かすバー（0 = 活性, 1 = 吸込, 2 = 咥え）
        self.paused = False
        self.pause_on_focus_loss = True
        flags = pygame.SCALED | pygame.RESIZABLE
        self.screen = pygame.display.set_mode(WINDOW, flags)
        pygame.display.set_caption("TheAwase — ヘラブナのアワセ")
        p = session.world.params
        self.profile = FloatProfile(p.float)
        self.float_view = FloatView(pygame.Rect(0, 0, 640, WINDOW[1] - OVERVIEW_H), self.profile)
        self.overview = OverviewView(pygame.Rect(0, WINDOW[1] - OVERVIEW_H, 640, OVERVIEW_H))
        self.underwater = UnderwaterView(pygame.Rect(640, 0, 640, WINDOW[1]), p)
        self._layout()
        pygame.mouse.set_pos((WINDOW[0] // 4, WINDOW[1] - 40))
        self._round_seen = session.round_no
        self.fps = 0.0
        self.rt_ratio = 1.0
        self.build = build_label()
        # 起動直後はマウスの位置が分からないので、竿を既定角まで下ろすまで入力を使わない
        self._try_arm()

    def _layout(self) -> None:
        w = 640 if self.show_underwater else WINDOW[0]
        oh = OVERVIEW_H if self.show_overview else 0
        self.float_view.set_rect(pygame.Rect(0, 0, w, WINDOW[1] - oh))
        self.overview.rect = pygame.Rect(0, WINDOW[1] - oh, w, oh)
        self.overview.reset()

    # ------------------------------------------------------------------
    ARM_ZONE = 0.5  # マウスが画面の高さのこの割合より下にあれば構えられる

    def _try_arm(self) -> bool:
        """マウスが画面の下半分にあれば構えを頼む。手が止まったところを既定の竿角として構える（竿が跳ねないように）。"""
        mx, my = pygame.mouse.get_pos()
        if my >= WINDOW[1] * self.ARM_ZONE:
            self.pointer.request_arm()
        elif self.pointer.pending:
            self.pointer.disarm()  # 下半分から出たら待ち直し
        return self.armed

    @property
    def armed(self) -> bool:
        return self.phone.rod.armed if self.use_phone else self.pointer.armed

    @property
    def phone_waiting(self) -> bool:
        """iPhone の操作を選んだが、まだつながっていない（切れた）。その間は時間を止める。"""
        return self.use_phone and not self.phone.connected

    def toggle_phone(self, kind: str = "web") -> None:
        """マウスと iPhone の操作を切り替える（別の方式の iPhone からは、そのまま乗り換える）。

        どれも、手が止まって構えるまで竿は動かない。
        """
        self.set_paused(False)
        if self.use_phone:
            self.use_phone = False
            self.phone.server.show(PhoneView("mouse", "マウスで操作中です（ゲームで同じキーを押すと戻ります）"))
            if self.phone is self.phones.get(kind):
                self.pointer.disarm()
                self._try_arm()
                return
        phone = self.phones.get(kind)
        if phone is not None and phone.server.dead:  # 許可や Bluetooth の入れ忘れを直した後のやり直し
            self.phones.pop(kind).server.close()
            phone = None
        factory = self.phone_factories[kind]
        if phone is None and factory is not None:
            try:
                phone = self.phones[kind] = factory()
                if kind == "web":
                    print(f"iPhone の Safari で開くアドレス: {phone.server.url}")
            except (RuntimeError, OSError) as exc:
                self.phone_error = str(exc)
                print(f"iPhone の操作を始められません: {exc}", file=sys.stderr)
        if phone is None:
            self.pointer.disarm()
            self._try_arm()
            return
        self.phone, self._qr = phone, None
        self.phone_error = ""
        self.use_phone = True
        phone.stream.take_commands()  # 使っていない間に押されたボタンは捨てる
        phone.rod.request_arm(recalibrate=True)

    def close(self) -> None:
        for ph in self.phones.values():
            ph.server.close()

    def _recast(self) -> None:
        self.session.recast()
        self.set_paused(False)
        # 新しい投の竿は既定角から始まるので、手が構えに戻って止まるまで入力を使わない
        if self.use_phone:
            self.phone.rod.request_arm()
        else:
            self.pointer.disarm()
            self._try_arm()

    def _phone_view(self) -> PhoneView:
        """iPhone の画面に出す状態。魚の様子は載せない（アタリはウキだけで読む）。"""
        s, ph = self.session, self.phone
        phase, text, outcome = "fishing", "", ""
        if self.paused:
            phase, text = "paused", "一時停止中"
        elif s.phase is Phase.RESULT and s.result is not None:
            phase, text, outcome = "result", f"{s.result.title}\n{s.result.subtitle}", s.result.kind
        elif not ph.rod.armed:
            phase, text = "arming", ph.rod.hint
        elif s.phase is Phase.AWASE:
            phase = "awase"
        elif s.baits_left() == 0:
            text = "回収して打ち返してください"
        elif ph.server.kind == "web":
            text = "ウキを見て、アタリで立てる"
        return PhoneView(phase, text, outcome, s.hits, s.attempts)

    def _phone_haptics(self, phase0: Phase, armed0: bool) -> None:
        """本人の動作と、合わせた後の結果だけを手に返す。アタリを知らせると正解の合図になってしまう。

        すっぽ抜け・スレは、結果の確定（合わせから 0.8 s）を待たず、物理でそれが起きた時に返す。空振りは何も返さない。
        """
        s, send = self.session, self.phone.server.haptic
        if self.phone.rod.armed and not armed0 and s.phase is Phase.FISHING:
            send("armed")
        if phase0 is Phase.FISHING and s.phase is Phase.AWASE:
            send("strike")
            self._felt = set()
        names = []
        if s.phase is Phase.AWASE:
            names = [EVENT_FEEL.get(e.kind) for e in s.world.events if e.t >= s.awase_t]
        elif phase0 is not Phase.RESULT and s.phase is Phase.RESULT and s.result is not None:
            if phase0 is Phase.FISHING:
                self._felt = set()
            names = [RESULT_FEEL.get(s.result.kind)]
        for name in names:
            if name is not None and name not in self._felt:
                self._felt.add(name)
                send(name)

    def _phone_replay(self, phase0: Phase) -> None:
        """直前の数秒を録っておき、結果が決まった時にだけ iPhone へ渡す。水中は答えなので、合わせる前には送らない。"""
        s = self.session
        if phase0 is Phase.RESULT:
            return
        self.replay.feed(s)
        if s.phase is Phase.RESULT:
            data = self.replay.encode(s)
            if data is not None:
                self.phone.server.show(self._phone_view())  # 結果を先に出す
                self.phone.server.replay(data)

    def _phone_input(self, dt: float) -> tuple[float, float]:
        ph = self.phone
        for c in ph.poll(dt):
            if c == "recast":
                self._recast()
            elif c == "rearm":
                ph.rod.request_arm(recalibrate=True)
        s = self.session
        ph.server.show(self._phone_view())
        if self.paused or not ph.connected:
            return s.world.rod.hand_angle, s.yaw
        if not ph.rod.armed:
            return s.rest_angle, 0.0
        return s.rest_angle + ph.rod.angle, ph.rod.yaw

    def rod_input(self, dt: float = 0.0) -> tuple[float, float]:
        """入力元 → (竿の仰角, 左右の振り)。別の入力元はここで切り替える。"""
        if self.use_phone:
            return self._phone_input(dt)
        if self.paused:
            return self.session.world.rod.hand_angle, self.session.yaw
        mx, my = pygame.mouse.get_pos()
        w, h = WINDOW  # マウスの座標は論理画面（全画面でも同じ）
        pinned = not pygame.mouse.get_focused() or my >= h - 2 or my <= 1 or mx <= 1 or mx >= w - 2
        if not self.armed:
            self._try_arm()
            self.pointer.track(dt, mx, my, self.session.yaw, pinned)  # 手が止まれば、そこで構える
            if not self.armed:
                return self.session.rest_angle, 0.0
        else:
            self.pointer.track(dt, mx, my, self.session.yaw, pinned)
        return self.session.rest_angle + self.pointer.angle(my), self.pointer.yaw(mx)

    def set_paused(self, paused: bool) -> None:
        """一時停止・再開。停止中に動いたマウスの分は竿に入れない。"""
        if paused == self.paused:
            return
        self.paused = paused
        if self.use_phone:
            if not paused:  # 停止中に置いた・持ち替えた iPhone で竿が跳ねないよう、構えからやり直す
                self.phone.rod.request_arm(recalibrate=True)
        elif paused:
            self.pointer.suspend(*pygame.mouse.get_pos())
        else:
            self.pointer.resume(*pygame.mouse.get_pos())

    def handle_event(self, ev) -> bool:
        if ev.type == pygame.QUIT:
            return False
        if ev.type == pygame.WINDOWFOCUSLOST and self.pause_on_focus_loss and not self.use_phone:
            self.set_paused(True)  # 窓の外で動かしたマウスが、戻った瞬間に合わせになるのを防ぐ
        if ev.type == pygame.KEYDOWN:
            k = ev.key
            if k in (pygame.K_ESCAPE, pygame.K_q):
                return False
            if k == pygame.K_TAB:
                self.show_underwater = not self.show_underwater
                self._layout()
            elif k in (pygame.K_SPACE, pygame.K_r):
                self._recast()
            elif k == pygame.K_b:
                self.toggle_phone("app")
            elif k == pygame.K_c:
                self.toggle_phone("web")
            elif k == pygame.K_n and self.phone_waiting and self.phone.server.kind == "web":
                self.phone.server.next_host()
                self._qr = None
            elif k == pygame.K_p:
                self.set_paused(not self.paused)
            elif k in (pygame.K_UP, pygame.K_DOWN):
                s, sign = self.session, 1 if k == pygame.K_UP else -1
                if self.bar == 0:
                    s.set_activity(s.activity + sign * s.cfg.activity_step)
                elif self.bar == 1:
                    s.set_intake_time(s.intake_time + sign * s.cfg.intake_time_step)
                else:
                    s.set_hold_time(s.hold_time + sign * s.cfg.hold_time_step)
            elif k in (pygame.K_LEFT, pygame.K_RIGHT):
                self.bar = max(self.bar - 1, 0) if k == pygame.K_LEFT else min(self.bar + 1, 2)
            elif k == pygame.K_h:
                self.show_help = not self.show_help
            elif k == pygame.K_o:
                self.show_overview = not self.show_overview
                self._layout()
            elif k == pygame.K_f:
                pygame.display.toggle_fullscreen()
        return True

    def update(self, dt: float, angle: float, yaw: float = 0.0) -> None:
        if self.paused or self.phone_waiting:
            return
        t_sim0, phase0 = self.session.world.t, self.session.phase
        self.session.update(dt, angle, yaw)
        res = self.session.result
        if self.use_phone:
            self._phone_haptics(phase0, self._armed_seen)
            self._armed_seen = self.phone.rod.armed
            if self.phone.server.kind == "app":
                self._phone_replay(phase0)
        if res is not None and res.kind == "hooked" and self.float_view.show is None:
            snap = self.session.snapshot
            self.float_view.celebrate(CatchShow(self.session.world.params, snap.t, self.session.hits,
                                                seed=self.session.round_no, yaw=res.awase_yaw), snap.float_top[0])
        if self.session.round_no != self._round_seen:
            self._round_seen = self.session.round_no
            self.float_view.reset()
            self.overview.reset()
            self.underwater.reset()
        elif dt > 0 and not self.session.landed:
            self.rt_ratio = 0.9 * self.rt_ratio + 0.1 * ((self.session.world.t - t_sim0) / dt)

    # ------------------------------------------------------------------
    def draw(self) -> None:
        s = self.session
        snap = s.snapshot
        scr = self.screen
        scr.fill((0, 0, 0))
        self.float_view.draw(scr, snap, line_len=s.world.main_line.rest_length)
        if self.show_overview:
            self.overview.draw(scr, snap, s.world, show_fish=self.show_underwater)
        if self.show_underwater:
            self.underwater.draw(scr, snap, s.world, landed=s.landed)
            pygame.draw.line(scr, (0, 0, 0), (640, 0), (640, WINDOW[1]), 2)
        self._draw_hud(scr)
        pygame.display.flip()

    def _draw_rod_meter(self, scr) -> None:
        """手元の竿角（プレイヤー自身の手の位置。タイミングの表示ではない）。"""
        s = self.session
        lo, hi = s.angle_limits
        r = pygame.Rect(16, 124, 10, self.float_view.rect.h - 164)
        pygame.draw.rect(scr, (40, 50, 50), r)
        a = s.world.rod.hand_angle
        u = (a - lo) / (hi - lo)
        y = r.bottom - u * r.h
        y_rest = r.bottom - (s.rest_angle - lo) / (hi - lo) * r.h
        pygame.draw.line(scr, (120, 140, 140), (r.left - 4, y_rest), (r.right + 4, y_rest), 1)
        pygame.draw.rect(scr, (220, 200, 150), pygame.Rect(r.left - 3, int(y) - 3, r.w + 6, 6))
        text(scr, "竿", (r.centerx, r.top - 4), 13, SUBTEXT, anchor="midbottom")
        if not self.show_overview:
            # 全体図を出さないときは、竿の左右の向きを竿の目盛りの下に出す
            text(scr, f"竿の向き {yaw_text(s.snapshot.rod_yaw)}", (12, r.bottom + 10), 13, SUBTEXT, anchor="topleft")

    def _draw_bars(self, scr) -> None:
        """魚の活性・吸い込みの時間・咥えている時間の縦バー（←→ で選び、↑↓ で上げ下げ）。選んでいるほうを明るい枠と三角で示す。"""
        s = self.session
        a = s.activity
        lo, hi = s.intake_time_range
        h_lo, h_hi = s.hold_time_range
        level = "低い" if a < 0.34 else ("高い" if a > 0.66 else "ふつう")
        # 咥えは基準値で、実際に咥えている時間はその 2〜3 倍になる（刻み・潜行・飲み込みで延びる）。
        # 結果欄の実時間と見比べて誤解しないよう、秒では出さない
        hold = "短い" if s.hold_time < 0.5 else ("長い" if s.hold_time >= 1.0 else "ふつう")
        bars = (
            ("活性", a, f"{a:.1f}", level, (int(120 + 110 * a), int(170 - 40 * a), int(200 - 140 * a))),
            ("吸込", (s.intake_time - lo) / (hi - lo), f"{s.intake_time:.2f}", "秒", (120, 185, 215)),
            ("咥え", (s.hold_time - h_lo) / (h_hi - h_lo), hold, "", (140, 200, 130)),
        )
        for i, (name, u, value, note, col) in enumerate(bars):
            on = i == self.bar
            r = pygame.Rect(49 + 40 * i, 124, 14, 120)  # 竿の目盛りのすぐ右
            pygame.draw.rect(scr, (40, 50, 50), r)
            h = int(round(u * r.h))
            pygame.draw.rect(scr, col, pygame.Rect(r.left, r.bottom - h, r.w, h))
            pygame.draw.rect(scr, (240, 215, 150) if on else (110, 125, 125), r, 2 if on else 1)
            c = TEXT if on else SUBTEXT
            text(scr, name, (r.centerx, r.top - 10), 13, c, anchor="midbottom")
            text(scr, value, (r.centerx, r.bottom + 10), 13, c, anchor="midtop")
            if note:
                text(scr, note, (r.centerx, r.bottom + 27), 12, SUBTEXT, anchor="midtop")
            if on:  # 上下に動くことを示す三角
                x = r.centerx
                pygame.draw.polygon(scr, (240, 215, 150), [(x - 5, r.top - 3), (x + 5, r.top - 3), (x, r.top - 8)])
                pygame.draw.polygon(scr, (240, 215, 150), [(x - 5, r.bottom + 3), (x + 5, r.bottom + 3), (x, r.bottom + 8)])

    def _draw_status(self, scr, top: int) -> int:
        """結果やお知らせは控えめに出し、ウキには重ねない。全体図があればその右上、なければウキの画面の右上（top から下）。

        ウキの画面の右上で、この下に続けて文字を置ける高さを返す。
        """
        s = self.session
        if self.show_overview:
            ov = self.overview.rect
        else:
            fv = self.float_view.rect
            ov = pygame.Rect(fv.left, top - 6, fv.w, 0)
        x = ov.right - 12
        bottom = None
        if s.phase is Phase.RESULT and s.result is not None:
            res = s.result
            col = RESULT_COLOR.get(res.kind, (225, 225, 215))
            lines = [(res.title, 20, col), (res.subtitle, 13, SUBTEXT)] + [(d, 13, TEXT) for d in res.details]
            lines.append(("Space で回収して打ち返し", 13, (240, 215, 150)))
            h = sum(sz + 6 for _, sz, _ in lines) + 8
            w = max(fonts.get(sz).size(t)[0] for t, sz, _ in lines) + 20
            box = pygame.Rect(x + 6 - w, ov.top + 6, w, h)
            panel = pygame.Surface(box.size, pygame.SRCALPHA)
            panel.fill((10, 16, 20, 170))
            scr.blit(panel, box)
            y = box.top + 6
            for t, sz, c in lines:
                text(scr, t, (x, y), sz, c, anchor="topright", shadow=False)
                y += sz + 6
            bottom = box.bottom
            if self.float_view.show is not None and not self.show_overview:
                self.float_view.show.text_top = bottom + 8  # 「釣れた！」を結果の欄の下へ
        elif s.phase is Phase.AWASE:
            bottom = text(scr, "アワセ…", (x, ov.top + 8), 15, (230, 225, 200), anchor="topright", shadow=False).bottom
        elif s.baits_left() == 0:
            bottom = text(scr, "エサがない。Space で回収して打ち返し", (x, ov.top + 8), 14, (240, 215, 150), anchor="topright", shadow=False).bottom
        return top if self.show_overview or bottom is None else bottom + 4

    def _draw_hud(self, scr) -> None:
        s = self.session
        fv = self.float_view.rect
        text(scr, "TheAwase", (12, 10), 22, TEXT)
        rate = f"{100 * s.hits / s.attempts:.0f}%" if s.attempts else "-"
        text(scr, f"{s.round_no + 1} 投目　アワセ {s.attempts} 回　釣果 {s.hits} 枚（{rate}）", (12, 40), 15, TEXT)
        sc = s.score
        misses = [f"{k} {sc[key]}" for k, key in (("空振り", "miss"), ("すっぽ抜け", "slipped"), ("浅掛かり", "shallow"),
                                                  ("スレ", "foul"), ("ハリス切れ", "tippet_break"),
                                                  ("道糸切れ", "line_break"), ("向こう合わせ", "self_hooked")) if sc[key]]
        # 種類が多いと右上の操作説明に届くので、4 種類ずつ 2 行に分ける
        for i in range(0, len(misses), 4):
            text(scr, "　".join(misses[i:i + 4]), (12, 61 + 4 * i), 13, SUBTEXT)
        self._draw_rod_meter(scr)
        self._draw_bars(scr)
        # 右上は上から fps・版・お知らせ・操作説明の順に、前の行の下端から積む（文字の高さはフォントで違うため）
        slow = " 処理落ち" if (self.rt_ratio < 0.9 or 0.0 < self.fps < 40.0) and not self.paused else ""
        r = text(scr, f"{self.fps:.0f} fps  実時間比 {self.rt_ratio:.2f}{slow}", (fv.right - 10, 10), 12, SUBTEXT, anchor="topright")
        r = text(scr, self.build, (fv.right - 10, r.bottom), 11, SUBTEXT, anchor="topright")
        lag = self.phone.stream.latency() if self.use_phone and self.phone.connected else None
        if lag is not None:
            r = text(scr, f"iPhone 接続中  遅れ 約 {1000 * lag:.0f} ms", (fv.right - 10, r.bottom), 11, SUBTEXT, anchor="topright")
        y = self._draw_status(scr, r.bottom + 6)

        if self.phone_error:
            text(scr, f"iPhone の操作を始められません: {self.phone_error[:60]}", (fv.centerx, int(fv.bottom - 0.06 * fv.h)), 13, (250, 160, 140), anchor="center")
        if self.phone_waiting:
            self._draw_phone_guide(scr)
            return
        if not self.armed:
            note = self.phone.rod.hint if self.use_phone else "マウスを画面の下半分へ動かすと竿を構えます"
            text(scr, note, (fv.centerx, int(fv.bottom - 0.12 * fv.h)), 15, (250, 220, 140), anchor="center")
        if self.paused:
            text(scr, "一時停止中（P で再開）", (fv.centerx, fv.centery), 24, (250, 250, 250), anchor="center")
        if self.show_help and s.phase is not Phase.RESULT:
            # 操作説明はウキの画面の右上に。全体図の竿・ウキ・道糸に重ねない
            key = "B" if self.use_phone and self.phone.server.kind == "app" else "C"
            for ln in [ln.format(key=key) for ln in PHONE_HELP_LINES] if self.use_phone else HELP_LINES:
                y = max(y + 17, text(scr, ln, (fv.right - 10, y), 12, SUBTEXT, anchor="topright").bottom)

    def _draw_phone_guide(self, scr) -> None:
        """iPhone がつながるまでの案内（QR とアドレス、手順）。"""
        if self.phone.server.kind == "app":
            return self._draw_app_guide(scr)
        fv = self.float_view.rect
        server = self.phone.server
        url = server.url
        state, todo = PHONE_STAGE[server.stage]
        if self._qr is None:
            self._qr = qr_surface(url)
        w, h = 448, 440
        x = max(fv.centerx - w // 2, fv.left + 180)  # 左の縦バーに重ねない
        box = pygame.Rect(x, fv.centery - h // 2 + 30, w, h)
        panel = pygame.Surface(box.size, pygame.SRCALPHA)
        panel.fill((10, 16, 20, 235))
        scr.blit(panel, box)
        text(scr, state, (box.centerx, box.top + 22), 18, TEXT, anchor="center")
        text(scr, todo, (box.centerx, box.top + 46), 13, (240, 215, 150), anchor="center")
        y = box.top + 62
        if self._qr is not None:
            scr.blit(self._qr, (box.centerx - self._qr.get_width() // 2, y))
            y += self._qr.get_height()
        text(scr, url, (box.centerx, y + 16), 15, (240, 215, 150), anchor="center")
        n = len(server.hosts)
        last = "C でマウスの操作に戻る" + (f"　N で別のアドレス（{server.host_index + 1}/{n}）" if n > 1 else "")
        steps = list(PHONE_STEPS)
        if is_tailscale_address(server.hosts[server.host_index]):
            steps[0] = "1. iPhone の Tailscale をつなぎ、QR を読む（または Safari に入力）"
        for i, ln in enumerate(steps + [last]):
            text(scr, ln, (box.left + 24, y + 36 + 22 * i), 13, TEXT if i < len(PHONE_STEPS) else SUBTEXT)

    def _draw_app_guide(self, scr) -> None:
        """専用アプリとつながるまでの案内。"""
        fv = self.float_view.rect
        server = self.phone.server
        state, todo = APP_STAGE[server.stage]
        w, h = 448, 250
        box = pygame.Rect(max(fv.centerx - w // 2, fv.left + 180), fv.centery - h // 2 + 30, w, h)
        panel = pygame.Surface(box.size, pygame.SRCALPHA)
        panel.fill((10, 16, 20, 235))
        scr.blit(panel, box)
        text(scr, state, (box.centerx, box.top + 24), 18, TEXT, anchor="center")
        text(scr, todo, (box.centerx, box.top + 50), 13, (240, 215, 150), anchor="center")
        for i, ln in enumerate(APP_STEPS + ["B でマウスの操作に戻る"]):
            text(scr, ln, (box.left + 24, box.top + 76 + 22 * i), 13, TEXT if i < 3 else SUBTEXT)
        if server.detail:
            text(scr, server.detail[:60], (box.left + 24, box.bottom - 26), 11, SUBTEXT)

    # ------------------------------------------------------------------
    def run(self, max_frames: int | None = None, screenshot: str | None = None, demo: DemoBot | None = None,
            fixed_dt: float | None = None, screenshot_at: list[int] | None = None) -> None:
        clock = pygame.time.Clock()
        self.pause_on_focus_loss = demo is None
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
                if self.session.phase is Phase.RESULT and self.session.world.t - self.session.result_t > 6.0:
                    self.session.recast()
                angle = demo.angle(self.session)
                yaw = 0.0
            else:
                angle, yaw = self.rod_input(dt)
            self.update(dt, angle, yaw)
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
    ap.add_argument("--game-config", default=None, help="操作の設定 YAML（省略時は params/game.yaml）")
    ap.add_argument("--sensitivity", type=float, default=None, help="マウス感度: 竿 1 rad あたりの移動量 [px]（小さいほど敏感）。設定ファイルより優先")
    ap.add_argument("--activity", type=float, default=None, help="魚の活性 0〜1 の初期値。設定ファイルより優先")
    ap.add_argument("--overview", action="store_true", help="全体図（釣り人の目線の透視図）を出して起動。ゲーム中は O キー")
    ap.add_argument("--rest-band", type=float, default=None, help="竿掛けの遊び: 構えた高さから上下この px までは竿が動かない。設定ファイルより優先")
    ap.add_argument("--phone-app", action="store_true", help="専用の iPhone アプリ（Bluetooth、振動つき）を竿にして起動（ゲーム中は B キーで切り替え）")
    ap.add_argument("--phone", action="store_true", help="iPhone のブラウザを竿にして起動（ゲーム中は C キーで切り替え）")
    ap.add_argument("--phone-host", default=None, help="iPhone から見たこの Mac のアドレス（VPN などで自動の判定が外れるとき）")
    ap.add_argument("--phone-tailscale", action="store_true", help="Tailscale の正規の証明書で iPhone とつなぐ（警告が出ない。この Mac の名前が証明書の公開台帳に載る）")
    ap.add_argument("--phone-gain", type=float, default=None, help="iPhone を 1 rad 傾けたときに竿が立つ角度 [rad]。設定ファイルより優先")
    # 動作確認用
    ap.add_argument("--demo", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--frames", type=int, default=None, help=argparse.SUPPRESS)
    ap.add_argument("--fixed-dt", type=float, default=None, help=argparse.SUPPRESS)
    ap.add_argument("--screenshot", default=None, help=argparse.SUPPRESS)
    ap.add_argument("--screenshot-at", type=int, nargs="*", default=None, help=argparse.SUPPRESS)
    a = ap.parse_args(argv)

    params = load_params(*a.params) if a.params else CoreParams()
    seed = a.seed if a.seed is not None else int(time.time()) % 100000
    pygame.display.init()  # 音は使わないのでミキサーは初期化しない
    pygame.font.init()
    inp, scfg = load_game_config(a.game_config)
    if a.activity is not None:
        scfg.activity = a.activity
    if a.phone_gain is not None:
        if not a.phone_gain > 0.0:
            ap.error("--phone-gain は 0 より大きい値で指定してください")
        inp.phone_gain = a.phone_gain
    session = GameSession(params, scfg, seed=seed)
    print(f"TheAwase {build_label()}  seed={seed}")
    app = App(session, show_underwater=not a.hide_underwater,
              sensitivity=a.sensitivity if a.sensitivity is not None else inp.sensitivity,
              rest_band=a.rest_band if a.rest_band is not None else inp.rest_band,
              yaw_sensitivity=inp.yaw_sensitivity, yaw_band=inp.yaw_band,
              show_overview=inp.show_overview or a.overview,
              phone_factory=lambda: PhoneInput(inp, a.phone_host, use_serve=a.phone_tailscale),
              app_factory=lambda: PhoneInput(inp, app=True))
    if a.phone_app:
        app.toggle_phone("app")
    elif a.phone or a.phone_tailscale:
        app.toggle_phone("web")
    OverviewView.show_particles = UnderwaterView.show_particles = inp.show_particles
    try:
        app.run(max_frames=a.frames, screenshot=a.screenshot, demo=DemoBot() if a.demo else None,
                fixed_dt=a.fixed_dt, screenshot_at=a.screenshot_at)
    finally:
        app.close()
        pygame.quit()
    return 0


if __name__ == "__main__":
    sys.exit(main())
