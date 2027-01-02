"""Python 側の定義から、iPhone 完結アプリ（C++）が使う構造体と設定ファイルを作る。

    python tools/gen_cpp_params.py            # 書き出す
    python tools/gen_cpp_params.py --check    # 最新かどうかだけを調べる（tests/test_cpp_core.py が使う）

元は src/theawase/core/params.py・src/theawase/game/config.py・params/*.yaml だけに置き、ここで作るファイルは直接書き換えない:
    cpp/include/theawase/params_gen.hpp, game_gen.hpp    構造体・既定値・単位
    ios/TheAwase/Resources/physics.json, game.json       アプリに入れる値
"""
from __future__ import annotations

import dataclasses
import json
import sys
import tempfile
import types
import typing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from theawase.core import params as P  # noqa: E402


def cpp_type(tp):
    origin, args = typing.get_origin(tp), typing.get_args(tp)
    if origin in (typing.Union, types.UnionType):
        return "std::optional<%s>" % cpp_type([a for a in args if a is not type(None)][0])
    if origin is tuple:
        if len(args) == 2 and args[1] is Ellipsis:
            return "std::vector<%s>" % cpp_type(args[0])
        return "std::array<double, %d>" % len(args)
    return {float: "double", int: "int64_t", bool: "bool", str: "std::string"}.get(tp) or tp.__name__


def lit(v):
    if v is None:
        return "std::nullopt"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, str):
        return json.dumps(v)
    if isinstance(v, tuple):
        inner = ", ".join(lit(x) for x in v)
        return "{%s}" % inner
    if dataclasses.is_dataclass(v):
        return "%s{%s}" % (type(v).__name__, ", ".join(lit(getattr(v, f.name)) for f in dataclasses.fields(v)))
    return repr(v)


def struct(cls):
    inst, hints = cls(), typing.get_type_hints(cls)
    out = [f"struct {cls.__name__} {{"]
    for f in dataclasses.fields(cls):
        v = getattr(inst, f.name)
        brace = "{%s}" % lit(v) if isinstance(v, tuple) and not (v and dataclasses.is_dataclass(v[0])) else lit(v)
        out.append(f"    {cpp_type(hints[f.name])} {f.name} = {brace};" if not isinstance(v, tuple)
                   else f"    {cpp_type(hints[f.name])} {f.name}{brace if brace.startswith('{{') else lit(v)};")
    out.append("};")
    out.append(f"template <class F> void visit({cls.__name__}& p, F&& f) {{")
    for f in dataclasses.fields(cls):
        out.append(f'    f("{f.name}", p.{f.name}, "{f.metadata.get("unit", "-")}");')
    out.append("}")
    return "\n".join(out)


def game_header() -> str:
    """操作の設定（params/game.yaml）。物理と同じ仕組みで構造体にする。"""
    from theawase.game import config as G

    parts = ["// 自動生成（tools/gen_cpp_params.py）。直接書き換えない。元は src/theawase/game/config.py と session.py",
             "#pragma once", "#include <string>", "#include <vector>", "", "namespace theawase {", "",
             struct(G.InputConfig), struct(G.SessionConfig)]
    for name, keys in (("game_positive", G._POSITIVE), ("game_non_negative", G._NON_NEGATIVE)):
        body = ", ".join(json.dumps(s) for s in sorted(keys))
        parts.append(f"inline const std::vector<std::string>& {name}() {{\n    static const std::vector<std::string> v{{{body}}};\n    return v;\n}}")
    return "\n".join(parts + ["", "}  // namespace theawase", ""])


def header() -> str:
    groups = [(f.name, typing.get_type_hints(P.CoreParams)[f.name]) for f in dataclasses.fields(P.CoreParams)]
    parts = ["// 自動生成（tools/gen_cpp_params.py）。直接書き換えない。元は src/theawase/core/params.py",
             "#pragma once", "#include <array>", "#include <cstdint>", "#include <optional>", "#include <string>",
             "#include <vector>", "", "namespace theawase {", "", struct(P.FloatSegment)]
    parts += [struct(t) for _, t in groups]
    parts.append("struct CoreParams {")
    member = lambda n: n + "_" if n in ("float",) else n  # C++ の予約語
    parts += [f"    {t.__name__} {member(n)};" for n, t in groups]
    parts.append("};")
    parts.append("template <class F> void visit_groups(CoreParams& p, F&& f) {")
    parts += [f'    f("{n}", p.{member(n)});' for n, _ in groups]
    parts.append("}")
    names = ", ".join(json.dumps(s) for s in sorted(P._POSITIVE))
    parts.append(f"inline const std::vector<std::string>& positive_params() {{\n    static const std::vector<std::string> v{{{names}}};\n    return v;\n}}")
    parts += ["", "}  // namespace theawase", ""]
    return "\n".join(parts)


IPHONE_SESSION = {"fish_count_max": 3.0, "fish_size_varies": True}  # Mac 版（params/game.yaml）と変える値。C++ は速いので魚を増やせる


def outputs() -> dict[Path, str]:
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d) / "physics.json"
        P.save_params(P.load_params(ROOT / "params/default.yaml"), tmp)
        physics = tmp.read_text(encoding="utf-8")
    from theawase.game.config import load_game_config

    inp, session = load_game_config(ROOT / "params/game.yaml")
    game = json.dumps({"input": dataclasses.asdict(inp), "session": dataclasses.asdict(session) | IPHONE_SESSION}, ensure_ascii=False, indent=2) + "\n"
    include, res = ROOT / "cpp/include/theawase", ROOT / "ios/TheAwase/Resources"
    return {include / "params_gen.hpp": header(), include / "game_gen.hpp": game_header(),
            res / "physics.json": physics, res / "game.json": game}


def main() -> int:
    stale = [p for p, text in outputs().items() if not p.exists() or p.read_text(encoding="utf-8") != text]
    if "--check" in sys.argv[1:]:
        for p in stale:
            print(f"古くなっています: {p.relative_to(ROOT)}")
        return 1 if stale else 0
    for p, text in outputs().items():
        p.write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
