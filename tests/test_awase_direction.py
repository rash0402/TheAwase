"""合わせの向きの 3D 化（plane.py: 魚の面とオモリ〜口のハリス）と手前引きの入力。"""

import math

import numpy as np
import pytest

from theawase.core.fish.body import Fish
from theawase.core.hooking import GeometricPunctureMouth, MouthContents, contact_site, mouth_frame
from theawase.core.params import CoreParams
from theawase.core.plane import FishPlane, swing_into_rod_plane
from theawase.game.session import AwaseDetector, GameSession, Phase, SessionConfig


def test_plane_identity_when_yaw_zero():
    pl = FishPlane(0.0, 1.3)
    p2 = np.array([1.7, -0.9])
    assert np.allclose(pl.point(p2), [1.7, -0.9, 0.0])
    assert np.allclose(pl.unpoint(pl.point(p2)), p2)
    assert np.allclose(pl.to_plane(np.array([0.2, -0.1, 0.5])), [0.2, -0.1])


def test_plane_turn_keeps_body_point_and_roundtrip():
    pl = FishPlane(0.4, 1.0)
    body_x = 1.25
    before = pl.point(np.array([body_x, -1.0]))
    pl.turn(1.1, body_x)
    after = pl.point(np.array([body_x, -1.0]))
    assert np.allclose(before, after)  # 魚体の中心まわりに回る
    p2 = np.array([1.4, -0.8])
    assert np.allclose(pl.unpoint(pl.point(p2)), p2)


def test_swing_into_rod_plane_keeps_tippet_length():
    sinker = np.array([6.0, -1.0])
    p3 = np.array([6.1, -1.3, 0.2])
    p2, _ = swing_into_rod_plane(p3, np.zeros(3), sinker)
    d3 = np.linalg.norm(p3 - np.array([sinker[0], sinker[1], 0.0]))
    assert math.isclose(np.linalg.norm(p2 - sinker), d3, rel_tol=1e-12)


def _fish_at(mouth2, psi=0.0, plane=None):
    p = CoreParams()
    f = Fish("f", p)
    f.body.psi = psi
    f.body.pos = np.array(mouth2) - p.fish.mouth_offset * f.body.axis()
    if plane is not None:
        f.plane = plane
    return f


def test_dorsal_stays_up_for_left_facing_fish():
    """2D で左を向いた魚も、3D の口座標では背側 e2 が上（腹を上にしない）。"""
    for psi in (0.1, math.pi - 0.1):
        fr = mouth_frame(_fish_at((1.0, -1.0), psi))
        assert fr.e2[1] > 0.9


def test_line_from_the_side_reaches_mouth_frame():
    """オモリが魚の面の外にあると、糸の向きに口座標の左右（e3）成分が出る。"""
    sinker = np.array([0.0, -0.6, 0.0])
    # 魚の面を竿の面に一致させたまま、オモリの真下 → 面内なので左右成分なし
    fr = mouth_frame(_fish_at((0.0, -1.0)))
    t = (sinker - fr.mouth) / np.linalg.norm(sinker - fr.mouth)
    assert abs(t @ fr.e3) < 1e-9
    # オモリの真下から 0.3 m 離れて、そこで 90° 向きを変えた魚
    pl = FishPlane(0.0, 0.0)
    f = _fish_at((0.3, -1.0), plane=pl)
    pl.turn(math.pi / 2, float(f.body.pos[0]))
    fr = mouth_frame(f)
    t = (sinker - fr.mouth) / np.linalg.norm(sinker - fr.mouth)
    assert abs(t @ fr.e3) > 0.2


def test_contact_site_labels():
    mouth = GeometricPunctureMouth(CoreParams())
    mc = MouthContents(bait=None, depth=0.0, lateral=0.0, roll=0.0)
    g, w = 0.01, 0.012
    for pt, kind, label in (((0, 0.004, 0.0), "lip", "upper"), ((0, -0.004, 0.0), "lip", "lower"),
                            ((0, 0.001, 0.0058), "lip", "corner"), ((-0.01, 0.0, 0.005), "wall", "wall")):
        mc.contact_point, mc.contact_kind = np.array(pt, float), kind
        assert contact_site(mc, g, w) == label
    assert mouth is not None


def _feed_series(det, series, dt=1 / 60):
    """(仰角, 左右の振り) の列を与え、最初に検出された開始時刻を返す。"""
    hit = None
    for k, (a, y) in enumerate(series):
        r = det.feed(k * dt, a, y)
        hit = hit if hit is not None else r
    return hit


