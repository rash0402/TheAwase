"""専用の iPhone アプリ（ios/TheAwaseRod）と Bluetooth LE でつなぐ。

iPhone が姿勢を通知し、Mac は画面に出す状態と振動の合図を書き込む。ペアリングも Wi-Fi も要らない。
振動の合図は、本人の動作（構え・合わせ）と、合わせた後の結果だけ。アタリは正解の合図になるので送らない。

Bluetooth を使う部分は別のプロセス（python -m theawase.game.phone_ble）で動かす。macOS は、起動元のアプリ
（ターミナルなど）が Bluetooth の利用目的を宣言していないと、使おうとしたプロセスを強制終了する。
同じプロセスだとゲームごと落ち、理由も画面に出せない。

親子の間は 1 行 1 件の JSON:
    子 → 親   {"g": 段階, "e": 詳細} / {"t": 受信時刻 [s], "p": 通知の 16 進} / {"r": 往復 [s]}
              {"m": 送った振り返りの大きさ, "s": かかった時間 [s]}
    親 → 子   {"v": 画面の状態（段階, 結果, 釣果, 合わせの回数, 文）} / {"h": 振動の番号} / {"m": 振り返りの 16 進}
時刻は time.perf_counter（macOS・Linux ではプロセスをまたいで共通の時計）。
"""

from __future__ import annotations

import asyncio
import json
import logging
import struct
import subprocess
import sys
import threading
import time

from theawase.game.phone import PhoneStream, PhoneView

log = logging.getLogger(__name__)

# ios/TheAwaseRod/Wire.swift と同じ値にする（tests/test_phone_ble.py が一致を検査する）
SERVICE_UUID = "7A5E0001-3C1B-4E5D-9B7F-6D1C0A52E9F4"
MOTION_UUID = "7A5E0002-3C1B-4E5D-9B7F-6D1C0A52E9F4"  # 通知: iPhone → Mac
CONTROL_UUID = "7A5E0003-3C1B-4E5D-9B7F-6D1C0A52E9F4"  # 書き込み: Mac → iPhone
REPLAY_UUID = "7A5E0004-3C1B-4E5D-9B7F-6D1C0A52E9F4"  # 書き込み（応答つき）: 結果が出た後の振り返り
VERSION = 2
COMMANDS = {1: "recast", 2: "rearm"}
MSG_STATE, MSG_HAPTIC, MSG_PING = 1, 2, 3
HAPTICS = {"strike": 1, "catch": 2, "slip": 3, "snap": 4, "heavy": 5, "armed": 6}
PHASES = {"none": 0, "arming": 1, "fishing": 2, "awase": 3, "result": 4, "paused": 5, "mouse": 6}
KEEP_REPLAY = (PHASES["awase"], PHASES["result"], PHASES["paused"])  # 振り返りを送り続けてよい段階
OUTCOMES = {"": 0, "hooked": 1, "foul": 2, "tippet_break": 3, "line_break": 4, "shallow": 5, "slipped": 6, "miss": 7,
            "self_hooked": 8, "sim_error": 9}

_HEAD = struct.Struct("<BBHHBB")  # 版, ping の返し, 接続の番号, 操作の番号, 操作, 標本の数
_STATE = struct.Struct("<BBBHH")  # 種類, 段階, 結果, 釣果, 合わせの回数。続けて文（UTF-8）
_SAMPLE = struct.Struct("<Ihhh")  # 端末の時刻 [0.1 ms], 端末の長辺の単位ベクトル × 32767（z が鉛直上向き）

SCAN_TIMEOUT = 5.0
CONNECT_TIMEOUT = 10.0
RESEND = 0.5  # 画面の状態と ping を送り直す間隔 [s]（応答なしの書き込みは落ちうるため）
# 段階: starting → scan（探している）→ link（つないでいる）→ ready（姿勢が届いた）。以下は止まった理由
FATAL = ("off", "denied", "missing", "crash")
# old はアプリの版が合わない（つながったまま、入れ直しを待つ）


class VersionMismatch(ValueError):
    """iPhone のアプリとゲームの版が合わない。"""


def parse_packet(raw: bytes) -> dict:
    """通知 1 件を読む。おかしければ ValueError。"""
    if len(raw) < _HEAD.size:
        raise ValueError("短すぎます")
    ver, echo, sid, cmd_id, cmd, n = _HEAD.unpack_from(raw)
    if ver != VERSION:
        raise VersionMismatch(f"アプリ {ver}, ゲーム {VERSION}")
    if len(raw) != _HEAD.size + n * _SAMPLE.size:
        raise ValueError("長さが合いません")
    samples = []
    for t, *d in _SAMPLE.iter_unpack(raw[_HEAD.size:]):
        norm = sum(c * c for c in d) ** 0.5
        if not 0.9 < norm / 32767 < 1.1:
            raise ValueError("向きが単位ベクトルではありません")
        samples.append((t * 1e-4, tuple(c / norm for c in d)))
    cmds = [(cmd_id, COMMANDS[cmd])] if cmd_id and cmd in COMMANDS else []
    return {"echo": echo, "sid": str(sid), "samples": samples, "cmds": cmds}


