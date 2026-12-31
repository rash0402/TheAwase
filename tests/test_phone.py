"""iPhone の姿勢 → 竿の角度（game/phone.py）と、その受信（game/phone_server.py）。"""

import http.client
import json
import math
import random
import shutil
import ssl

import pytest

from theawase.game.phone import PhoneRod, PhoneStream, rod_vector
from theawase.game.session import GameSession, Phase

DT = 1 / 60


def _dir(elev, heading):
    """仰角と、右回りの方位（rad）から竿の向き。端末の α は左回りが正。"""
    return rod_vector(-math.degrees(heading), math.degrees(elev))


def _arm(rod, elev=0.3, heading=0.0, seconds=0.5):
    for _ in range(int(seconds / DT)):
        rod.update(DT, _dir(elev, heading))


def test_rod_vector_axes():
    """W3C の定義: α=β=0 で端末の上端は水平の y、β=90° で真上。α は上から見て左回り。"""
    assert rod_vector(0, 0) == pytest.approx((0, 1, 0))
    assert rod_vector(0, 90) == pytest.approx((0, 0, 1))
    assert rod_vector(90, 0) == pytest.approx((-1, 0, 0))


@pytest.mark.parametrize("heading0", [0.0, 3.1, -3.1])  # 方位の ±180° の継ぎ目をまたいでも同じ
def test_lift_and_yaw(heading0):
    r = PhoneRod(gain=0.7, band=0.04)
    _arm(r, 0.3, heading0)
    assert r.armed
    r.update(DT, _dir(0.3 + 0.44, heading0 + 0.24))
    assert r.angle == pytest.approx(0.7 * 0.40)
    assert r.yaw == pytest.approx(0.7 * 0.20)
    r.update(DT, _dir(0.3 - 0.2, heading0))
    assert r.angle == pytest.approx(-0.14)  # 下げは遊びなしで負（判定が下げ始めを知るため）


def test_tremor_does_not_move_the_rod():
    """手持ちの揺れ（±1.4°）では構えられ、構えた後も竿は動かない。"""
    r, rng = PhoneRod(), random.Random(1)
    for i in range(600):
        s = math.sin(2 * math.pi * 1.3 * i * DT)
        r.update(DT, _dir(0.3 + 0.012 * s + rng.gauss(0, 0.001), 0.012 * s))
        if r.armed:
            assert r.angle <= 0.0 and r.yaw == 0.0
    assert r.armed


def test_over_the_top_stays_continuous():
    """大きく立てて真上を越えても、仰角も左右の振りも跳ねない。"""
    r = PhoneRod(gain=1.0, band=0.0)
    _arm(r, 0.6)
    last = 0.0
    for i in range(1, 121):
        r.update(DT, _dir(0.6 + 0.01 * i, 0.0))
        assert r.angle - last == pytest.approx(0.01, abs=1e-6)
        assert abs(r.yaw) < 1e-6
        last = r.angle


def test_heading_drift_is_absorbed_but_rest_height_is_not():
    """方位のずれは竿掛けの間に吸収する。仰角の基準は、下げて長く止めても置き直さない。"""
    r = PhoneRod()
    _arm(r)
    for i in range(3600):
        r.update(DT, _dir(0.3, math.radians(10) * i / 3600))  # 1 分で 10°
        assert r.yaw == 0.0
    h = math.radians(10)
    _arm(r, 0.1, h, 5.0)
    r.update(DT, _dir(0.3, h))
    assert r.angle == pytest.approx(0.0, abs=1e-9)


def test_rearm_waits_for_the_hand_to_return():
    """上げた手のまま打ち返しても、前の構えの高さへ戻るまで構えない。構え直しならその高さで構える。"""
    r = PhoneRod()
    _arm(r)
    r.request_arm()
    _arm(r, 0.8, seconds=2.0)
    assert not r.armed and "戻して" in r.hint
    _arm(r, 0.3)
    assert r.armed
    r.request_arm(recalibrate=True)
    _arm(r, 0.8)
    assert r.armed
    r.request_arm(recalibrate=True)
    _arm(r, 1.4)  # 立てすぎ
    assert not r.armed