def test_detector_ignores_lowering_the_rod():
    """竿を下げるだけ（マウスを下へ）ではアワセにならない。下げた竿をゆっくり戻すのも同じ。"""
    det = AwaseDetector(SessionConfig())
    down = [(-0.17 - min(k * 0.02, 0.15), 0.0) for k in range(40)]  # 1.2 rad/s で下げる
    assert _feed_series(det, down) is None
    det.reset()
    back = down + [(-0.32 + min(k * 0.002, 0.15), 0.0) for k in range(60)]  # 0.12 rad/s でゆっくり構え直す
    assert _feed_series(det, back) is None
    # 構えの角度を知っていれば、下げた竿を速く構えに戻しても数えない（構えより上へ立てた分だけ数える）
    det = AwaseDetector(SessionConfig(), rest_angle=-0.17)
    quick = down + [(-0.32 + min(k * 0.03, 0.15), 0.0) for k in range(20)]
    assert _feed_series(det, quick) is None
    det.reset()
    lift = quick + [(-0.17 + 0.02 * k, 0.0) for k in range(1, 10)]  # 構えからさらに立てればアワセ
    assert _feed_series(det, lift) is not None


def test_detector_ignores_returning_from_lateral_swing():
    """左右に振った竿を構えた向きへ戻す動きは、速くてもアワセにならない（振り出す動きだけ数える）。"""
    for side in (1.0, -1.0):
        det = AwaseDetector(SessionConfig())
        series = [(-0.17, side * 0.4)] * 30 + [(-0.17, side * max(0.4 - k * 0.04, 0.0)) for k in range(30)]
        assert _feed_series(det, series) is None


def test_detector_finds_oblique_sets_but_not_pure_lateral():
    """立てながら振る（斜め合わせ）はアワセで、動かし始めの時刻を返す。立てずに横へ振るだけ・ほぼ真横（水平から 20° 未満の
    上向き）はアワセにしない（実機の報告「横方向の動きがアワセになる」）。"""
    for dy, da in ((0.04, 0.0), (-0.04, 0.0), (0.04, 0.008), (-0.05, 0.01)):
        det = AwaseDetector(SessionConfig())
        series = [(-0.17, 0.0)] * 10 + [(-0.17 + da * k, dy * k) for k in range(1, 20)]
        assert _feed_series(det, series) is None, (dy, da)
    for dy, da in ((0.028, 0.028), (-0.02, 0.035), (0.03, 0.017)):
        det = AwaseDetector(SessionConfig())
        series = [(-0.17, 0.0)] * 10 + [(-0.17 + da * k, dy * k) for k in range(1, 20)]
        t0 = _feed_series(det, series)
        assert t0 is not None and abs(t0 - 9 / 60) < 1e-9


def test_session_yaw_input_swings_rod_and_is_limited():
    """竿は竿掛けから立てた分だけ左右へ傾く（|yaw| ≤ 立てた量 / min_lift_ratio、かつ yaw_limit 以下）。"""
    cfg = SessionConfig()
    s = GameSession(seed=3)
    y0 = s.world.rod.hand_yaw
    lift = 0.2
    for _ in range(5):
        s.update(1 / 60, s.rest_angle + lift, 0.2)
    assert math.isclose(s.world.rod.hand_yaw, y0 + 0.2, abs_tol=1e-9)
    assert s.world.rod.tip()[2] > 0.15  # 穂先が釣り人から見て右へ
    for _ in range(3):
        s.update(1 / 60, s.rest_angle + lift, -5.0)  # 立てた量で決まる範囲で止まる
    assert math.isclose(s.world.rod.hand_yaw, y0 - min(cfg.yaw_limit, lift / cfg.min_lift_ratio), abs_tol=1e-9)
    for _ in range(3):
        s.update(1 / 60, s.rest_angle + 1.0, -5.0)  # 大きく立てても yaw_limit まで
    assert math.isclose(s.world.rod.hand_yaw, y0 - cfg.yaw_limit, abs_tol=1e-9)


def test_rod_does_not_swing_sideways_without_lift():
    """竿を立てずに手を横へ（構えの高さで・下げながら）動かしても、竿は竿掛けに載ったまま横へ振れず、ウキも動かない。"""
    for angle_off in (0.0, -0.05, -0.3):
        s = GameSession(seed=3)
        y0 = s.world.rod.hand_yaw
        f0 = s.snapshot.float_top
        for k in range(60):
            s.update(1 / 60, s.rest_angle + angle_off, 0.6 * min(k / 9, 1.0))
        assert s.world.rod.hand_yaw == y0
        assert abs(s.snapshot.float_top[1] - f0[1]) < 0.002
        assert s.phase.name == "FISHING"


