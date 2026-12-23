"""マウス → 竿の角度（game/pointer.py）: 打ち返し後の構え直し・一時停止・処理落ち。"""

import pytest

from theawase.game.pointer import REST_TIME, PointerRod

DT = 1 / 60


def _move(p, y0, y1, seconds, x=300.0, yaw=0.0):
    """手を y0 → y1 へ動かし、竿の最大の角度を返す。"""
    n = max(int(seconds / DT), 1)
    top = 0.0
    for i in range(1, n + 1):
        y = y0 + (y1 - y0) * i / n
        p.track(DT, x, y, yaw)
        top = max(top, p.angle(y))
    return top


def test_second_cast_rod_moves_after_hand_returns():
    """合わせて上がった手のまま回収し、手を元へ戻しても、次の合わせで同じだけ竿が立つ（以前は 0 rad だった）。"""
    p = PointerRod()
    p.arm(300, 680)
    first = _move(p, 680, 540, 0.15)
    p.disarm()
    p.request_arm()  # 手が上がったまま Space。手が止まったところで構える
    assert _move(p, 540, 680, 0.4) == 0.0  # 下げる動きで竿は動かない（まだ構えていない）
    _move(p, 680, 680, REST_TIME + 0.1)
    assert _move(p, 680, 540, 0.15) == pytest.approx(first)
    assert first == pytest.approx((140 - 14) / 350)


def test_moving_down_and_back_without_rest_is_not_a_lift():
    """基準より下へ動かしてすぐ戻すだけでは竿は立たない（下げて戻す動きを合わせにしない）。"""
    p = PointerRod()
    p.arm(300, 600)
    assert _move(p, 600, 680, 0.15) == 0.0
    assert _move(p, 680, 600, 0.15) == 0.0


def test_armed_reference_is_never_moved_down():
    """構えた後は、手を下げて長く止めても基準を置き直さない。戻す動きは竿を立てない（実機の報告「下方向の合わせが復活」:
    下げたまま 2 s 以上待ってから戻すと、構え直した基準から竿が立って合わせになっていた）。"""
    p = PointerRod()
    p.arm(300, 600)
    _move(p, 600, 680, 0.15)
    _move(p, 680, 680, 5.0, x=300.0)
    assert p.ref_y == 600
    assert _move(p, 680, 600, 0.2) == 0.0
    assert _move(p, 600, 480, 0.15) == pytest.approx((120 - 14) / 350)  # 構えから上へは立つ


def test_request_arm_waits_until_hand_is_still():
    p = PointerRod()
    p.request_arm()
    _move(p, 500, 650, 0.3)
    assert not p.armed
    _move(p, 650, 650, 0.35)
    assert p.armed and p.ref_y == 650


def test_resume_does_not_jump():
    """停止中・窓の外で動いた分は竿に入らない。"""
    p = PointerRod()
    p.arm(300, 680)
    a, yaw = p.angle(600), p.yaw(350)
    p.suspend(350, 600)
    p.resume(900, 250)
    assert p.angle(250) == pytest.approx(a)
    assert p.yaw(900) == pytest.approx(yaw)
    assert p.angle(240) > a


def test_hand_out_of_window_is_not_a_rest():
    """構えを待つ間、カーソルが窓の端に張り付いていても「手が止まった」とみなさない。"""
    p = PointerRod()
    p.request_arm()
    for _ in range(int(1.0 / DT)):
        p.track(DT, 300, 718, 0.0, pinned=True)
    assert not p.armed


def test_lowering_and_resting_then_returning_is_not_a_lift():
    """手を下げて止めてから戻しても竿は立たない（止める長さによらない）。"""
    for rest in (0.5, 1.0, 3.0):
        p = PointerRod()
        p.arm(300, 500)
        _move(p, 500, 600, 0.1)
        _move(p, 600, 600, rest)
        assert _move(p, 600, 500, 0.15) == 0.0, rest


def test_downward_motion_inside_band_is_reported():
    """下への動きは遊びなしで負の角度として返す（竿は止まるが、判定が下げ始めを知るため）。上は遊びの外から。"""
    p = PointerRod()
    p.arm(300, 500)
    assert p.angle(510) < 0.0
    assert p.angle(490) == 0.0
