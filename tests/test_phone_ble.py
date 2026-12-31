"""専用の iPhone アプリとの Bluetooth（game/phone_ble.py）。電波の代わりに、代用の子プロセスと代用の bleak を使う。"""

import asyncio
import json
import math
import re
import struct
import sys
import time
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from theawase.game import phone_ble as B
from theawase.game.phone import PhoneStream, PhoneView
from theawase.game.session import GameSession, Phase

from test_game_session import fake_app  # noqa: F401

SWIFT = Path(__file__).resolve().parents[1] / "ios" / "TheAwaseRod" / "Wire.swift"


def packet(samples, echo=0, sid=7, cmd_id=0, cmd=0, ver=B.VERSION):
    """アプリが送る通知（Wire.swift の packet と同じ並び）。samples は (時刻 s, 仰角 rad)。"""
    out = struct.pack("<BBHHBB", ver, echo, sid, cmd_id, cmd, len(samples))
    for t, e in samples:
        out += struct.pack("<Ihhh", round(t * 1e4), 0, round(32767 * math.cos(e)), round(32767 * math.sin(e)))
    return out


def test_packet_roundtrip_and_rejects_garbage():
    p = B.parse_packet(packet([(0.5, 0.3), (0.51, 0.4)], echo=9, cmd_id=2, cmd=1))
    assert (p["echo"], p["sid"], p["cmds"]) == (9, "7", [(2, "recast")])
    t, d = p["samples"][1]
    assert t == pytest.approx(0.51) and math.asin(d[2]) == pytest.approx(0.4, abs=1e-4)
    good = packet([(0.5, 0.3)])
    assert len(good) <= 20  # 最小の通知の長さにも 1 標本は載る
    for bad in (b"", good[:-1], good + b"x", packet([(0.5, 0.3)], ver=1), good[:-6] + bytes(6)):
        with pytest.raises(ValueError):
            B.parse_packet(bad)


def test_state_message_is_cut_between_characters():
    m = B.state_message([4, 1, 3, 70000, "ウキを見て"], 15)
    assert len(m) <= 15 and m[:7] == bytes([B.MSG_STATE, 4, 1, 3, 0, 255, 255]) and m[7:].decode() == "ウキ"


def test_old_app_is_reported():
    link = B.BleLink(PhoneStream(), [sys.executable, "-c", CHILD, packet([(1.0, 0.3)], ver=1).hex()])
    until(lambda: link.stage == "old")
    link.close()
    from theawase.game.app import APP_STAGE
    assert "版" in APP_STAGE["old"][0]


def test_swift_side_uses_the_same_values():
    src = SWIFT.read_text(encoding="utf-8")
    for name, uuid in (("service", B.SERVICE_UUID), ("motion", B.MOTION_UUID), ("control", B.CONTROL_UUID), ("replay", B.REPLAY_UUID)):
        assert f'static let {name} = CBUUID(string: "{uuid}")' in src
    num = lambda pat: int(re.search(pat, src)[1])
    assert num(r"version: UInt8 = (\d+)") == B.VERSION
    assert num(r"headSize = (\d+)") == B._HEAD.size and num(r"sampleSize = (\d+)") == B._SAMPLE.size
    cases = {k: int(v) for k, v in re.findall(r"case (\w+) = (\d+)", src)}
    assert {v: k for k, v in cases.items() if k in ("recast", "rearm")} == B.COMMANDS
    assert (cases["state"], cases["haptic"], cases["ping"]) == (B.MSG_STATE, B.MSG_HAPTIC, B.MSG_PING)
    assert {k.replace("catched", "catch"): v for k, v in cases.items() if k.replace("catched", "catch") in B.HAPTICS} == B.HAPTICS
    # 画面の段階と結果の番号（Swift はキャメルケース）
    screens = SWIFT.with_name("Screens.swift").read_text(encoding="utf-8")
    for enum, table in (("RodPhase", B.PHASES), ("RodOutcome", B.OUTCOMES)):
        body = re.search(rf"enum {enum}: UInt8 \{{(.*?)\n\}}", screens, re.S)[1]
        camel = lambda s: re.sub(r"_(\w)", lambda m: m[1].upper(), s) or "none"
        assert {k: int(v) for k, v in re.findall(r"case (\w+) = (\d+)", body)} == {camel(k): v for k, v in table.items()}
    from theawase.game.session import RESULT_TEXT
    assert set(RESULT_TEXT) == set(B.OUTCOMES) - {""}