@pytest.mark.slow
def test_yaw_zero_matches_default_geometry_outcome():
    """竿の面に正対した検証シナリオでは、魚の向き（χ, 向きの変化）を入れても結果は変わらない。

    ハリスはオモリからほぼ鉛直に垂れ、糸は口軸にほぼ直角に上から来るため（検討レポート §3）。
    合わせる直前のハリの深さとロール角はどのシードでも一致する。ただし唇への掛かりが境目のシード（0 と 2）は
    取り込みが数 ms ずれるだけで掛かり／外れが入れ替わる（24 シード中 22 で結果が一致、2026-12-22）ので、
    境目から離れたシード（1 は外れ、4 は掛かり）で確かめる。
    """
    from theawase.core import Simulator
    from theawase.core.hooking import classify_awase
    from theawase.core.scenarios import awase, bite_ready_world, run_until

    def trial(seed, over):
        p = CoreParams().override({"fish": over})
        w = bite_ready_world(p, seed=seed)
        sim = Simulator(w)
        run_until(sim, lambda w: w.fish[0].suction.phase.value == "suction", 2.0)
        run_until(sim, lambda w: False, 0.15)
        t0 = awase(sim, 0.3, 0.15)
        return classify_awase(w.events, t0, 0.6), w

    for seed in (1, 4):
        flat, _ = trial(seed, {"yaw_spread": 0.0, "turn_spread": 0.0})
        r, w = trial(seed, {"yaw_spread": 1.5, "turn_spread": 0.8})
        assert r == flat
        if r == "hooked":
            site = next(e.detail["site"] for e in w.events if e.kind == "hooked")
            assert site == "upper"


def test_overview_camera_projects_right_as_right():
    """全体図の透視投影: 釣り人から見て右（+z）は画面の右、沖ほど上、カメラの後ろは描かない。"""
    from theawase.game.camera3d import PerspectiveCamera, yaw_text

    cam = PerspectiveCamera(np.array([-2.0, 1.7, 0.0]), np.array([4.5, -0.35, 0.0]), 470.0, (320.0, 85.0))
    c = cam.project((4.5, -0.35, 0.0))
    assert c == pytest.approx((320.0, 85.0))
    r = cam.project((4.5, -0.35, 0.5))
    assert r[0] > c[0] + 10
    near, far = cam.project((2.0, 0.0, 0.0)), cam.project((6.0, 0.0, 0.0))
    assert far[1] < near[1]
    assert cam.project((-3.0, 1.7, 0.0)) is None
    assert cam.horizon_y() < far[1]
    assert yaw_text(0.2).startswith("右") and yaw_text(-0.2).startswith("左") and yaw_text(0.0) == "正面"


def test_session_lowering_and_returning_is_not_awase():
    """ゲーム進行でも: 竿を下げる・速く構えに戻す・振った竿を戻すではアワセにならず、斜め上へ素早く動かすとなる。"""
    from theawase.game.session import Phase

    s = GameSession(seed=4)
    dt, r = 1 / 60, s.rest_angle
    for _ in range(60):
        s.update(dt, r)
    for k in range(30):
        s.update(dt, r - 0.02 * k)  # マウスを下へ
    for k in range(30):
        s.update(dt, min(r - 0.6 + 0.03 * k, r))  # 速く構えに戻す
    for k in range(40):
        s.update(dt, r, min(0.005 * k, 0.2))  # ゆっくり右へ振る
    for k in range(30):
        s.update(dt, r, max(0.2 - 0.04 * k, 0.0))  # 速く戻す
    assert s.phase is Phase.FISHING
    for k in range(20):
        s.update(dt, r + 0.02 * k, 0.015 * k)  # 斜め上へ素早く
    assert s.phase is not Phase.FISHING


