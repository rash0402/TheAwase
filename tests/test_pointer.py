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
    p.arm(300, 540)  # 手が上がったまま Space
    assert _move(p, 540, 680, 0.4) == 0.0  # 下げる動きで竿は動かない
    _move(p, 680, 680, REST_TIME + 0.1)
    assert _move(p, 680, 540, 0.15) == pytest.approx(first)
    assert first == pytest.approx((140 - 14) / 350)


def test_moving_down_and_back_without_rest_is_not_a_lift():
    """基準より下へ動かしてすぐ戻すだけでは竿は立たない（下げて戻す動きを合わせにしない）。"""
    p = PointerRod()
    p.arm(300, 600)
    assert _move(p, 600, 680, 0.15) == 0.0
    assert _move(p, 680, 600, 0.15) == 0.0


def test_rearming_keeps_sideways_angle():
    p = PointerRod()
    p.arm(300, 600)
    yaw = p.yaw(420)
    assert yaw > 0.2
    _move(p, 680, 680, REST_TIME + 0.1, x=500.0, yaw=yaw)
    assert p.ref_y == 680
    assert p.yaw(500.0) == pytest.approx(yaw)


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
    """速く下げて手が窓の下へ出ると、カーソルは下端で止まって見える。それを構え直しにせず、
    手を元の高さへ戻しても竿は立たない（実機の報告「下へ速めに動かすと合わせになり、ハリが上へ走る」）。"""
    p = PointerRod()
    p.arm(300, 500)
    _move(p, 500, 500, 3.0)  # 構えてしばらく待つ
    _move(p, 500, 718, 0.05)
    for _ in range(int(3.0 / DT)):  # 手は窓の外。カーソルは下端に張り付いたまま
        p.track(DT, 300, 718, 0.0, pinned=True)
    assert p.ref_y == 500
    assert _move(p, 718, 500, 0.15) == 0.0


def test_lowering_and_resting_then_returning_is_not_a_lift():
    """構えてしばらく後（打ち返し直後でない）に、手を下げて少し止めてから戻しても竿は立たない。"""
    p = PointerRod()
    p.arm(300, 500)
    _move(p, 500, 500, 3.0)
    _move(p, 500, 600, 0.1)
    _move(p, 600, 600, 1.0)
    assert _move(p, 600, 500, 0.15) == 0.0


def test_downward_motion_inside_band_is_reported():
    """下への動きは遊びなしで負の角度として返す（竿は止まるが、判定が下げ始めを知るため）。上は遊びの外から。"""
    p = PointerRod()
    p.arm(300, 500)
    assert p.angle(510) < 0.0
    assert p.angle(490) == 0.0
