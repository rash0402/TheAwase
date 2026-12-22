"""ゲーム操作の設定ファイル（物理ではなく操作感の値）: params/game.yaml。"""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass
from pathlib import Path

from theawase.game.session import SessionConfig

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


def load_game_config(path: str | Path | None = None) -> tuple[InputConfig, SessionConfig]:
    """YAML（input: / session:）を読む。ファイルがなければ既定値。書いていない項目も既定値。"""
    p = Path(path) if path else DEFAULT_PATH
    data = {}
    if p.exists():
        import yaml

        data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    elif path:
        raise FileNotFoundError(p)

    def build(cls, section):
        raw = data.get(section) or {}
        names = {f.name for f in dataclasses.fields(cls)}
        unknown = set(raw) - names
        if unknown:
            raise ValueError(f"{p}: {section} に未知の項目 {sorted(unknown)}")
        types = {f.name: f.type for f in dataclasses.fields(cls)}
        return cls(**{k: (bool(v) if types[k] in (bool, "bool") else float(v)) for k, v in raw.items()})

    return build(InputConfig, "input"), build(SessionConfig, "session")