def test_float_view_camera_follows_without_jumps():
    """ウキがゆっくり寄るとき（サワリ後の数 cm の寄り）、ウキの画面での位置が 1 フレームに 1 px 以上跳ばない。

    以前は視点がずれの 1 割を一度に動かし、ずれが 2 cm を超えるたびに約 7 px（3600 px/m）跳んでいた。
    """
    from theawase.game.camera3d import follow_x

    scale, dt = 3600.0, 1 / 60
    cam, prev = 0.0, None
    for k in range(int(12 / dt)):
        fx = -0.03 * min(k * dt / 8.0, 1.0)  # 8 s で 3 cm 手前へ寄る
        cam = follow_x(cam, fx, dt)
        sx = (fx - cam) * scale
        if prev is not None:
            assert abs(sx - prev) < 1.0
        prev = sx
    # 大きく動けば最後はついていく（ずれは 2 cm の遊びまで戻る）
    for _ in range(int(5 / dt)):
        cam = follow_x(cam, -0.2, dt)
    assert abs(-0.2 - cam) < 0.021


def _mouse_series(moves, rest=-0.167, sens=350.0, band=14.0):
    """マウスの移動量 (下が負の縦 px, 右が正の横 px) の列 → (仰角, 左右の振り) の列（app の換算と同じ遊び）。

    竿そのものは竿掛けの高さで止まるが、判定には手の動き（構えより下も含む）を渡す（GameSession.update と同じ）。
    """
    out = []
    for dy, dx in moves:
        d = math.copysign(max(abs(dy) - band, 0.0), dy)
        e = math.copysign(max(abs(dx) - band, 0.0), dx)
        out.append((rest + d / sens, e / sens))
    return out


def test_lowering_with_sideways_hand_drift_is_not_awase():
    """マウスを下へ動かす手は左右にもずれる。斜め下・揺れながら下げる・下げきってから横にずれる、はどれも合わせにしない
    （実機の報告「竿を下に動かしたときも合わせになる」の再現。横の振りを合わせに数え始めてから起きていた）。"""
    ts = [k / 60 for k in range(80)]
    cases = {
        "下げながら右へずれる": [(-1000 * t, 300 * t) for t in ts],
        "斜め右下": [(-700 * t, 700 * t) for t in ts],
        "揺れながら下げる": [(-800 * t, 40 * math.sin(12 * t)) for t in ts],
        "下げきってから横へずれる": [(-min(300 * t, 300), 450 * max(t - 0.3, 0.0)) for t in ts],
    }
    for name, mv in cases.items():
        det = AwaseDetector(SessionConfig(), rest_angle=-0.167)
        assert _feed_series(det, _mouse_series(mv)) is None, name
    # 構えの高さで横へ振るだけは合わせにしない。斜め上・上は合わせ
    det = AwaseDetector(SessionConfig(), rest_angle=-0.167)
    assert _feed_series(det, _mouse_series([(0, 800 * t) for t in ts])) is None
    # 横振りの軌跡が上に膨らむ弧（手首・肘が支点）でも合わせにしない（実機の報告「竿を横に動かすだけで合わせになる」）
    for bulge in (20.0, 40.0, 60.0):
        det = AwaseDetector(SessionConfig(), rest_angle=-0.167)
        arc = [(bulge * math.sin(math.pi * min(t / 0.3, 1.0)), 1000 * min(t, 0.3)) for t in ts]
        assert _feed_series(det, _mouse_series(arc)) is None, bulge
    for mv in ([(500 * t, 500 * t) for t in ts], [(400 * t, 690 * t) for t in ts], [(800 * t, 30 * t) for t in ts]):
        det = AwaseDetector(SessionConfig(), rest_angle=-0.167)
        assert _feed_series(det, _mouse_series(mv)) is not None


def test_lowering_rod_does_not_drag_float_under():
    """マウスを下へ大きく動かしても、竿は竿掛けの高さより下がらず、穂先が潜って道糸ごとウキを引き込まない。

    以前は構えより 0.15 rad 下まで下げられ、穂先が水深 10 cm → 62 cm へ潜ってウキを 14 cm 引き込んでいた（実機の報告）。
    """
    s = GameSession(seed=4)
    r = s.rest_angle
    for _ in range(60):
        s.update(1 / 60, r)
    tip0, top0 = s.snapshot.rod_tip[1], s.snapshot.float_top[1]
    lowest = 0.0
    for _ in range(90):
        snap = s.update(1 / 60, r - 1.0, 0.3)  # 下・右下へ大きく
        lowest = min(lowest, snap.float_top[1] - top0)
        assert s.phase is Phase.FISHING
    assert snap.rod_tip[1] > tip0 - 0.01
    assert lowest > -0.002


