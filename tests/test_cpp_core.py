"""iPhone 完結アプリの計算部分（cpp/）が、Python 版と同じ物理・同じ判定になっていること。

系はカオス的（たるんだハリスが張る瞬間など）で、丸め誤差ほどの差も数秒で 0.1 mm 台に育つ（Python 版どうしでも、
初期位置を 1e-15 m ずらすと同じ速さで離れる）。そこで、短い合わせの試行は軌道と結果を、種ごとに直接見比べる。
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pytest

from theawase.core.params import CoreParams
from theawase.core.scenarios import awase, bite_ready_world, run_until
from theawase.core.simulator import Simulator

ROOT = Path(__file__).resolve().parents[1]
RES = ROOT / "ios/TheAwase/Resources"
CXX = os.environ.get("CXX") or shutil.which("c++") or shutil.which("g++") or shutil.which("clang++")
needs_cxx = pytest.mark.skipif(not CXX, reason="C++ のコンパイラがない")


def test_generated_files_are_up_to_date():
    """構造体と JSON は params.py・config.py・params/*.yaml から作り直したものと一致する。"""
    r = subprocess.run([sys.executable, "tools/gen_cpp_params.py", "--check"], cwd=ROOT, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


@pytest.fixture(scope="module")
def probe(tmp_path_factory):
    out = tmp_path_factory.mktemp("cpp")
    flags = ["-std=c++17", "-O1", f"-I{ROOT / 'cpp/include'}"]
    src = [*sorted((ROOT / "cpp").glob("*.cpp")), ROOT / "tests/cpp/probe.cpp"]

    def build(p):
        r = subprocess.run([CXX, *flags, "-c", str(p), "-o", str(out / (p.stem + ".o"))], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
    with ThreadPoolExecutor(os.cpu_count()) as ex:
        list(ex.map(build, src))
    subprocess.run([CXX, *map(str, out.glob("*.o")), "-o", str(out / "probe")], check=True)

    def run(*args) -> list[str]:
        r = subprocess.run([str(out / "probe"), str(RES), *map(str, args)], capture_output=True, text=True)
        assert r.returncode == 0, f"{r.returncode}: {r.stderr}"
        return r.stdout.splitlines()
    return run


@needs_cxx
def test_random_numbers_match_numpy(probe):
    for seed, line in zip([0, 12345, [7, 0x7A77], 8123456789012345678], probe("rng"), strict=True):
        r = np.random.default_rng(seed)
        a = b = c = 0.0
        for _ in range(20000):
            a += r.normal()
            b += r.exponential(2.0)
            c += r.uniform(-1, 3)
        k = 0
        for _ in range(1000):
            k = (k * 3 + int(r.choice(4, p=[0.1, 0.2, 0.3, 0.4]))) % 1000003
        got = line.split()
        assert [int(got[3]), int(got[4])] == [k, int(r.integers(2**63))]
        assert [float(got[i]) for i in (0, 1, 2)] == pytest.approx([a, b, c], rel=1e-12)
        assert float(got[5]) == pytest.approx(r.lognormal(0.1, 0.5), rel=1e-14)


def _python_bite(seed, wait, lift, dur, yaw):
    w = bite_ready_world(CoreParams(), seed)
    sim, f = Simulator(w), w.fish[0]
    row = lambda: [w.t, *w.float.pos, *w.sinker.pos, *w.baits[0].pos, *w.baits[1].pos, *f.body.pos, f.body.psi, f.plane.yaw]
    rows = [row()]
    run_until(sim, lambda _: f.held is not None, 3.0)
    rows.append(row())
    w.run(wait)
    rows.append(row())
    awase(sim, lift, dur, 0.6, yaw)
    return rows, w


@needs_cxx
@pytest.mark.parametrize("seed, wait, lift, dur, yaw", [
    (0, 0.2, 0.3, 0.15, 0.0),  # 口掛かり
    (1, 0.05, 0.25, 0.12, 0.2),  # 斜め、すっぽ抜け
    (2, 1.0, 0.35, 0.2, 0.0),  # 遅い合わせ
    (3, 0.1, 0.9, 0.12, 0.0),  # 強すぎる合わせ
])
def test_awase_trials_match_python(probe, seed, wait, lift, dur, yaw):
    rows, w = _python_bite(seed, wait, lift, dur, yaw)
    out = [x.split() for x in probe("bite", seed, wait, lift, dur, yaw)]
    got = [[float(v) for v in x[1:]] for x in out if x[0] == "S"]
    diff = np.abs(np.array(got) - np.array(rows)).max(axis=1)
    assert diff[:2].max() < 1e-7  # なじませてから吸い込みまで（約 1.7 s）
    assert diff[2] < 2e-4  # 咥えている間（ハリスのたるみと張りで差が育つ）も 0.2 mm まで
    events = [(float(x[1]), x[2]) for x in out if x[0] == "E"]
    assert [k for _, k in events] == [e.kind for e in w.events]
    assert [t for t, _ in events] == pytest.approx([e.t for e in w.events], abs=0.003)
    assert out[-1] == ["R", str(w.result)]


@needs_cxx
@pytest.mark.parametrize("seed, school", [(7, 0), (7, 3)])
def test_session_results_and_replay_match_python(probe, seed, school):
    """1 投の結果の文と振り返りのデータ。school > 0 は、大きさの違う魚が最大 school 尾寄る投。"""
    from theawase.game.replay import ReplayRecorder
    from theawase.game.session import GameSession, Phase, SessionConfig

    cfg = SessionConfig(fish_count_max=school, fish_size_varies=True) if school else SessionConfig()
    s, rec = GameSession(CoreParams(), cfg, seed=seed), ReplayRecorder()
    for r, line in enumerate(probe("session", seed, 3.0, 2, school)):
        lift, yaw, dur = 0.2 + 0.1 * (r % 4), (r % 3 - 1) * 0.15, 0.1 + 0.03 * (r % 3)
        n = 0
        while s.phase is not Phase.RESULT:
            n += 1
            k = min(max((n / 60 - 3.0) / dur, 0), 1)
            s.update(1 / 60, s.rest_angle + lift * k, yaw * k)
            rec.feed(s)
        q, got = s.result, line.split("|")
        assert got[:-1] == [q.kind, q.title, q.subtitle, f"{q.t_start:.6f}", *q.details]
        a, b = bytes.fromhex(got[-1]), rec.encode(s)
        assert len(a) == len(b) > 0
        # 四捨五入の境目で 1 単位（0.2 mm）だけ違うことがある
        assert sum(x != y for x, y in zip(a, b)) < 0.05 * len(a)
        s.recast()


@needs_cxx
def test_motion_rod_is_the_same_in_any_holding_angle(probe):
    """寝かせて持っても、ほぼ垂直に持っても（画面を見る持ち方）、手前へ起こせば同じだけ竿が立つ。"""
    lift = 0.7 * (0.45 - 0.04)
    rows = [[float(v) for v in line.split()] for line in probe("hand")]
    assert len(rows) == 16
    for base, script, armed, peak, low, side in rows:
        assert armed == 1
        if script == 0:  # 手前へ起こす: 左右には振れない
            assert peak == pytest.approx(lift, abs=1e-6) and side == 0.0
        elif script == 1:  # 下げて戻しても竿は立たない
            assert peak == 0.0 and low < -0.1
        elif script == 2:  # 横へ倒しただけでは竿は立たない。右は正
            assert peak < 0.02 and side == pytest.approx(0.7 * (0.3 - 0.04), abs=0.02)
        else:
            assert peak > 0.8 * lift and side > 0.1


@needs_cxx
def test_c_interface(probe):
    out = probe("api")
    assert "rod" in out[0] and "lenght" in out[0]  # 上書きの設定の間違いは項目名つきで伝える
    assert "phone_gain" in out[1]
    events, kind = out[2].split()
    assert int(events) & 6 == 6 and kind  # 合わせと結果の両方が知らされる


@needs_cxx
def test_faster_than_real_time(probe):
    """クラウドの 1 コアで実時間の約 60 倍（-O2）。遅い機械でも余裕があること。"""
    assert float(probe("speed", 1)[0]) > 3.0
    assert float(probe("speed", 5)[0]) > 2.0  # 画面で選べる最大の数
