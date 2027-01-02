"""合わせた後の振り返り（game/replay.py）。"""

import re
import struct
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from theawase.game import replay as R
from theawase.game.session import GameSession, Phase, RoundResult

IOS = Path(__file__).resolve().parents[1] / "ios"


def read(data):
    ver, n_fish, n, awase, *shape = R.HEAD.unpack_from(data)
    size = R.FRAME.size + 2 * R.BAIT.size + n_fish * R.FISH.size
    assert ver == R.VERSION and len(data) == R.HEAD.size + n * size
    return n_fish, awase, shape, [data[R.HEAD.size + i * size:][:size] for i in range(n)]


def test_only_after_the_result_and_only_the_last_seconds():
    s, rec = GameSession(seed=1), R.ReplayRecorder()
    for _ in range(330):
        s.update(1 / 60, s.rest_angle)
        rec.feed(s)
    assert rec.encode(s) is None  # 待っている間は出さない
    s.phase, s.awase_t = Phase.AWASE, s.world.t - 0.1
    assert rec.encode(s) is None
    s.phase = Phase.RESULT
    s.result = RoundResult("miss", s.awase_t, "空振り", "")
    rec.feed(s)
    data = rec.encode(s)
    n_fish, awase, shape, frames = read(data)
    assert n_fish == 1 and shape == [600, 900, 100, 31]
    assert awase == pytest.approx(R.BEFORE * 1000, abs=40)
    t = [struct.unpack_from("<H", f)[0] for f in frames]
    assert t == sorted(t) and t[-1] == pytest.approx(awase + 100, abs=2) and max(b - a for a, b in zip(t, t[1:])) < 60
    assert len(data) < 6000
    # 位置は 0.2 mm の刻みで戻る
    v, snap = R.FRAME.unpack_from(frames[-1]), s.snapshot
    assert v[2] * R.UNIT == pytest.approx(snap.float_top[1], abs=R.UNIT) and v[7] / 100 == pytest.approx(snap.float_exposure_marks, abs=0.01)
    bait = R.BAIT.unpack_from(frames[-1], R.FRAME.size + R.BAIT.size)
    assert bait[1] * R.UNIT == pytest.approx(snap.baits[1].pos[1], abs=R.UNIT) and bait[3] == R.BAIT_STATES[snap.baits[1].state]
    fish = R.FISH.unpack_from(frames[-1], R.FRAME.size + 2 * R.BAIT.size)
    assert fish[1] * R.UNIT == pytest.approx(snap.fish[0].mouth3[1], abs=R.UNIT)
    # 魚が自分で掛かった投には、合わせの時刻がない
    s.result = RoundResult("self_hooked", s.world.t, "向こう合わせ", "", struck=False)
    assert read(rec.encode(s))[1] == R.NO_AWASE
    s.result = RoundResult("sim_error", s.world.t, "", "", struck=False)
    assert rec.encode(s) is None
    # 打ち返した後に、前の投を出さない
    s.recast()
    assert rec.encode(s) is None
    rec.feed(s)
    assert rec.encode(s) is None


def test_hook_is_drawn_at_the_lip_while_it_holds():
    """物理の位置はハリの目。張って口の外へ出ても、掛かっている間は口先に描く。外れたハリと口の奥のハリは動かさない。"""
    fish = [NS(name="f", mouth3=(1.0, -1.0, 0.0), pos3=(1.17, -1.03, 0.0))]
    at = lambda x, state, holder="f": R.hook_position(NS(pos=(x, -0.99), pos3=(x, -0.99, 0.0), state=state, holder=holder), fish)[:2]
    assert at(0.99, "hooked") == at(0.99, "in_mouth") == (1.0, -1.0)
    assert at(1.02, "hooked") == (1.02, -0.99)
    assert at(0.99, "free", None) == at(0.99, "foul") == (0.99, -0.99)
    # 実際の 1 投（見本）の最後のコマ: 口掛かりで、ハリは口先にある
    last = read((IOS / "tools" / "replay_sample.bin").read_bytes())[3][-1]
    x, y, _, state = R.BAIT.unpack_from(last, R.FRAME.size + R.BAIT.size)
    assert state == R.BAIT_STATES["hooked"] and (x, y) == R.FISH.unpack_from(last, R.FRAME.size + 2 * R.BAIT.size)[:2]


def test_app_sends_the_replay_once_after_the_result():
    from theawase.game.app import App

    sent, s = [], NS(phase=Phase.FISHING)
    app = NS(session=s, replay=NS(feed=lambda s: sent.append("feed"), encode=lambda s: b"x"), _phone_view=lambda: "view",
             phone=NS(server=NS(show=sent.append, replay=sent.append)))
    for phase in (Phase.FISHING, Phase.AWASE, Phase.RESULT, Phase.RESULT):
        before, s.phase = s.phase, phase
        App._phone_replay(app, before)
    assert sent == ["feed", "feed", "feed", "view", b"x"]


def test_swift_side_reads_the_same_layout():
    src = (IOS / "TheAwaseRod" / "Replay.swift").read_text(encoding="utf-8")
    num = lambda name: int(re.search(rf"static let {name}(?:: UInt8)? = (\d+)", src)[1])
    assert (num("version"), num("headSize"), num("frameSize"), num("baitSize"), num("fishSize")) == (
        R.VERSION, R.HEAD.size, R.FRAME.size, R.BAIT.size, R.FISH.size)
    assert num("sized") == R.VERSION_SIZED
    assert float(re.search(r"static let unit = (\S+)", src)[1]) == R.UNIT
    assert [int(v) for v in re.findall(r"case \w+ = (\d+)", src)] == list(R.BAIT_STATES.values())
    from theawase.core.tackle import BaitState
    assert {b.value for b in BaitState} == set(R.BAIT_STATES)
    read((IOS / "tools" / "replay_sample.bin").read_bytes())  # 画面の見本も今の形式


def test_recording_is_thinned_out():
    """60 コマ/秒の画面から、毎秒 30 コマに間引いて録る。"""
    s, rec = GameSession(seed=1), R.ReplayRecorder()
    for _ in range(60):
        s.update(1 / 60, s.rest_angle)
        rec.feed(s)
    assert 25 <= len(rec._snaps) <= 35
