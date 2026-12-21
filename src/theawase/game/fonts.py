"""日本語を表示できるフォントを探す（macOS を優先、Linux/Windows にも対応）。"""

from __future__ import annotations

import os

import pygame

_CANDIDATE_FILES = [
    # macOS
    "/System/Library/Fonts/ヒラギノ角ゴシック W4.ttc",
    "/System/Library/Fonts/ヒラギノ角ゴシック W3.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/System/Library/Fonts/ヒラギノ丸ゴ ProN W4.ttc",
    "/Library/Fonts/Arial Unicode.ttf",
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    # Linux
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/opentype/ipafont-gothic/ipag.ttf",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    # Windows
    "C:/Windows/Fonts/meiryo.ttc",
    "C:/Windows/Fonts/YuGothM.ttc",
    "C:/Windows/Fonts/msgothic.ttc",
]
_SYSFONT_NAMES = "hiraginosans,hiraginokakugothicpro,hiraginosansgb,applesdgothicneo,notosanscjkjp,ipagothic,meiryo,yugothic"

_cache: dict[int, pygame.font.Font] = {}
_path: str | None | bool = False


def _find_path() -> str | None:
    env = os.environ.get("THEAWASE_FONT")
    if env and os.path.exists(env):
        return env
    for p in _CANDIDATE_FILES:
        if os.path.exists(p):
            return p
    return None


def get(size: int) -> pygame.font.Font:
    global _path
    if size in _cache:
        return _cache[size]
    if _path is False:
        _path = _find_path()
    if _path:
        f = pygame.font.Font(_path, size)
    else:
        f = pygame.font.SysFont(_SYSFONT_NAMES, size)
    _cache[size] = f
    return f