# ---------------------------------------------------------------- 通信の揺らぎ
def _deliver(arrivals, path, delay=0.03, offset=123.4, seconds=2.0):
    """時刻 → 仰角 path を 60 Hz で標本化し、arrivals(k) 秒遅れて届くとして、画面の 60 fps で読んだ仰角の列。"""
    st = PhoneStream(delay)
    n = int(seconds * 60)
    queue = sorted((k / 60 + arrivals(k), k) for k in range(n))
    out = []
    for f in range(n):
        now = f / 60 + 0.004
        while queue and queue[0][0] <= now:
            t, k = queue.pop(0)
            st.push(t + offset, "a", [(k, 1000 * k / 60, 0.0, math.degrees(path(k / 60)))])
        d = st.read(now + offset)
        out.append(None if d is None else math.asin(d[2]))
    return out


def _swing(t):
    u = min(max((t - 1.0) / 0.15, 0.0), 1.0)
    return 0.3 + 0.45 * (0.5 - 0.5 * math.cos(math.pi * u))


def _peak(e):
    return max((b - a) * 60 for a, b in zip(e, e[1:]) if a is not None)


def test_jitter_does_not_exaggerate_the_swing():
    rng = random.Random(3)
    true = 0.45 * math.pi / 2 / 0.15
    assert _peak(_deliver(lambda k: 0.005, _swing)) == pytest.approx(true, rel=0.05)
    # 揺らぎ（0〜20 ms）: ならす
    assert _peak(_deliver(lambda k: 0.005 + rng.uniform(0, 0.02), _swing)) < 1.05 * true
    # 振りの途中で 100 ms 止まってまとめて届く: 早送りは 1.5 倍まで
    burst = _deliver(lambda k: max(0.005, 1.17 - k / 60) if k >= 64 else 0.005, _swing)
    assert _peak(burst) < 1.55 * true
    assert burst[-1] == pytest.approx(0.75, abs=1e-6)


def test_stream_reorders_disconnects_and_rejects_second_phone():
    st = PhoneStream(0.0)
    s = [(k, 10.0 * k, 0.0, float(k)) for k in range(5)]
    assert st.push(1.0, "a", s[:3])["ack"] == 2
    assert st.push(1.01, "a", s[1:5], [(1, "recast")])["ack"] == 4
    assert st.push(1.02, "a", s[:2], [(1, "recast"), (2, "bad")]) == {"ack": 4, "cmd": 2}  # 追い越された古い便
    assert st.take_commands() == ["recast"] and st.take_commands() == []
    assert st.push(1.1, "b", s) is None
    assert st.read(1.1) is not None
    assert st.read(2.0) is None
    assert st.push(2.0, "b", s[:1]) is not None