def until(cond, seconds=5.0):
    t = time.time() + seconds
    while not cond() and time.time() < t:
        time.sleep(0.01)
    assert cond()


CHILD = """
import json, sys, time
def out(m): print(json.dumps(m), flush=True)
out({"g": "scan"})
out({"t": time.perf_counter(), "p": sys.argv[1]})
out({"r": 0.04})
for line in sys.stdin:
    out({"g": "link", "e": line.strip()})
"""


def test_link_passes_samples_and_messages_through_the_child():
    st = PhoneStream()
    link = B.BleLink(st, [sys.executable, "-c", CHILD, packet([(1.0, 0.3)], cmd_id=1, cmd=2).hex()])
    try:
        until(lambda: st.latency() is not None)
        assert link.stage == "ready"
        assert st.read(time.perf_counter())[2] == pytest.approx(math.sin(0.3), abs=1e-3)
        assert st.take_commands() == ["rearm"]
        link.haptic("catch")
        until(lambda: link.stage == "link")
        assert json.loads(link.detail) == {"h": 2}
        link.show(PhoneView("result", "あ", "miss", 1, 2))
        until(lambda: json.loads(link.detail) == {"v": [4, 7, 1, 2, "あ"]})
    finally:
        link.close()
    assert link._proc.returncode == 0 and not link.dead


def test_link_survives_a_killed_child_and_a_missing_library():
    """macOS に強制終了されても、ゲームは落ちずに理由を出せる。"""
    link = B.BleLink(PhoneStream(), [sys.executable, "-c", "import os; os.abort()"])
    until(lambda: link.stage == "crash")
    link.haptic("strike")
    link.show(PhoneView())
    assert link.dead
    link.close()
    link = B.BleLink(PhoneStream(), [sys.executable, "-c",
                     "import sys, runpy; sys.modules['bleak'] = None; runpy.run_module('theawase.game.phone_ble', run_name='__main__')"])
    until(lambda: link.stage == "missing")
    link.close()
    assert link.stage == "missing"


def test_worker_connects_sends_and_reconnects(monkeypatch):
    """代用の bleak で、探す → つなぐ → 文・振動・ping を送る → 切れたら探し直す、を通す。"""
    bleak = pytest.importorskip("bleak")
    log, wrote, clients, replays = [], [], [], []

    class Client:
        def __init__(self, device, disconnected_callback, timeout):
            self.lost, self.device = disconnected_callback, device
            self.services = NS(get_characteristic=lambda u: NS(uuid=u, max_write_without_response_size=20))
            clients.append(self)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            log.append("closed")

        async def start_notify(self, uuid, cb):
            assert uuid == B.MOTION_UUID
            self.cb = cb

        async def write_gatt_char(self, ch, data, response):
            assert response is (ch.uuid == B.REPLAY_UUID)
            if response:
                await asyncio.sleep(0.005)
                replays.append(bytes(data))
                return
            wrote.append(bytes(data))
            if data[0] == B.MSG_PING:
                self.cb(None, bytearray(packet([(0.0, 0.1)], echo=data[1])))

    async def find(filt, timeout, service_uuids):
        assert filt(None, NS(service_uuids=[B.SERVICE_UUID.lower()])) and not filt(None, NS(service_uuids=[]))
        return "iphone"

    monkeypatch.setattr(bleak, "BleakClient", Client)
    monkeypatch.setattr(bleak, "BleakScanner", NS(find_device_by_filter=find))
    monkeypatch.setattr(B, "RESEND", 0.02)

    async def main():
        w = B._Worker(log.append)
        task = asyncio.ensure_future(w.run())
        await w.command({"v": [1, 0, 0, 0, "構え"]})  # つながる前の文は、つながってから届く
        await asyncio.sleep(0.05)
        await w.command({"h": 1})
        # 振り返りは分けて届く。送っている間も振動は待たされず、次の投へ移ると残りは送らない
        await w.command({"v": [4, 1, 1, 1, ""]})
        await w.command({"m": bytes(range(50)).hex()})
        await asyncio.sleep(0.05)
        assert [r[:3] for r in replays] == [bytes([1, i, 3]) for i in range(3)] and b"".join(r[3:] for r in replays) == bytes(range(50))
        await w.command({"m": bytes(170).hex()})
        await asyncio.sleep(0.008)
        await w.command({"h": 2})
        assert wrote[-1] == bytes([B.MSG_HAPTIC, 2]) and len(replays) < 13
        await w.command({"v": [1, 0, 1, 1, ""]})
        n = len(replays)
        await asyncio.sleep(0.03)
        assert len(replays) == n
        clients[0].lost(None)
        await asyncio.sleep(0.05)
        assert len(clients) >= 2
        w.stop.set()
        await asyncio.wait_for(task, 1.0)

    asyncio.run(main())
    assert B.state_message([1, 0, 0, 0, "構え"], 20) in wrote and bytes([B.MSG_HAPTIC, 1]) in wrote
    assert {"m": 50} == {k: v for m in log if isinstance(m, dict) and "m" in m for k, v in m.items() if k == "m"}
    assert B.replay_chunks(bytes(5000), 1, 20) == []  # 小さすぎる書き込みに無理に詰めない
    stages = [m["g"] for m in log if isinstance(m, dict) and "g" in m]
    assert stages[:4] == ["scan", "link", "scan", "link"]
    assert any("r" in m for m in log if isinstance(m, dict)) and log.count("closed") == len(clients)


