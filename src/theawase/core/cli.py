"""ヘッドレス実行: 物理コアを一定時間まわし、ウキ・魚・イベントの時系列を CSV に書く。

    theawase-sim --seconds 30 --params params/default.yaml --out run.csv
    python -m theawase.core.cli --seconds 10 --no-fish
"""

from __future__ import annotations

import argparse
import csv
import sys
import time

from theawase.core.params import CoreParams, load_params
from theawase.core.world import World


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="TheAwase 物理コアのヘッドレス実行")
    ap.add_argument("--seconds", type=float, default=30.0)
    ap.add_argument("--params", nargs="*", default=[], help="YAML / JSON（複数指定で後のものが優先）")
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--no-fish", action="store_true")
    ap.add_argument("--start", choices=["hanging", "cast"], default="hanging")
    ap.add_argument("--out", default=None, help="CSV の出力先（省略時は標準出力に要約のみ）")
    ap.add_argument("--every", type=float, default=0.01, help="記録間隔 [s]")
    a = ap.parse_args(argv)

    params = load_params(*a.params) if a.params else CoreParams()
    if a.seed is not None:
        params = params.override({"sim": {"seed": a.seed}})
    w = World(params, start=a.start, with_fish=not a.no_fish)
    every = max(1, int(round(a.every / params.sim.dt_phys)))
    rows = []
    t0 = time.perf_counter()
    for k in range(int(round(a.seconds / params.sim.dt_phys))):
        w.step()
        if k % every == 0:
            s = w.snapshot()
            row = {
                "t": round(s.t, 4),
                "exposure_marks": round(s.float_exposure_marks, 4),
                "float_angle": round(s.float_angle, 5),
                "main_tension": round(s.main_line_tension, 5),
                "lower_tension": round(s.lower_line_tension, 5),
            }
            for b in s.baits:
                row[f"{b.name}_state"] = b.state
                row[f"{b.name}_tension"] = round(b.tension, 5)
            for f in s.fish:
                row[f"{f.name}_state"] = f.state
                row[f"{f.name}_gape_mm"] = round(f.gape * 1e3, 2)
            rows.append(row)
    wall = time.perf_counter() - t0
    if a.out:
        with open(a.out, "w", newline="", encoding="utf-8") as fp:
            wr = csv.DictWriter(fp, fieldnames=list(rows[0]))
            wr.writeheader()
            wr.writerows(rows)
    print(f"シミュレーション {a.seconds:.1f} s / 実時間 {wall:.1f} s（{a.seconds / wall:.2f} 倍速）")
    for e in w.events:
        print(f"  t={e.t:8.3f}  {e.kind}  {e.detail}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