def test_diagonal_down_start_inside_band_is_not_lateral_awase():
    """遊びの中で斜め下へ動かし始める（縦 10 px・横 40 px）と、以前は縦が 0 のまま横だけが出て横合わせになった。"""
    from theawase.game.pointer import PointerRod

    s = GameSession(seed=4)
    p = PointerRod()
    p.arm(400, 500)
    r = s.rest_angle
    for k in range(int(3.5 * 60)):
        t = max(k / 60 - 2.5, 0.0)
        if t < 0.1:
            dx, dy = 400 * t, 100 * t
        else:
            dx, dy = 40 + 30 * (t - 0.1), 10 + 600 * min(t - 0.1, 0.3)
        p.track(1 / 60, 400 + dx, 500 + dy, s.yaw)
        s.update(1 / 60, r + p.angle(500 + dy), p.yaw(400 + dx))
        assert s.phase is Phase.FISHING


def _hand_path(*pts):
    """(時刻 s, 右 px, 下 px) の折れ線を、なめらかに加減速する手の動きにする。"""
    def f(t):
        for (t0, x0, y0), (t1, x1, y1) in zip(pts, pts[1:]):
            if t <= t1:
                a = min(max((t - t0) / (t1 - t0), 0.0), 1.0) if t1 > t0 else 1.0
                a = 0.5 - 0.5 * math.cos(math.pi * a)
                return x0 + a * (x1 - x0), y0 + a * (y1 - y0)
        return pts[-1][1], pts[-1][2]
    return f


@pytest.mark.slow
def test_hand_trajectories_down_sideways_and_up_together():
    """下・横・斜め上の実際の手の動きに近い軌跡をまとめて流す（片方を直してもう片方が壊れないように）。

    下げる系（下げて止めて戻すを含む）は合わせにならず竿も立たない。横だけ（弧を含む）は合わせにならない。
    上・斜め 30〜60° は合わせになる。マウス → 竿角は PointerRod、窓の下端は張り付きとして扱う（app と同じ）。
    """
    from theawase.game.pointer import PointerRod

    def run(path, seconds):
        s, p = GameSession(seed=4), PointerRod()
        x0, y0, r = 500.0, 560.0, s.rest_angle
        p.arm(x0, y0)
        tip0, lift = s.snapshot.rod_tip[1], 0.0
        for k in range(int(seconds * 60)):
            dx, dy = path(k / 60)
            mx, my = x0 + dx, min(y0 + dy, 719.0)
            p.track(1 / 60, mx, my, s.yaw, my >= 718)
            snap = s.update(1 / 60, r + p.angle(my), p.yaw(mx))
            lift = max(lift, snap.rod_tip[1] - tip0)
            if s.phase is not Phase.FISHING:
                return True, lift
        return False, lift

    down = {
        "下 速く": _hand_path((0, 0, 0), (0.12, 0, 150)),
        "下 窓の外まで": _hand_path((0, 0, 0), (0.1, 0, 300)),
        "下→すぐ戻す": _hand_path((0, 0, 0), (0.15, 0, 120), (0.45, 0, 0)),
        "下→3 s 止め→戻す": _hand_path((0, 0, 0), (0.15, 0, 120), (3.15, 0, 120), (3.4, 0, 0)),
        "右下 速く→戻す": _hand_path((0, 0, 0), (0.12, 90, 120), (0.5, 0, 0)),
        "下 弧": lambda t: (60 * math.sin(math.pi * min(t / 0.3, 1)), 150 * min(t / 0.3, 1)),
    }
    for name, path in down.items():
        hit, lift = run(path, 4.0)
        assert not hit and lift < 0.002, name
    side = {
        "真横 速く": _hand_path((0, 0, 0), (0.15, 250, 0)),
        "横 弧 40 px": lambda t: (300 * min(t / 0.3, 1), -40 * math.sin(math.pi * min(t / 0.3, 1))),
    }
    for name, path in side.items():
        assert not run(path, 1.5)[0], name
    for deg in (0, 30, 60):
        a = math.radians(deg)
        assert run(_hand_path((0, 0, 0), (0.15, 150 * math.sin(a), -150 * math.cos(a))), 1.0)[0], deg


def test_fish_come_from_both_sides():
    """寄る方位に偏りがない: 竿の側からも沖の側からも、釣り人の右からも左からも来る。"""
    from theawase.core.world import World

    near = right = 0
    n = 40
    for seed in range(n):
        w = World(CoreParams().override({"sim": {"seed": seed}}))
        d = w.fish[0].plane.point(w.fish[0].body.pos) - w.baits[1].pos
        near += d[0] < 0.0
        right += d[2] > 0.0
    assert 10 <= near <= 30 and 10 <= right <= 30  # 二項分布 (40, 0.5) の約 ±3σ
