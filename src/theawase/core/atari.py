"""ウキの動きからアタリの型を事後にラベル付けする（文書 v0.2 §8.2 の操作的定義）。

ラベルはログ・リプレイ・検証（V5, V8〜V12）のためのもので、フッキングの判定には使わない。
入力はトップの水面上の目盛り数 h(t)（`Snapshot.float_exposure_marks`）だけ。

    ツン        window_tsun 秒以内に tsun_marks 目盛り以上沈む
    消し込み    トップの先端が水面下に入る（h ≤ 0。exposure_marks は水没で 0 に張り付く）
    食い上げ    h > h0 + kuiage_margin（h0 はエサ落ち目盛り）
    サワリ      上のどれにも当たらず、sawari_window 秒の h の振れ幅が sawari_marks 以上

しきい値はすべて仮置き（文書 §8.2）。同じ型が続くあいだは 1 回だけ数える（不応期 refractory）。
"""

from __future__ import annotations

import collections
from dataclasses import dataclass


@dataclass(frozen=True)
class AtariThresholds:
    window_tsun: float = 0.15  # [s]
    tsun_marks: float = 1.0
    kuiage_margin: float = 1.0  # [目盛り]（エサが溶け切った後の戻りの行き過ぎと区別する）
    sawari_window: float = 0.5  # [s]
    sawari_marks: float = 0.2  # 0.2 目盛り = 2 mm（目盛り 1 cm のとき）
    refractory: float = 0.4  # [s]


@dataclass
class AtariEvent:
    t: float
    label: str  # tsun / keshikomi / kuiage / sawari
    h: float  # そのときの目盛り数

    @property
    def name(self) -> str:
        return LABELS_JA[self.label]


LABELS_JA = {"tsun": "ツン", "keshikomi": "消し込み", "kuiage": "食い上げ", "sawari": "サワリ"}


class AtariLabeler:
    """h(t) を逐次与えてアタリの型を検出する。h0（エサ落ち目盛り）が None なら食い上げは判定しない。"""

    def __init__(self, h0: float | None = None, th: AtariThresholds | None = None, settle: float = 0.0):
        self.h0 = h0
        self.th = th or AtariThresholds()
        self.settle = settle  # この時刻まではラベルを出さない（なじみの途中）
        self.hist: collections.deque[tuple[float, float]] = collections.deque()
        self.events: list[AtariEvent] = []
        self._last: dict[str, float] = {}

    def _emit(self, t: float, label: str, h: float) -> AtariEvent | None:
        if t - self._last.get(label, -1e9) < self.th.refractory:
            self._last[label] = t
            return None
        self._last[label] = t
        ev = AtariEvent(t, label, h)
        self.events.append(ev)
        return ev

    def feed(self, t: float, h: float) -> AtariEvent | None:
        th = self.th
        self.hist.append((t, h))
        keep = max(th.window_tsun, th.sawari_window)
        while self.hist and self.hist[0][0] < t - keep:
            self.hist.popleft()
        if t < self.settle:
            return None
        if h <= 0.0:
            return self._emit(t, "keshikomi", h)
        recent = [hh for tt, hh in self.hist if tt >= t - th.window_tsun]
        if max(recent) - h >= th.tsun_marks:
            return self._emit(t, "tsun", h)
        if self.h0 is not None and h > self.h0 + th.kuiage_margin:
            return self._emit(t, "kuiage", h)
        hs = [hh for _, hh in self.hist]
        if max(hs) - min(hs) >= th.sawari_marks and all(
            t - self._last.get(k, -1e9) >= th.refractory for k in ("tsun", "keshikomi", "kuiage")
        ):
            return self._emit(t, "sawari", h)
        return None


def label_series(ts, hs, h0: float | None = None, th: AtariThresholds | None = None, settle: float = 0.0) -> list[AtariEvent]:
    lab = AtariLabeler(h0, th, settle)
    for t, h in zip(ts, hs):
        lab.feed(float(t), float(h))
    return lab.events