# ---------------------------------------------------------------- 合わせの判定まで
@pytest.mark.slow
def test_phone_trajectories_down_sideways_and_up():
    """下・横・斜めの手の動きを iPhone の姿勢で流す（マウスの test_hand_trajectories_... と同じ約束）。"""
    def run(path, seconds):
        s, r = GameSession(seed=4), PhoneRod()
        _arm(r)
        lift = 0.0
        for k in range(int(seconds * 60)):
            e, h = path(k / 60)
            r.update(DT, _dir(0.3 + e, h))
            s.update(DT, s.rest_angle + r.angle, r.yaw)
            lift = max(lift, s.world.rod.hand_angle - s.rest_angle)
            if s.phase is not Phase.FISHING:
                return True, lift
        return False, lift

    ease = lambda t, T: 0.5 - 0.5 * math.cos(math.pi * min(max(t / T, 0.0), 1.0))
    for name, path in {
        "下": lambda t: (-0.5 * ease(t, 0.12), 0.0),
        "下→2.5 s→戻す": lambda t: (-0.4 * (ease(t, 0.15) - ease(t - 2.65, 0.25)), 0.0),
        "右下": lambda t: (-0.4 * ease(t, 0.12), 0.3 * ease(t, 0.12)),
    }.items():
        hit, lift = run(path, 3.5)
        assert not hit and lift < 1e-6, name
    for name, path in {
        "真横": lambda t: (0.0, 0.7 * ease(t, 0.15)),
        "横 弧": lambda t: (0.11 * math.sin(math.pi * min(t / 0.3, 1.0)), 0.9 * min(t / 0.3, 1.0)),
    }.items():
        assert not run(path, 1.5)[0], name
    for deg in (0, 30, -55):
        a = math.radians(deg)
        assert run(lambda t: (0.5 * math.cos(a) * ease(t, 0.15), 0.5 * math.sin(a) * ease(t, 0.15)), 1.0)[0], deg


# ---------------------------------------------------------------- サーバ
@pytest.fixture
def server(tmp_path):
    if shutil.which("openssl") is None:
        pytest.skip("openssl がない")
    from theawase.game.phone_server import PhoneServer

    srv = PhoneServer(PhoneStream(), "127.0.0.1", 18443, tmp_path / "phone")
    yield srv
    srv.close()


def test_server_serves_page_and_takes_samples_over_tls(server, tmp_path):
    ctx = ssl.create_default_context(cafile=str(tmp_path / "phone" / "server.crt"))  # 名前と期限も検査される
    c = http.client.HTTPSConnection("127.0.0.1", server.port, context=ctx, timeout=5)
    path = server.url.split(str(server.port))[1]

    def req(method, p, body=None):
        c.request(method, p, body)
        r = c.getresponse()
        return r.status, r.read()

    st, page = req("GET", path)
    assert st == 200 and b"deviceorientation" in page
    server.status = "そのまま止めると構えます"
    body = {"id": "x", "s": [[0, 5.0, 10.0, 20.0]], "c": [[1, "recast"]], "r": 8.0}
    st, res = req("POST", path + "s", json.dumps(body))
    assert st == 200 and json.loads(res) == {"ack": 0, "cmd": 1, "msg": server.status}
    assert server.stream.take_commands() == ["recast"]
    assert server.stream.latency() == pytest.approx(0.034)
    for bad in ("{", "[]", '{"id":"x","s":[[0]]}', '{"id":"x","s":[[1,NaN,0,0]]}', '{"id":"x","s":[[1,1e999,0,0]]}'):
        assert req("POST", path + "s", bad)[0] == 400, bad
    assert req("GET", "/")[0] == 404
    assert req("POST", "/wrong/s", "{}")[0] == 404
    assert (tmp_path / "phone" / "server.key").stat().st_mode & 0o077 == 0
    # 証明書と合言葉は使い回す
    from theawase.game.phone_server import ensure_certificate, ensure_token
    before = (tmp_path / "phone" / "server.crt").read_bytes()
    assert ensure_certificate(["127.0.0.1"], tmp_path / "phone")[0].read_bytes() == before
    assert ensure_token(tmp_path / "phone") in server.url
    # アドレスが変われば作り直す
    assert ensure_certificate(["127.0.0.1", "10.0.0.2"], tmp_path / "phone")[0].read_bytes() != before


