"""ゲーム進行（描画なし）: アワセ検出・結果判定・打ち返し。"""

import math
import os

import numpy as np
import pytest

from theawase.game.session import AwaseDetector, GameSession, Phase, SessionConfig


def test_detector_ignores_slow_lift_and_finds_lift_start():
    d = AwaseDetector(SessionConfig())
    t, a = 0.0, 0.2
    # ゆっくり聞き上げ（0.1 rad/s）は検出しない
    for _ in range(300):
        t += 0.01
        a += 0.001
        assert d.feed(t, a) is None
    # 1 秒静止してから 0.08 s で 0.12 rad 立てる
    for _ in range(100):
        t += 0.01
        assert d.feed(t, a) is None
    t_lift = t
    hit = None
    for _ in range(8):
        t += 0.01
        a += 0.015
        hit = hit or d.feed(t, a)
    assert hit is not None
    assert abs(hit - t_lift) < 0.015  # 窓の最古ではなく立て始めの時刻


@pytest.mark.slow
def test_session_awase_result_and_recast():
    """魚の吸い込みに合わせて竿を立てると結果が出て、竿を戻すと次の投になる。"""
    s = GameSession(seed=1)
    w = s.world
    dt = 1 / 60
    rest = s.rest_angle
    t_cap = None
    for _ in range(int(40 / dt)):
        if t_cap is None:
            t_cap = next((e.t for e in w.events if e.kind == "capture"), None)
        ang = rest + (0.14 if t_cap is not None and w.t > t_cap + 0.1 else 0.0)
        s.update(dt, ang)
        if s.phase is Phase.RESULT:
            break
    assert s.phase is Phase.RESULT
    assert s.result.kind in ("hooked", "slipped", "shallow", "miss", "foul", "tippet_break")
    assert s.attempts == 1
    assert s.result.details  # 吸い込みからの時間などの説明が付く
    # 結果は回収（Space）まで残り、回収すると新しいエサで次の投になる
    for _ in range(int(2.0 / dt)):
        s.update(dt, rest)
    assert s.round_no == 0 and s.phase is Phase.RESULT
    s.recast()
    s.update(dt, rest)
    assert s.round_no == 1 and s.phase is Phase.FISHING
    assert all(b.has_bait and b.state.value == "free" for b in s.world.baits)


def test_app_renders_headless(tmp_path):
    pygame = pytest.importorskip("pygame")
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
    from theawase.game.app import App

    pygame.init()
    try:
        app = App(GameSession(seed=3))
        for _ in range(30):
            app.update(1 / 60, app.session.rest_angle)
            app.draw()
        app.show_underwater = False
        app._layout()
        app.draw()
        out = tmp_path / "frame.png"
        pygame.image.save(app.screen, str(out))
        assert out.stat().st_size > 0
    finally:
        pygame.quit()


def test_photo_fish_sprite_loads_and_draws():
    """assets/fish の切り抜き画像が読み込め、向き・口の開きを変えて描けること。"""
    import math
    import os

    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    pygame = pytest.importorskip("pygame")

    from theawase.game.fishart import PhotoHeraArtist, make_artist

    pygame.display.init()
    pygame.display.set_mode((8, 8))
    art = make_artist(0.35, 0.14)
    assert isinstance(art, PhotoHeraArtist)
    surf = pygame.Surface((800, 600), pygame.SRCALPHA)
    for k, (psi, gape) in enumerate([(0.0, 0.005), (math.pi, 0.015), (0.4, 0.01), (math.pi - 0.4, 0.005)]):
        art.draw(surf, (400, 300), psi, 1200.0, 0.1 * k, swim=0.5, state="吸い込み", gape=gape)
    # 何か描かれている（中央付近が透明でない）
    assert surf.get_at((400, 300)).a > 0


def test_game_yaml_matches_code_defaults():
    """params/game.yaml の値はコードの既定値と一致する（どちらかだけ変えると気づける）。"""
    from theawase.game.config import DEFAULT_PATH, InputConfig, load_game_config

    assert DEFAULT_PATH.exists()
    inp, scfg = load_game_config()
    assert inp == InputConfig()
    assert scfg == SessionConfig()


