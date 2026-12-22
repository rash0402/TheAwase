"""ゲーム進行（描画なし）: アワセ検出・結果判定・打ち返し。"""

import os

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
    import pygame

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

    from theawase.game.render import UnderwaterView

    f = NS(name="hera0", state="逃走")
    snap = NS(baits=[NS(holder="hera0", state="hooked"), NS(holder=None, state="free")])
    assert UnderwaterView.fish_label(f, snap) == "掛かり（走る）"
    assert UnderwaterView.fish_label(f, snap, landed=True) == "取り込み中"
    snap_free = NS(baits=[NS(holder=None, state="free")])
    assert UnderwaterView.fish_label(f, snap_free) == "逃走"