def test_server_reports_how_far_the_phone_got(server):
    """止まった場所が分かるように段階を進める。放置された接続や http:// で後の接続が止まらない。"""
    import socket
    import time

    addr = ("127.0.0.1", server.port)
    path = server.url.split(str(server.port))[1]

    def until(stage):
        t = time.time() + 5
        while server.stage != stage and time.time() < t:
            time.sleep(0.01)
        assert server.stage == stage

    assert server.stage == "none"
    idle = [socket.create_connection(addr) for _ in range(10)]
    idle[0].send(b"\x16\x03\x01")  # 握手の途中で黙る
    until("tcp")
    with socket.create_connection(addr, timeout=5) as c:
        c.sendall(f"GET {path} HTTP/1.1\r\nHost: x\r\n\r\n".encode())
        assert f"Location: {server.url}".encode() in c.recv(1000)
    ctx = ssl._create_unverified_context()
    c = http.client.HTTPSConnection(*addr, context=ctx, timeout=5)
    c.request("GET", path)
    c.getresponse().read()
    until("page")
    for g, want in (("open", "open"), ("ask", "ask"), ("bogus", "ask"), ("none", "ask")):
        c.request("POST", path + "s", json.dumps({"id": "x", "s": [], "g": g}))
        assert c.getresponse().read()
        assert server.stage == want
    for k in idle:
        k.close()


def test_wifi_address_is_preferred_over_vpn():
    from theawase.game.phone_server import pick_addresses

    mac = """lo0: flags=8049<UP,LOOPBACK> mtu 16384
\tinet 127.0.0.1 netmask 0xff000000
en0: flags=8863<UP,BROADCAST> mtu 1500
\tinet6 fe80::1%en0 prefixlen 64
\tinet 192.168.1.23 netmask 0xffffff00 broadcast 192.168.1.255
en5: flags=8863<UP> mtu 1500
\tinet 169.254.7.7 netmask 0xffff0000
bridge100: flags=8a63<UP> mtu 1500
\tinet 192.168.2.1 netmask 0xffffff00
utun4: flags=8051<UP,POINTOPOINT> mtu 1380
\tinet 10.8.0.2 --> 10.8.0.1 netmask 0xffffffff
"""
    assert pick_addresses(mac, "10.8.0.2") == ["192.168.1.23", "192.168.2.1", "10.8.0.2"]
    assert pick_addresses("", None) == ["127.0.0.1"]


STATUS = {"BackendState": "Running", "CertDomains": ["mac.tail1.ts.net"],
          "Self": {"TailscaleIPs": ["100.101.1.2", "fd7a::1"], "DNSName": "mac.tail1.ts.net."},
          "Peer": {"k": {"OS": "iOS", "Online": True}}}


def test_tailscale_address_comes_first_when_the_phone_is_on_the_tailnet():
    from theawase.game.phone_server import pick_addresses
    from theawase.game.tailscale import is_tailscale_address, parse_status

    mac = """en0: flags=1
\tinet 192.168.1.23 netmask 0xffffff00
utun4: flags=1
\tinet 100.101.1.2 --> 100.101.1.2 netmask 0xffffffff
"""
    net = parse_status("ts", json.dumps(STATUS))
    assert (net.address, net.name, net.https, net.phone_online) == ("100.101.1.2", "mac.tail1.ts.net", True, True)
    assert pick_addresses(mac, "192.168.1.23", net) == ["100.101.1.2", "192.168.1.23"]
    off = parse_status("ts", json.dumps({**STATUS, "Peer": None, "CertDomains": None}))
    assert not off.https and pick_addresses(mac, "192.168.1.23", off) == ["192.168.1.23", "100.101.1.2"]
    for bad in ("", "[]", "{}", json.dumps({**STATUS, "BackendState": "Stopped"})):
        assert parse_status("ts", bad) is None
    assert is_tailscale_address("100.101.1.2") and is_tailscale_address("mac.tail1.ts.net")
    assert not is_tailscale_address("100.1.1.2") and not is_tailscale_address("192.168.1.2")