def state_message(view: list, limit: int) -> bytes:
    """画面の状態の書き込み。limit バイトに収まるよう、文は文字の途中で切らずに詰める。"""
    phase, outcome, hits, strikes, text = view
    head = _STATE.pack(MSG_STATE, phase, outcome, min(hits, 0xFFFF), min(strikes, 0xFFFF))
    return head + text.encode()[:max(limit - len(head), 0)].decode(errors="ignore").encode()


def replay_chunks(data: bytes, number: int, limit: int) -> list[bytes]:
    """振り返りを、番号・何番目か・全部でいくつか、の 3 バイトを付けて分ける。255 個に収まらなければ空（送らない）。"""
    size = limit - 3
    parts = [data[i:i + size] for i in range(0, len(data), size)] if size > 0 else []
    return [bytes([number, i, len(parts)]) + d for i, d in enumerate(parts)] if len(parts) <= 255 else []


class BleLink:
    """ゲーム側の窓口。子プロセスを動かし、届いた姿勢を stream に入れる。PhoneServer と同じ形で使う。"""

    kind = "app"

    def __init__(self, stream: PhoneStream, command: list[str] | None = None):
        self.stream = stream
        self.stage = "starting"
        self.detail = ""
        self._view: PhoneView | None = None
        self._closed = False
        self._seq = 0
        self._proc = subprocess.Popen(command or [sys.executable, "-m", "theawase.game.phone_ble"],
                                      stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8", bufsize=1)
        self._reader = threading.Thread(target=self._read, name="phone-ble", daemon=True)
        self._reader.start()

    @property
    def dead(self) -> bool:
        return self.stage in FATAL

    @property
    def status(self) -> str:
        return self._view.text if self._view else ""

    def show(self, view: PhoneView) -> None:
        """端末の画面を変える。毎フレーム呼んでよい（変わったときだけ送る）。"""
        if view != self._view:
            self._view = view
            self._send({"v": [PHASES[view.phase], OUTCOMES[view.outcome], view.hits, view.strikes, view.text]})

    def haptic(self, name: str) -> None:
        self._send({"h": HAPTICS[name]})

    def replay(self, data: bytes) -> None:
        """結果が出た後の振り返りを送る。次の投に移ると、残りは送らずに捨てる。"""
        self._send({"m": data.hex()})

    def _send(self, m: dict) -> None:
        try:
            self._proc.stdin.write(json.dumps(m) + "\n")
        except (OSError, ValueError):
            pass  # 子が終わっている。段階は読み取り側が決める

    def _read(self) -> None:
        for line in self._proc.stdout:
            try:
                self._handle(json.loads(line))
            except VersionMismatch as exc:
                self.stage, self.detail = "old", str(exc)
            except (ValueError, KeyError, TypeError) as exc:
                self.detail = str(exc)
                log.warning("iPhone アプリからの標本を読めません: %s", exc)
        if not self._closed and not self.dead:
            self.stage = "crash"

    def _handle(self, m: dict) -> None:
        if "g" in m:
            self.stage, self.detail = m["g"], m.get("e", "")
        elif "r" in m:
            self.stream.set_rtt(m["r"])
        elif "m" in m:
            log.info("振り返り %d バイトを %.2f 秒で送りました", m["m"], m["s"])
        else:
            p = parse_packet(bytes.fromhex(m["p"]))
            samples = [(self._seq + i, t, d) for i, (t, d) in enumerate(p["samples"])]
            self._seq += len(samples)
            self.stream.push_directions(m["t"], p["sid"], samples, p["cmds"])
            self.stage, self.detail = "ready", ""

    def close(self) -> None:
        """子に終わりを伝えて接続を切らせる。応じなければ止める。"""
        self._closed = True
        try:
            self._proc.stdin.close()
        except OSError:
            pass
        try:
            self._proc.wait(2.0)
        except subprocess.TimeoutExpired:
            self._proc.kill()
            self._proc.wait()
        self._reader.join(1.0)
        self._proc.stdout.close()


# ---------------------------------------------------------------- 子プロセス
class _Worker:
    def __init__(self, emit):
        self.emit = emit
        self.view = [0, 0, 0, 0, ""]
        self.stop = asyncio.Event()
        self.client = None
        self.control = None
        self.replay_char = None
        self.replay_task: asyncio.Task | None = None
        self.replay_no = 0
        self.ping = 0
        self.ping_t: float | None = None

    async def command(self, m: dict) -> None:
        if "v" in m:
            self.view = m["v"]
            if self.view[0] not in KEEP_REPLAY:
                self.cancel_replay()
            await self.write_state()
        elif "h" in m:
            await self.write(bytes([MSG_HAPTIC, m["h"]]))
        elif "m" in m:
            self.cancel_replay()
            # 応答を待つ書き込みなので、振動や画面の書き込みを止めないよう別に走らせる
            self.replay_task = asyncio.ensure_future(self.write_replay(bytes.fromhex(m["m"])))

    def cancel_replay(self) -> None:
        if self.replay_task is not None:
            self.replay_task.cancel()
            self.replay_task = None

    async def write_replay(self, data: bytes) -> None:
        client, char = self.client, self.replay_char
        if client is None or char is None:
            return
        self.replay_no = self.replay_no % 255 + 1
        t0 = time.perf_counter()
        try:
            for part in replay_chunks(data, self.replay_no, self.control.max_write_without_response_size):
                await client.write_gatt_char(char, part, response=True)
        except Exception as exc:  # 切れた。振り返りだけをあきらめる
            return log.debug("振り返りを送れません: %s", exc)
        self.emit({"m": len(data), "s": round(time.perf_counter() - t0, 3)})

    async def write(self, data: bytes) -> None:
        if self.client is None or self.control is None:
            return
        try:
            await self.client.write_gatt_char(self.control, data, response=False)
        except Exception as exc:  # 切れた直後の書き込みなど。切断は別に検出する
            log.debug("書き込めません: %s", exc)

    async def write_state(self) -> None:
        if self.control is not None:
            await self.write(state_message(self.view, self.control.max_write_without_response_size))

    def on_motion(self, _char, data: bytearray) -> None:
        now = time.perf_counter()
        self.emit({"t": now, "p": bytes(data).hex()})
        if self.ping_t is not None and len(data) > 1 and data[1] == self.ping:
            self.emit({"r": now - self.ping_t})
            self.ping_t = None

    async def session(self, device) -> None:
        from bleak import BleakClient

        lost = asyncio.Event()
        self.emit({"g": "link"})
        async with BleakClient(device, disconnected_callback=lambda _: lost.set(), timeout=CONNECT_TIMEOUT) as client:
            self.control = client.services.get_characteristic(CONTROL_UUID)
            self.replay_char = client.services.get_characteristic(REPLAY_UUID)
            self.client = client
            try:
                await client.start_notify(MOTION_UUID, self.on_motion)
                while not (lost.is_set() or self.stop.is_set()):
                    await self.write_state()
                    self.ping, self.ping_t = self.ping % 255 + 1, time.perf_counter()
                    await self.write(bytes([MSG_PING, self.ping]))
                    await _wait_any(RESEND, lost, self.stop)
            finally:
                self.cancel_replay()
                self.client = self.control = self.replay_char = None

    async def run(self) -> None:
        try:
            from bleak import BleakScanner
            from bleak.exc import BleakBluetoothNotAvailableError
        except ImportError as exc:
            return self.emit({"g": "missing", "e": str(exc)})
        want = SERVICE_UUID.lower()
        while not self.stop.is_set():
            self.emit({"g": "scan"})
            try:
                device = await BleakScanner.find_device_by_filter(
                    lambda _d, adv: want in (u.lower() for u in adv.service_uuids),
                    timeout=SCAN_TIMEOUT, service_uuids=[SERVICE_UUID])
                if device is not None and not self.stop.is_set():
                    await self.session(device)
            except BleakBluetoothNotAvailableError as exc:
                name = exc.reason.name
                return self.emit({"g": "denied" if name.startswith("DENIED") else "off", "e": str(exc.args[0])})
            except Exception as exc:  # 途中で切れた・つなぎ損ねた。探し直す
                log.debug("iPhone との接続で例外", exc_info=True)
                self.emit({"g": "scan", "e": f"{type(exc).__name__}: {exc}"})
                await _wait_any(1.0, self.stop)


async def _wait_any(timeout: float, *events: asyncio.Event) -> None:
    tasks = [asyncio.ensure_future(e.wait()) for e in events]
    await asyncio.wait(tasks, timeout=timeout, return_when=asyncio.FIRST_COMPLETED)
    for t in tasks:
        t.cancel()


async def _child() -> None:
    def emit(m: dict) -> None:
        print(json.dumps(m), flush=True)

    worker, loop = _Worker(emit), asyncio.get_running_loop()
    inbox: asyncio.Queue = asyncio.Queue()

    def read_stdin() -> None:
        for line in sys.stdin:
            loop.call_soon_threadsafe(inbox.put_nowait, json.loads(line))
        loop.call_soon_threadsafe(worker.stop.set)  # 親が終わった

    async def commands() -> None:
        while True:
            await worker.command(await inbox.get())

    threading.Thread(target=read_stdin, daemon=True).start()
    task = asyncio.ensure_future(commands())
    try:
        await worker.run()
    finally:
        task.cancel()


if __name__ == "__main__":
    try:
        asyncio.run(_child())
    except (KeyboardInterrupt, BrokenPipeError):
        pass
