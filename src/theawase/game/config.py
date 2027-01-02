"""ゲーム操作の設定ファイル（物理ではなく操作感の値）: params/game.yaml。"""

from __future__ import annotations

import dataclasses
import logging
import math
from dataclasses import dataclass
from pathlib import Path

from theawase.game.session import SessionConfig

log = logging.getLogger(__name__)
DEFAULT_PATH = Path(__file__).resolve().parents[3] / "params" / "game.yaml"


@dataclass
class InputConfig:
    sensitivity: float = 350.0  # マウス感度: 竿 1 rad あたりのマウス移動量 [px]（小さいほど少ない動きで竿が立つ）
    rest_band: float = 14.0  # 竿掛けの遊び: 構えた高さから上下この px までは竿が動かない
    # 左右の振り: マウスの左右で竿を左右に振る。竿 1 rad あたりのマウス移動量 [px]（右が釣り人から見て右）。0 で無効
    yaw_sensitivity: float = 350.0
    yaw_band: float = 14.0  # 構えた位置から左右この px までは竿が振れない
    # 画面: 全体図（釣り人の目線の透視図）を出すか。出さないときはウキの画面を縦いっぱいに使う。ゲーム中は O キーで切り替え
    show_overview: bool = False
    # バラケの粒子を描くか。描かなくても粒子の計算（沈降・匂い・サワリ）は続く
    show_particles: bool = False
    # iPhone を竿に見立てる操作（C キー、または theawase --phone）
    phone_gain: float = 0.7  # iPhone を 1 rad 傾けたときに竿が立つ角度 [rad]
    phone_band: float = 0.04  # 竿掛けの遊び [rad]: 構えから上下左右この範囲の手の揺れでは竿が動かない
    phone_delay: float = 0.03  # 通信の揺らぎをならすために読み出しを遅らせる時間 [s]
    phone_port: float = 8443  # 待ち受けるポート（ふさがっていれば順に次を使う）


# 正でなければならない項目と、0 を許す項目
_POSITIVE = {"sensitivity", "phone_gain", "phone_port", "trigger_rise", "trigger_window", "eval_time", "angle_max_offset", "activity_step",
             "intake_time_min", "intake_time_max", "intake_time_step",
             "hold_time_min", "hold_time_max", "hold_time_step", "fish_count_max"}
_NON_NEGATIVE = {"rest_band", "phone_band", "phone_delay", "yaw_sensitivity", "yaw_band", "trigger_rate", "yaw_limit", "activity",
                 "sweep_rest_tolerance", "sweep_drop_tolerance"}


def _value(path: Path, section: str, name: str, is_bool: bool, v):
    where = f"{path}: {section}.{name}"
    if is_bool:
        if not isinstance(v, bool):
            raise ValueError(f"{where} は true か false で書いてください（{v!r}）")
        return v
    try:
        if isinstance(v, bool):
            raise TypeError
        x = float(v)
    except (TypeError, ValueError):
        raise ValueError(f"{where} は数値で書いてください（{v!r}）") from None
    if not math.isfinite(x):
        raise ValueError(f"{where} は有限の数値で書いてください（{v!r}）")
    if name in _POSITIVE and x <= 0.0:
        raise ValueError(f"{where} は 0 より大きい値で書いてください（{v!r}）")
    if name in _NON_NEGATIVE and x < 0.0:
        raise ValueError(f"{where} は 0 以上の値で書いてください（{v!r}）")
    return x


def load_game_config(path: str | Path | None = None) -> tuple[InputConfig, SessionConfig]:
    """YAML（input: / session:）を読む。書いていない項目は既定値。間違った節・項目・値は項目名つきのエラーにする。"""
    p = Path(path) if path else DEFAULT_PATH
    data = {}
    if p.exists():
        import yaml

        data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    elif path:
        raise FileNotFoundError(p)
    else:
        log.warning("%s がないので操作の設定は既定値で動きます（pip install -e . で入れると設定ファイルを編集できます）", p)
    if not isinstance(data, dict):
        raise ValueError(f"{p}: 最上位は input: と session: の節で書いてください")
    extra = set(data) - {"input", "session"}
    if extra:
        raise ValueError(f"{p}: 未知の節 {sorted(map(str, extra))}（input と session だけ使えます）")

    def build(cls, section):
        raw = data.get(section) or {}
        types = {f.name: f.type for f in dataclasses.fields(cls)}
        unknown = set(raw) - set(types)
        if unknown:
            raise ValueError(f"{p}: {section} に未知の項目 {sorted(unknown)}")
        return cls(**{k: _value(p, section, k, types[k] in (bool, "bool"), v) for k, v in raw.items()})

    inp, scfg = build(InputConfig, "input"), build(SessionConfig, "session")
    for name in ("intake_time", "hold_time"):
        lo, hi = getattr(scfg, f"{name}_min"), getattr(scfg, f"{name}_max")
        if lo >= hi:
            raise ValueError(f"{p}: session.{name}_min は {name}_max より小さい値で書いてください（{lo!r}, {hi!r}）")
    return inp, scfg
