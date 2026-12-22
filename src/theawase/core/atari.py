"""ウキの動きからアタリの型を事後にラベル付けする（文書 v0.2 §8.2 の操作的定義）。

ラベルはログ・リプレイ・検証（V5, V8〜V12）のためのもので、フッキングの判定には使わない。
入力はトップの水面上の目盛り数 h(t)（`Snapshot.float_exposure_marks`）だけ。

    ツン        window_tsun 秒以内に tsun_marks 目盛り以上沈む
    消し込み    トップの先端が水面下に入る（h ≤ 0。exposure_marks は水没で 0 に張り付く）
    食い上げ    なじみ切った後に h > h0 + kuiage_margin（h0 はエサ落ち目盛り）
    ムズッ      muzu_window 秒以内に muzu_marks 目盛り以上沈み、どの window_tsun 秒でも muzu_sharp 目盛り未満（押さえるような沈み）。
                沈み始めの直前 muzu_pre_window 秒にウキがほぼ止まっていたこと（muzu_pre_marks 未満）。沈み続けの惰性は除く
    刻み        kizami_step 目盛り以上の小さな段（kizami_step_time 秒以内の沈みのあと、kizami_gap 秒の沈みが
                kizami_pause 未満になって止まる）が kizami_window 秒に kizami_count 回以上。滑らかな沈み続けは1段
    サワリ      上のどれにも当たらず、sawari_window 秒の h の振れ幅が sawari_marks 以上。その後 sawari_wait 秒以内に
                上のどれかに育てば取り消す。ツン・消し込みの後 after_tsun 秒も出さない

ムズッは、直前 after_tsun 秒にツン・消し込みがあれば出さない（ツンの後の沈み続けと区別する）。
刻みは、ツン・消し込みの沈みが止まった後の段から数える（ツンで始まる刻みも刻みとして出す）。

しきい値はすべて仮置き（文書 §8.2）。同じ型が続くあいだは 1 回だけ数える（不応期 refractory）。

局面と直前の停止（調査レポート「ヘラブナのアタリとウキ挙動」§3・表 4、2026-12-21）:
釣り人は振幅より「どの局面で出たか」と「直前にウキが止まっていたか」で読む［経験則］。各ラベルに
    phase      落下（fall_until より前）／なじみ途中／なじみ切り後（h が settled_window 秒 settled_marks 未満の幅に
               収まった後）／戻し中（なじみ切り後に、rise_window 秒で rise_marks 以上戻っている）
    pre_still  沈み・浮き始めの直前 pre_still_window 秒の h の幅が pre_still_marks 未満
を付け、strike_advice(label, phase) で表 4 の「合わせる／見送る」を返す（ログ・検証用。判定には使わない）。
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
    sawari_wait: float = 0.4  # [s] サワリの候補がツン・ムズッに育たないか待つ長さ
    refractory: float = 0.4  # [s]
    muzu_window: float = 0.4  # [s]
    muzu_marks: float = 0.5
    muzu_pre_window: float = 0.2  # [s] 沈み始めの直前にウキが止まっていたかを見る長さ
    muzu_pre_marks: float = 0.15  # この間の沈みがこれ以上なら、既に沈んでいる動きの続きとみなす
    muzu_sharp: float = 0.8  # window_tsun 秒での沈みがこれ以上なら、ムズッではなく小さなツン（チク）とみなす
    kizami_step: float = 0.15  # [目盛り]
    kizami_step_time: float = 0.1  # [s]
    kizami_gap: float = 0.15  # [s] この間の沈みが kizami_pause 未満なら段が止まったとみなす
    kizami_pause: float = 0.1  # [目盛り]（沈む速さが約 0.7 目盛り/s を下回れば段の終わり）
    kizami_window: float = 1.5  # [s]
    kizami_count: int = 3
    after_tsun: float = 1.0  # [s]
    settled_window: float = 1.0  # [s] なじみ切りの判定に見る長さ
    settled_marks: float = 0.15  # この幅に収まったらなじみ切り
    rise_window: float = 2.0  # [s]
    rise_marks: float = 0.15  # rise_window 秒でこれ以上戻っていれば戻し中
    pre_still_window: float = 0.3  # [s]
    pre_still_marks: float = 0.15


@dataclass
class AtariEvent:
    t: float
    label: str  # tsun / keshikomi / kuiage / muzu / kizami / sawari
    h: float  # そのときの目盛り数
    onset: float | None = None  # 沈み始めの時刻（ムズッ: ゆっくり沈むので、検出 t より 0.2〜0.4 s 早い）
    phase: str | None = None  # 落下 / なじみ途中 / なじみ切り後 / 戻し中
    pre_still: bool | None = None  # 動き始めの直前にウキがほぼ止まっていた

    @property
    def name(self) -> str:
        return LABELS_JA[self.label]

    @property
    def advice(self) -> str:
        return strike_advice(self.label, self.phase)


def strike_advice(label: str, phase: str | None) -> str:
    """表 4 の経験則による「合わせる／見送る」（ログ・検証用）。

    なじみ切るまでの動きは見送る（マルキユー begin/09）。なじみ切り後・戻し中の鋭い縦の沈み（ツン・ムズッ）は合わせる。
    エサ落ちを越える食い上げは合わせる。落下中の消し込みは即アワセ。刻みは記載なし。
    """
    if label == "sawari":
        return "見送り"
    if label == "keshikomi":
        return "即アワセ" if phase == "落下" else "合わせ"
    if label == "kuiage":
        return "合わせ"
    if label == "kizami":
        return "記載なし"
    if label in ("tsun", "muzu"):
        return "見送り" if phase in ("落下", "なじみ途中") else "合わせ"
    return "記載なし"


LABELS_JA = {"tsun": "ツン", "keshikomi": "消し込み", "kuiage": "食い上げ", "muzu": "ムズッ", "kizami": "刻み", "sawari": "サワリ"}


class AtariLabeler:
    """h(t) を逐次与えてアタリの型を検出する。h0（エサ落ち目盛り）が None なら食い上げは判定しない。"""

    def __init__(self, h0: float | None = None, th: AtariThresholds | None = None, settle: float = 0.0,
                 fall_until: float | None = None):
        self.h0 = h0
        self.th = th or AtariThresholds()
        self.settle = settle  # この時刻まではラベルを出さない（なじみの途中）
        self.fall_until = fall_until  # この時刻まではウキが立つ前（落下）
        self.long: collections.deque[tuple[float, float]] = collections.deque()  # 局面・直前の停止を見る長めの履歴
        self.settled_at: float | None = None
        self.hist: collections.deque[tuple[float, float]] = collections.deque()
        self.events: list[AtariEvent] = []
        self._last: dict[str, float] = {}
        self._steps: collections.deque[float] = collections.deque()  # 刻みの段の時刻
        self._in_step = False  # 段の沈みの途中
        self._sawari_pending: tuple[float, float] | None = None  # 大きなアタリに育たないか待っている候補 (t, h)
        self._muzu_pending: tuple[float, float, float] | None = None  # ツンにならないか window_tsun 秒待つ (t, h, 沈み始め)

    def _emit(self, t: float, label: str, h: float, onset: float | None = None) -> AtariEvent | None:
        if t - self._last.get(label, -1e9) < self.th.refractory:
            self._last[label] = t
            return None
        self._last[label] = t
        t_on = self._onset(t, label, onset)
        ev = AtariEvent(t, label, h, onset, self.phase(t_on), self._pre_still(t_on))
        self.events.append(ev)
        return ev

    def phase(self, t: float) -> str:
        if self.fall_until is not None and t < self.fall_until:
            return "落下"
        if self.settled_at is None:
            return "なじみ途中"
        th = self.th
        old = [hh for tt, hh in self.long if tt <= t - th.rise_window + 1e-9]
        now = [hh for tt, hh in self.long if tt <= t + 1e-9]
        if old and now and now[-1] - old[-1] >= th.rise_marks and t - self.settled_at >= th.rise_window:
            return "戻し中"
        return "なじみ切り後"

    def _onset(self, t: float, label: str, onset: float | None) -> float:
        """動き始めの時刻。ツン・消し込みは直近 window_tsun 秒で最も高かった時刻、ほかは検出の window_tsun 秒前。"""
        if onset is not None:
            return onset
        th = self.th
        recent = [(tt, hh) for tt, hh in self.long if tt >= t - th.window_tsun]
        if label in ("tsun", "keshikomi") and recent:
            return max(reversed(recent), key=lambda x: x[1])[0]
        return t - th.window_tsun

    def _pre_still(self, onset: float) -> bool | None:
        th = self.th
        pre = [hh for tt, hh in self.long if onset - th.pre_still_window <= tt <= onset]
        if len(pre) < 2 or self.long[0][0] > onset - th.pre_still_window + 1e-6:
            return None
        return max(pre) - min(pre) < th.pre_still_marks

    def feed(self, t: float, h: float) -> AtariEvent | None:
        th = self.th
        self.hist.append((t, h))
        keep = max(th.window_tsun, th.sawari_window, th.muzu_window + max(th.window_tsun, th.muzu_pre_window), th.kizami_step_time, th.kizami_gap)
        while self.hist and self.hist[0][0] < t - keep:
            self.hist.popleft()
        self.long.append((t, h))
        keep_long = max(th.rise_window, th.settled_window) + th.muzu_window + th.pre_still_window + 0.1
        while self.long and self.long[0][0] < t - keep_long:
            self.long.popleft()
        if self.settled_at is None and t >= self.settle and (self.fall_until is None or t >= self.fall_until):
            win = [hh for tt, hh in self.long if tt >= t - th.settled_window]
            if self.long[0][0] <= t - th.settled_window and max(win) - min(win) < th.settled_marks:
                self.settled_at = t
        if t < self.settle:
            return None
        if h <= 0.0:
            self._muzu_pending = None
            self._steps.clear()
            self._in_step = True  # 消し込みの沈みは刻みの段に数えない（止まってから数え直す）
            return self._emit(t, "keshikomi", h)
        recent = [hh for tt, hh in self.hist if tt >= t - th.window_tsun]
        if max(recent) - h >= th.tsun_marks:
            self._muzu_pending = None  # 沈み始めはツンの途中だった
            self._steps.clear()
            self._in_step = True  # ツンの沈み（惰性の沈み続けを含む）は 1 つのひとまとまり。止まってからの段を数える
            return self._emit(t, "tsun", h)
        if self._muzu_pending is not None and t - self._muzu_pending[0] >= th.window_tsun:
            tm, hm, t_on = self._muzu_pending
            self._muzu_pending = None
            # 沈みの途中に鋭い区間があれば、押さえるような沈みではない（小さなツン）
            pts = [(tt, hh) for tt, hh in self.hist if tt >= t - th.muzu_window]
            sharp = max((max(h2 for t2, h2 in pts if t1 - th.window_tsun <= t2 <= t1) - h1 for t1, h1 in pts), default=0.0)
            if sharp < th.muzu_sharp:
                return self._emit(tm, "muzu", hm, onset=t_on)
        # 食い上げは一度なじみ切ってから（打ち込み直後はトップが全部出ていてエサ落ちより高い）
        if self.h0 is not None and self.settled_at is not None and h > self.h0 + th.kuiage_margin:
            return self._emit(t, "kuiage", h)
        quiet = all(t - self._last.get(k, -1e9) >= th.after_tsun for k in ("tsun", "keshikomi"))
        # 刻みの段: kizami_step_time 秒以内に kizami_step 目盛り以上沈んだ時刻を数える
        # 1つの段は「沈み → 止まる（または戻る）」のひとまとまり。止まらずに続く滑らかな沈みは何回分にも数えない。
        step_win = [hh for tt, hh in self.hist if tt >= t - th.kizami_step_time]
        gap_win = [hh for tt, hh in self.hist if tt >= t - th.kizami_gap]
        new_step = False
        if self._in_step and max(gap_win) - h < th.kizami_pause:
            self._in_step = False  # 沈みが止まった
        if not self._in_step and max(step_win) - h >= th.kizami_step:
            self._steps.append(t)
            self._in_step = True
            new_step = True
        while self._steps and self._steps[0] < t - th.kizami_window:
            self._steps.popleft()
        # 段が出たその時にだけ判定する（不応期明けに古い段で遅れて出さない）
        if new_step and len(self._steps) >= th.kizami_count:
            self._steps.clear()
            if t - self._last.get("kizami", -1e9) >= th.kizami_window:
                return self._emit(t, "kizami", h)
        muzu_win = [(tt, hh) for tt, hh in self.hist if tt >= t - th.muzu_window]
        t_top, h_top = max(reversed(muzu_win), key=lambda x: x[1])  # 同じ高さなら最後に高かった時刻（沈み始め）
        if (quiet and self._muzu_pending is None and h_top - h >= th.muzu_marks
                and t - self._last.get("kizami", -1e9) >= th.refractory and t - self._last.get("muzu", -1e9) >= th.refractory):
            # 沈み始める前にウキが止まっていたこと（新しい沈みの始まり）。すでに沈み続けている惰性の続き
            # （保持中に引かれて動いていたウキが、吐き出しの後も沈み続ける等）はムズッにしない
            pre = [hh for tt, hh in self.hist if t_top - th.muzu_pre_window <= tt <= t_top]
            if max(pre) - h_top < th.muzu_pre_marks:
                self._muzu_pending = (t, h, t_top)
            return None
        hs = [hh for _, hh in self.hist]
        if max(hs) - min(hs) >= th.sawari_marks and all(
            t - self._last.get(k, -1e9) >= th.refractory for k in ("tsun", "keshikomi", "kuiage", "muzu", "kizami")
        ):
            # ツン・ムズッの出だしや尾を拾わないよう、sawari_wait 秒のあいだ大きなアタリに育たないか待ってから確定する
            # 振れ幅を見る窓ごとツンの後 after_tsun 秒より後にあること（ツンからの戻りを数えない）
            after = all(t - self._last.get(k, -1e9) >= th.after_tsun + th.sawari_window for k in ("tsun", "keshikomi"))
            if after and self._sawari_pending is None:
                self._sawari_pending = (t, h)
        if self._sawari_pending is not None:
            ts, hs_ = self._sawari_pending
            if any(self._last.get(k, -1e9) >= ts for k in ("tsun", "keshikomi", "kuiage", "muzu", "kizami")) or self._muzu_pending:
                self._sawari_pending = None
            elif t - ts >= th.sawari_wait:
                self._sawari_pending = None
                return self._emit(ts, "sawari", hs_)
        return None


def label_series(ts, hs, h0: float | None = None, th: AtariThresholds | None = None, settle: float = 0.0,
                 fall_until: float | None = None) -> list[AtariEvent]:
    lab = AtariLabeler(h0, th, settle, fall_until)
    for t, h in zip(ts, hs):
        lab.feed(float(t), float(h))
    return lab.events