def test_tailscale_serve_runs_only_while_the_game_runs(tmp_path, monkeypatch):
    """tailscale コマンドの代用品で、中継の開始・終了・失敗・HTTPS が無効のときの案内を確かめる。"""
    from theawase.game import tailscale as T
    from theawase.game.phone_server import PhoneServer

    if shutil.which("openssl") is None:
        pytest.skip("openssl がない")
    cli, args = tmp_path / "ts", tmp_path / "args"
    cli.write_text(f'#!/bin/sh\necho "$@" > {args}\nexec sleep 60\n')
    cli.chmod(0o755)
    net = T.Tailnet(str(cli), "100.101.1.2", "mac.tail1.ts.net", True, True)
    monkeypatch.setattr(T, "find", lambda: net)
    srv = PhoneServer(PhoneStream(), None, 18453, tmp_path / "p", use_serve=True)
    assert args.read_text().split() == ["serve", "--https=10443", f"https+insecure://127.0.0.1:{srv.port}"]
    assert srv.url.startswith("https://mac.tail1.ts.net:10443/") and srv._serve._proc.poll() is None
    srv.close()
    assert srv._serve._proc.poll() is not None
    cli.write_text("#!/bin/sh\necho denied; exit 1\n")
    with pytest.raises(RuntimeError, match="denied"):
        T.Serve(net, 1)
    net.https = False
    with pytest.raises(RuntimeError, match="Enable HTTPS"):
        T.Serve(net, 1)


# ---------------------------------------------------------------- App との接続（描画は代用品）
from test_game_session import fake_app  # noqa: E402,F401


def test_app_with_phone(fake_app, monkeypatch):  # noqa: F811
    """C で切り替え → つながるまで時間が止まる → 構え → 合わせ → iPhone のボタンで打ち返し → 切れたら止まる。"""
    from types import SimpleNamespace as NS

    import theawase.game.phone_server as PS
    from theawase.game.config import InputConfig

    A, pg, _ = fake_app
    now, k, views = [100.0], [0], []
    monkeypatch.setattr(PS, "PhoneServer", lambda *a, **kw: NS(status="", url="https://x/", stage="none", hosts=["x"], host_index=0,
                                                                kind="web", dead=False, haptic=lambda n: None,
                                                                show=views.append))
    app = A.App(GameSession(seed=1), phone_factory=lambda: A.PhoneInput(InputConfig(), clock=lambda: now[0]))
    s = app.session

    def frames(seconds, e0=None, e1=None, cmds=()):
        n = int(seconds * 60)
        for i in range(1, n + 1):
            now[0] += DT
            if e0 is not None:
                e = e0 + ((e1 if e1 is not None else e0) - e0) * i / n
                app.phone.stream.push(now[0], "a", [(k[0], 1000 * now[0], 0.0, math.degrees(e))], cmds)
                k[0] += 1
            app.update(DT, *app.rod_input(DT))

    app.handle_event(NS(type=pg.KEYDOWN, key=pg.K_c))
    frames(0.5)
    assert app.phone_waiting and s.world.t == 0.0
    frames(0.6, 0.3)
    assert app.armed and s.world.t > 0.0
    frames(0.15, 0.3, 0.8)
    frames(0.1, 0.8)
    assert s.phase is Phase.AWASE
    assert s.world.rod.hand_angle - s.rest_angle == pytest.approx(0.7 * (0.5 - 0.04), abs=1e-3)
    frames(0.5, 0.8, cmds=[(1, "recast")])
    assert s.round_no == 1 and not app.armed and "戻して" in views[-1].text
    frames(0.2, 0.8, 0.3)
    frames(0.5, 0.3)
    assert app.armed and s.phase is Phase.FISHING
    app.set_paused(True)
    frames(0.3, 0.3, 0.9)  # 停止中に持ち上げても、再開で竿は跳ねない
    app.set_paused(False)
    frames(0.6, 0.85)
    assert app.armed and s.world.rod.hand_angle == pytest.approx(s.rest_angle)
    frames(1.0)
    t = s.world.t
    frames(0.5)
    assert app.phone_waiting and s.world.t == t
    app.handle_event(NS(type=pg.KEYDOWN, key=pg.K_c))
    assert not app.use_phone and not app.phone_waiting
