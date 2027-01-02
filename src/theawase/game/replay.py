"""合わせた後の振り返り: 直前の数秒のウキと水中を記録し、iPhone で見返せる形にまとめる（描画非依存）。

合わせる前の水中の様子は答えそのものなので、記録は Mac の中だけに置く。encode を呼べるのは結果が決まった後だけ。

形式（リトルエンディアン。ios/TheAwaseRod/Replay.swift と同じ）:
    見出し  版, 魚の数, コマ数, 合わせの時刻 [ms]（なければ 0xFFFF）,
            ウキの足・胴の長さ・1 目盛り [0.1 mm], 胴の半径 [0.1 mm]
    コマ    時刻 [ms], ウキの上端と下端, オモリ, 目盛り × 100,
            エサ 2 つ（ハリの位置, 直径 [0.1 mm], 状態）, 魚ごとに（口, 体の中心, 口の開き [0.2 mm]）
版 2 は、見出しの直後に魚ごとの体長 [2 mm] が加わる。版 1 は、すべての魚が REFERENCE_LENGTH のとき（古い竿アプリでも読める）。
位置は (x, y)。単位は 0.2 mm、x は最初のコマのウキの上端から、y は水面から上向き。
"""

from __future__ import annotations

import collections
import struct

from theawase.game.session import GameSession, Phase

VERSION = 1
VERSION_SIZED = 2
REFERENCE_LENGTH = 0.35  # 版 1 の魚の体長 [m]
LENGTH_UNIT = 2e-3
BEFORE = 2.5  # 合わせの何秒前から見せるか [s]
RATE = 30.0  # コマの数 [1/s]
UNIT = 2e-4  # 位置の単位 [m]
NO_AWASE = 0xFFFF
BAIT_STATES = {"free": 0, "in_mouth": 1, "hooked": 2, "foul": 3, "detached": 4}

HEAD = struct.Struct("<BBHHHHHB")
FRAME = struct.Struct("<H7h")
BAIT = struct.Struct("<hhBB")
FISH = struct.Struct("<4hB")


def _q(v: float) -> int:
    return min(max(round(v / UNIT), -32767), 32767)


def hook_position(b, fish: list) -> tuple:
    """ハリを描く位置。口の中・口掛かりで、ハリの目が口の外に出ているときは口先にする。

    物理の位置（BaitSnapshot.pos）はハリスを結ぶ「目」で、ハリ先ではない。合わせで張ると、ハリ先が唇に残ったまま
    目だけが口の外へ 1 cm ほど引き出される（軸 8 mm と唇の伸び）。そのまま描くと、ハリが口から外れたように見える。
    """
    if b.state in ("in_mouth", "hooked"):
        for f in fish:
            if f.name == b.holder:
                ahead = sum((e - m) * (m - c) for e, m, c in zip(b.pos3, f.mouth3, f.pos3))
                return f.mouth3 if ahead > 0 else b.pos
    return b.pos


def _u8(v: float) -> int:
    return min(max(round(v), 0), 255)


class ReplayRecorder:
    """毎フレーム feed を呼ぶ。投が変わると捨てて録り直す。"""

    def __init__(self) -> None:
        self._round = None
        self._snaps: collections.deque = collections.deque()

    def feed(self, s: GameSession) -> None:
        if s.world is not self._round:
            self._round = s.world
            self._snaps.clear()
        snap, q = s.snapshot, self._snaps
        if q and snap.t < q[-1].t + 0.9 / RATE and s.phase is not Phase.RESULT:
            return
        if not q or snap.t > q[-1].t:
            q.append(snap)
        # 合わせた後は、合わせの BEFORE 秒前から残す
        # （合わせの時刻は、検出した時より少し前にさかのぼるので、待つ間は余分に持つ）
        t0 = snap.t - BEFORE - 0.5 if s.awase_t is None else s.awase_t - BEFORE
        while len(q) > 2 and q[1].t <= t0:
            q.popleft()

    def encode(self, s: GameSession) -> bytes | None:
        """決まった結果の振り返り。結果が出ていない・計算が失敗した投・記録がないときは None。"""
        if s.phase is not Phase.RESULT or s.result is None or s.result.kind == "sim_error" or s.world is not self._round:
            return None
        snaps = list(self._snaps)
        if len(snaps) < 2:
            return None
        t0, x0, p = snaps[0].t, snaps[0].float_top[0], s.world.params.float
        ms = lambda t: min(max(round((t - t0) * 1000), 0), NO_AWASE - 1)
        n_fish = len(snaps[0].fish)
        foot = sum(g.length for g in p.segments if g.name.startswith("foot"))
        top = sum(g.length for g in p.segments if g.name == p.top_segment)
        body = sum(g.length for g in p.segments) - foot - top
        radius = max(max(g.r_bottom, g.r_top) for g in p.segments)
        lengths = [f.params.fish.length for f in s.world.fish]
        sized = any(x != REFERENCE_LENGTH for x in lengths)
        out = [HEAD.pack(VERSION_SIZED if sized else VERSION, n_fish, len(snaps), ms(s.result.t_start) if s.result.struck else NO_AWASE,
                         round(foot * 1e4), round(body * 1e4), round(p.mark_spacing * 1e4), _u8(radius * 1e4))]
        if sized:
            out.append(bytes(_u8(x / LENGTH_UNIT) for x in lengths))
        xy = lambda q: (_q(q[0] - x0), _q(q[1]))
        for a in snaps:
            marks = min(max(round(a.float_exposure_marks * 100), -32767), 32767)
            out.append(FRAME.pack(ms(a.t), *xy(a.float_top), *xy(a.float_bottom), *xy(a.sinker), marks))
            for b in a.baits[:2]:
                out.append(BAIT.pack(*xy(hook_position(b, a.fish)), _u8(b.bait_diameter * 1e4), BAIT_STATES[b.state]))
            for f in a.fish:
                out.append(FISH.pack(*xy(f.mouth3), *xy(f.pos3), _u8(f.gape / UNIT)))
        return b"".join(out)