def test_haptics_only_for_own_action_and_results(fake_app, monkeypatch):  # noqa: F811
    """振動の合図は、構え・合わせ・その結果だけ。魚が吸い込んでも、合わせる前に離しても送らない。空振りも送らない。"""
    from theawase.game.config import InputConfig

    A, pg, _ = fake_app
    buzz, made = [], []

    def link(stream):
        made.append(NS(kind="app", status="", stage="scan", detail="", dead=False, haptic=buzz.append, show=lambda v: None, replay=None, close=lambda: None))
        return made[-1]

    monkeypatch.setattr(B, "BleLink", link)
    app = A.App(GameSession(seed=1), app_factory=lambda: A.PhoneInput(InputConfig(), app=True))
    s = app.session
    key = lambda k: app.handle_event(NS(type=pg.KEYDOWN, key=k))
    key(pg.K_b)
    assert app.use_phone and app.phone_waiting
    app.phone.connected = True

    def play(*steps):
        """session.update の代わりに、フェーズを順に進める。"""
        steps = iter(steps)

        def update(dt, angle, yaw):
            s.phase, kind, *ev = next(steps)
            s.awase_t = 1.0
            s.world.events.extend(NS(kind=k, t=t, detail={}) for k, t in ev)
            s.result = NS(kind=kind, awase_yaw=0.0) if kind else None
        monkeypatch.setattr(s, "update", update)

    F, W, R = Phase.FISHING, Phase.AWASE, Phase.RESULT
    for steps, want in (([(F, None)] * 3, []),
                        ([(W, None), (W, None), (R, "hooked"), (R, "hooked")], ["strike", "catch"]),
                        ([(F, None), (W, None), (R, "miss")], ["strike"]),
                        # 合わせる前の出来事（t < awase_t）は、合わせた後にも送らない
                        ([(F, None, ("slipped", 0.5), ("foul", 0.6)), (W, None), (R, "miss")], ["strike"]),
                        # 抜けたのは起きた時に 1 回だけ。結果の確定で重ねない
                        ([(W, None), (W, None, ("slipped", 1.1)), (W, None, ("slipped", 1.2)), (R, "slipped")], ["strike", "slip"]),
                        ([(W, None), (R, "tippet_break")], ["strike", "snap"]),
                        ([(F, None), (R, "self_hooked")], ["heavy"]),
                        ([(F, None), (R, "hooked"), (R, "hooked")], ["catch"])):
        s.world.events.clear()
        s.world.events.append(NS(kind="capture", t=0.0, detail={}))
        buzz.clear()
        s.phase = F
        play(*steps)
        for _ in steps:
            app.update(1 / 60, 0.0)
        assert buzz == want
    # 構えが決まったら 1 回
    buzz.clear()
    s.phase = F
    play(*[(F, None)] * 3)
    app.phone.rod.pointer.request_arm()
    for armed in (False, True, True):
        monkeypatch.setattr(type(app.phone.rod), "armed", property(lambda self, a=armed: a))
        app.update(1 / 60, 0.0)
    assert buzz == ["armed"]
    # 止まった接続（許可の忘れなど）は、マウスに戻してもう一度選ぶと作り直す
    made[0].dead = True
    key(pg.K_b)
    assert not app.use_phone
    key(pg.K_b)
    assert app.use_phone and len(made) == 2
    app.close()