def test_hooked_fish_label_is_not_flee():
    """ハリが掛かった魚は物理では FLEE（逃走）でも、表示は「掛かり（走る）」、取り込み中は「取り込み中」。"""
    from types import SimpleNamespace as NS

    pytest.importorskip("pygame")
    from theawase.game.render import UnderwaterView

    f = NS(name="hera0", state="逃走")
    snap = NS(baits=[NS(holder="hera0", state="hooked"), NS(holder=None, state="free")])
    assert UnderwaterView.fish_label(f, snap) == "掛かり（走る）"
    assert UnderwaterView.fish_label(f, snap, landed=True) == "取り込み中"
    snap_free = NS(baits=[NS(holder=None, state="free")])
    assert UnderwaterView.fish_label(f, snap_free) == "逃走"


@pytest.fixture
def fake_app(monkeypatch):
    """pygame がなくても App を動かせるよう、画面と描画を代用品にした app モジュールと、マウスの位置 pos。"""
    import importlib
    import sys
    from types import SimpleNamespace as NS
    from unittest.mock import MagicMock

    pg = MagicMock()
    for i, k in enumerate("QUIT KEYDOWN WINDOWFOCUSLOST K_ESCAPE K_q K_TAB K_SPACE K_r K_p K_UP K_DOWN K_LEFT K_RIGHT K_h K_o K_f K_c K_n K_b".split()):
        setattr(pg, k, 1000 + i)
    pos = [320, 680]
    pg.mouse.get_pos = lambda: tuple(pos)
    monkeypatch.setitem(sys.modules, "pygame", pg)
    saved = {m: sys.modules.pop(m) for m in list(sys.modules)
             if m in ("theawase.game.app", "theawase.game.render", "theawase.game.fonts", "theawase.game.fishart")}
    try:
        A = importlib.import_module("theawase.game.app")
        for name in ("FloatView", "OverviewView", "UnderwaterView", "CatchShow"):
            monkeypatch.setattr(A, name, lambda *a, **k: MagicMock())
        yield A, pg, pos
    finally:
        for m in ("theawase.game.app", "theawase.game.render", "theawase.game.fonts", "theawase.game.fishart"):
            sys.modules.pop(m, None)
        sys.modules.update(saved)
        # パッケージの属性にも代用品のモジュールが残るので戻す（from theawase.game import app が拾ってしまう）
        import theawase.game as pkg
        for name in ("app", "render", "fonts", "fishart"):
            pkg.__dict__.pop(name, None)
            if f"theawase.game.{name}" in saved:
                setattr(pkg, name, saved[f"theawase.game.{name}"])


def test_app_input_without_real_window(fake_app):
    """App の入力の流れ: 打ち返し・一時停止・窓の外。"""
    from types import SimpleNamespace as NS

    A, pg, pos = fake_app
    app = A.App(GameSession(seed=1))
    s = app.session
    key = lambda k: app.handle_event(NS(type=pg.KEYDOWN, key=k))

    def frames(seconds, y=None):
        y0, n, top = pos[1], max(int(seconds * 60), 1), 0.0
        for i in range(1, n + 1):
            if y is not None:
                pos[1] = round(y0 + (y - y0) * i / n)
            app.update(1 / 60, *app.rod_input(1 / 60))
            top = max(top, s.world.rod.hand_angle - s.rest_angle)
        return top

    # ↑↓ は選んだバーを動かす。起動時は活性、→ で吸い込みの時間、← で活性に戻る
    key(pg.K_UP)
    assert (s.activity, s.intake_time) == (0.6, 0.2)
    key(pg.K_RIGHT)
    key(pg.K_DOWN)
    assert (s.activity, s.intake_time) == (0.6, 0.18)
    key(pg.K_UP)
    key(pg.K_RIGHT)
    key(pg.K_RIGHT)  # 右端で止まる
    key(pg.K_UP)
    assert (s.activity, s.intake_time, s.hold_time) == (0.6, 0.2, 0.75)
    key(pg.K_DOWN)
    key(pg.K_LEFT)
    key(pg.K_LEFT)
    key(pg.K_DOWN)
    assert (s.activity, s.intake_time, s.hold_time) == (0.5, 0.2, 0.5)
    frames(0.4)
    assert frames(0.15, 540) == pytest.approx(0.36, abs=0.01)
    assert s.phase is Phase.AWASE
    key(pg.K_SPACE)  # 手が上がったまま打ち返し、手を戻して、また合わせる
    frames(0.4, 680)
    frames(0.5)
    assert s.phase is Phase.FISHING
    assert frames(0.15, 540) == pytest.approx(0.36, abs=0.01)
    assert s.phase is Phase.AWASE
    key(pg.K_SPACE)
    frames(0.4, 680)
    frames(0.5)
    app.handle_event(NS(type=pg.WINDOWFOCUSLOST))
    assert app.paused
    pos[:] = [900, 250]
    frames(0.1)
    key(pg.K_p)
    assert not app.paused
    assert frames(0.3) < 1e-6
    assert s.phase is Phase.FISHING and s.world.guard_trips == 0


class _Rect:
    """文字の置き場所の検査に使う最小の矩形（pygame.Rect の代用）。"""

    def __init__(self, x, y, w, h):
        self.left, self.top, self.w, self.h = x, y, w, h

    right = property(lambda s: s.left + s.w)
    bottom = property(lambda s: s.top + s.h)
    centerx = property(lambda s: s.left + s.w // 2)
    centery = property(lambda s: s.top + s.h // 2)
    size = property(lambda s: (s.w, s.h))

    def overlaps(self, o):
        return self.left < o.right and o.left < self.right and self.top < o.bottom and o.top < self.bottom


@pytest.mark.parametrize("line_height", [1.0, 1.15])  # 文字の高さ / 大きさ（フォントで違う。ヒラギノは約 1.0）
@pytest.mark.parametrize("width", [640, 1280])  # 水中ビューあり・なし
@pytest.mark.parametrize("state", ["fishing", "awase", "no_bait", "result", "overview"])
def test_hud_texts_do_not_overlap(fake_app, monkeypatch, state, width, line_height):
    """画面の文字どうしが重ならない（版の表示と操作説明の 1 行目が重なっていた）。"""
    from theawase.game.session import RoundResult

    A, pg, _ = fake_app
    pg.Rect = _Rect

    def size(s, px):
        return sum(px if ord(c) > 0x7F else 0.6 * px for c in s), line_height * px

    drawn = []

    def text(surf, s, pos, size_px=16, color=None, anchor="topleft", shadow=True):
        w, h = size(s, size_px)
        x = pos[0] - (w if "right" in anchor else w / 2 if anchor in ("midtop", "midbottom", "center") else 0)
        y = pos[1] - (h if "bottom" in anchor else h / 2 if anchor == "center" else 0)
        drawn.append((s, _Rect(x, y, w, h)))
        return drawn[-1][1]

    monkeypatch.setattr(A, "text", text)
    monkeypatch.setattr(A.fonts, "get", lambda px: type("F", (), {"size": staticmethod(lambda s: size(s, px))}))
    s = GameSession(seed=1)
    app = A.App(s)
    app.build = "claude/project-thread-cvuawt 68bbe04+変更あり"
    app.show_overview = state == "overview"
    app.float_view.rect = _Rect(0, 0, width, 550 if app.show_overview else 720)
    app.overview.rect = _Rect(0, 550, width, 170)
    s.score.update(miss=12, slipped=10, shallow=3, foul=2, tippet_break=4, line_break=1, self_hooked=2)
    if state == "awase":
        s.phase = Phase.AWASE
    elif state == "no_bait":
        monkeypatch.setattr(s, "baits_left", lambda: 0)
    elif state == "result":
        s.phase = Phase.RESULT
        s.result = RoundResult("slipped", 0.0, "すっぽ抜け", "エサごと口から引き抜いた", ["エサを吸い込んでから 0.35 秒後に合わせた"])
    app._draw_hud(pg.Surface())
    assert any("マウス上下" in t for t, _ in drawn) == (state != "result")
    hits = [(a, b) for i, (a, ra) in enumerate(drawn) for b, rb in drawn[i + 1:] if ra.overlaps(rb)]
    assert hits == []


def _with_events(events, kind, t0=1.0, result=None, **kw):
    from theawase.core.world import Event

    s = GameSession(seed=0)
    s.world.events = [Event(t, k, d) for t, k, d in events]
    return s._make_result(kind, t0, **kw)


def test_result_text_tells_weak_awase_from_empty_mouth():
    """空振りでも、口の中にハリがあったときは「口の中にハリがなかった」と言わない。"""
    cap = (0.8, "capture", {"bait": "lower"})
    assert "口の中にハリがなかった" in _with_events([], "miss").subtitle
    r = _with_events([cap], "miss")
    assert r.title == "合わせが届かなかった" and any("0.20 秒後" in d for d in r.details)
    r = _with_events([cap, (1.3, "expelled", {"bait": "lower"})], "miss")
    assert "吐かれた" in r.subtitle


def test_result_text_counts_two_hooks_separately_and_explains_slip():
    ev = [(0.5, "capture", {"bait": "upper"}), (0.7, "capture", {"bait": "lower"}), (0.9, "expelled", {"bait": "upper"}),
          (1.2, "slipped", {"bait": "lower", "reason": "lip_slide(beta=86deg)"})]
    r = _with_events(ev, "slipped")
    assert any("0.30 秒後" in d for d in r.details)
    assert "唇" in r.subtitle


def test_results_without_awase():
    """合わせを検出しないうちの結果: スレは「向こう合わせ」にせず、糸切れも結果にし、聞き上げて掛けた魚は釣果に数える。"""
    def run(result, lift):
        s = GameSession(seed=0)
        a = s.rest_angle
        for _ in range(60):
            a += lift / 60
            s.update(1 / 60, a)
        assert s.phase is Phase.FISHING
        s.world.result = result
        s.update(1 / 60, a)
        assert s.phase is Phase.RESULT
        return s

    assert run("foul", 0.0).result.kind == "foul"
    assert run("line_break", 0.0).result.kind == "line_break"
    s = run("hooked", 0.0)
    assert s.result.kind == "self_hooked" and (s.attempts, s.hits) == (0, 0)
    s = run("hooked", 0.2)
    assert s.result.kind == "hooked" and (s.attempts, s.hits) == (1, 1)


def test_diverged_round_is_dropped_without_crashing(monkeypatch):
    s = GameSession(seed=0)

    def boom(*a, **k):
        raise FloatingPointError("test")

    monkeypatch.setattr(s.sim, "advance", boom)
    s.update(1 / 60, s.rest_angle)
    s.update(1 / 60, s.rest_angle)
    assert s.result.kind == "sim_error" and s.attempts == 0
    s.recast()
    s.update(1 / 60, s.rest_angle)
    assert s.phase is Phase.FISHING


def test_slow_frames_do_not_make_awase_stronger():
    """処理落ちで物理時間が切り詰められても、同じ手の動きの竿の角速度は変わらない。"""
    from theawase.core.simulator import HandInput, Simulator
    from theawase.core.world import World

    w = World(with_fish=False)
    sim = Simulator(w)
    limit = w.params.sim.max_frame_time
    a0 = w.rod.hand_angle
    sim.advance(3 * limit, HandInput(tuple(w.rod.pivot), a0 + 0.3))
    assert w.t == pytest.approx(limit, abs=2e-3)
    assert w.rod.hand_angle - a0 == pytest.approx(0.1, abs=1e-6)  # 残りは次のフレームへ


@pytest.mark.parametrize("text, message", [
    ("inputs:\n  sensitivity: 300\n", "未知の節"), ("input:\n  sensitivity: 0\n", "sensitivity"),
    ("input:\n  show_overview: 'false'\n", "show_overview"), ("session:\n  activity: .nan\n", "activity"),
    ("session:\n  intake_time_min: 0.4\n", "intake_time_min"),
    ("session:\n  hold_time_max: 0.2\n", "hold_time_min"),
])
def test_bad_game_config_is_reported(tmp_path, text, message):
    from theawase.game.config import load_game_config

    f = tmp_path / "g.yaml"
    f.write_text(text, encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        load_game_config(f)


def test_intake_time_bar_limits_and_carry_over():
    """吸い込みバー: 初期値は物理パラメータ、範囲で止まり、投をまたいで残る。範囲外の物理値は丸めない。"""
    from theawase.core.params import CoreParams

    s = GameSession(seed=0)
    sp = s.base_params.suction
    assert s.intake_time == pytest.approx(sp.duration + sp.close_time) == pytest.approx(0.20)
    assert s.set_intake_time(1.0) == s.cfg.intake_time_max
    assert s.set_intake_time(0.0) == s.cfg.intake_time_min == 0.12
    s.recast()
    suction = s.world.fish[0].suction
    suction.strike()
    n = 0
    while suction.busy:
        suction.step(1e-3)
        n += 1
    assert n * 1e-3 == pytest.approx(0.12, abs=0.003)
    slow = GameSession(CoreParams().override({"suction": {"duration": 0.37}}), seed=0)
    assert slow.intake_time == slow.intake_time_range[1] == pytest.approx(0.40)


def test_hold_time_bar_scales_the_hold_from_next_take():
    """咥えバー: 初期値は物理パラメータ、範囲で止まり、投をまたいで残る。同じ乱数なら保持の上限が比例して延びる。"""
    import numpy as np

    s = GameSession(seed=0)
    assert s.hold_time == s.base_params.hold.T_hold_median == 0.5
    assert s.set_hold_time(9.0) == s.cfg.hold_time_max == 2.0
    assert s.set_hold_time(0.0) == s.cfg.hold_time_min == 0.25

    def hold_base():
        b = s.world.fish[0].brain
        b.rng = np.random.default_rng(1)
        b._begin_hold(0.0, 1.0)
        return b.hold_base

    short = hold_base()
    s.set_hold_time(1.0)
    assert s.world.fish[0].brain.hold_base == short  # 今咥えている魚の時間は変わらない
    s.recast()
    assert hold_base() == pytest.approx(4.0 * short)
    s.world.set_hold_median(None)
    assert hold_base() == pytest.approx(2.0 * short)
    with pytest.raises(ValueError):
        s.world.set_hold_median(0.0)


@pytest.mark.parametrize("underwater", [True, False])
def test_catch_text_is_below_result_panel(monkeypatch, underwater):
    """「釣れた！」の文字が、右上の結果の欄に隠れない。"""
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    pygame = pytest.importorskip("pygame")
    from theawase.game import app as A
    from theawase.game import render as R
    from theawase.game.session import RoundResult

    drawn, original = [], R.text

    def text(surf, s, *a, **k):
        r = original(surf, s, *a, **k)
        drawn.append((s, r))
        return r

    pygame.init()
    A.fonts._cache.clear()  # 前のテストが pygame を終了すると、作り置きのフォントは使えない
    R._TEXT_CACHE.clear()
    try:
        s = GameSession(seed=2)
        app = A.App(s, show_underwater=underwater)
        s.phase, s.result_t = Phase.RESULT, s.world.t
        s.result = RoundResult("hooked", 0.0, "口掛かり！", "成功", [f"説明の {i} 行目の長い文字列です" for i in range(6)])
        monkeypatch.setattr(A, "text", text)
        monkeypatch.setattr(R, "text", text)
        for _ in range(90):  # 1.5 秒: 魚の大きさと釣果も出ている
            drawn.clear()
            app.update(1 / 60, s.rest_angle)
            app.draw()
        catch = [r for t, r in drawn if t.startswith(("釣れた", "ヘラブナ", "釣果 "))]
        panel_bottom = next(r.bottom for t, r in drawn if t.startswith("Space で回収"))
        assert len(catch) == 3
        assert min(r.top for r in catch) >= panel_bottom
    finally:
        pygame.quit()


def test_fish_sizes_and_directions_vary_when_asked():
    """大きさ・数・来る向きが投ごとに変わる。既定（Mac 版）では変わらない。"""
    assert GameSession(seed=1).fish_lengths is None
    s = GameSession(cfg=SessionConfig(fish_count_max=3, fish_size_varies=True), seed=1)
    sz, counts, lengths, sides = s.base_params.size, set(), [], set()
    for _ in range(25):
        counts.add(len(s.world.fish))
        lengths += [f.params.fish.length for f in s.world.fish]
        sides |= {f.bearing // (math.pi / 2) for f in s.world.fish}
        s.recast()
    assert counts == {1, 2, 3}
    assert sz.length_min <= min(lengths) < 0.27 and 0.33 < max(lengths) <= sz.length_max
    assert len(sides) == 4  # 沖・手前・左・右のどこからも来る
    s.set_fish_count_max(1)
    s.recast()
    assert len(s.world.fish) == 1


def test_fish_do_not_swim_through_each_other():
    """同じ所へ重ねて置いた 2 尾は、体の接触で離れる。"""
    from theawase.core.params import CoreParams
    from theawase.core.world import World

    w = World(CoreParams(), lengths=[0.3, 0.3])
    a, b = w.fish
    b.plane, b.body.pos = a.plane, a.body.pos + np.array([0.0, 0.03])
    gap = lambda: float(np.linalg.norm(a.plane.point(a.body.pos) - b.plane.point(b.body.pos)))
    before = gap()
    w.run(0.5)
    assert gap() > before + 0.02
