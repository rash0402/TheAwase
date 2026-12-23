"""フルシステムでのアワセ（竿→道糸→ウキ→オモリ→ハリス→ハリ→口）と検証項目 V5・V7。

魚が自然に寄るまでの待ち時間を省くため、scenarios.bite_ready_world で魚をエサの手前に置く。
"""

import collections

import numpy as np
import pytest

from theawase.core import Simulator
from theawase.core.hooking import classify_awase
from theawase.core.params import CoreParams
from theawase.core.scenarios import awase, bite_ready_world, run_until

# 既定値 μ_p = 0.5 を明示して使う（文書 v0.1 の 0.3 では最適タイミングでも口掛かり率が 2 割程度）。
MU = 0.5
SEEDS = range(6)


# アワセ: 竿を 0.3 rad（穂先で約 1 m）立てる。穂先を水中に入れた構えで沈んだ道糸のたるみを取るにはこの程度要る
# （0.12 rad / 0.08 s では、ウキが潜るだけでハリまで届かない。調査メモ §7.9）
D_ANGLE = 0.3
SHARP = 0.15


def _trial(seed, after_suction, duration, d_angle=D_ANGLE, mu=MU):
    """吸い込み開始から after_suction 秒後に竿を立てる。負なら吸い込み開始より前（同じシードで時刻を先に求める）。"""
    p = CoreParams().override({"hook": {"mu_point": mu}})
    w = bite_ready_world(p, seed=seed)
    sim = Simulator(w)
    assert run_until(sim, lambda w: w.fish[0].suction.phase.value == "suction", 2.0)
    if after_suction < 0.0:
        t_s = w.t
        w = bite_ready_world(p, seed=seed)
        sim = Simulator(w)
        run_until(sim, lambda w: w.t >= t_s + after_suction - 1e-9, 3.0)
    else:
        run_until(sim, lambda w: False, after_suction)
    t0 = awase(sim, d_angle, duration)
    return classify_awase(w.events, t0, 0.6), w


@pytest.mark.slow
def test_v7_timing_orders_outcomes():
    """V7: 早すぎ→すっぽ抜け、適正→口掛かり、遅すぎ→空振り（時間窓は書き込んでいない）。

    時刻は吸い込み開始から。竿の動きがハリに届くまでの伝達遅れ（沈んだ道糸で約 0.19 s）があるので、
    プレイヤーにとっての適正窓は物理的な窓より前にずれる（文書 §8）。早すぎは吸い込み開始の 0.1 s 前に竿を立てる。
    """
    res = collections.defaultdict(collections.Counter)
    seeds = range(10)
    for seed in seeds:
        for label, t in (("early", -0.1), ("good", 0.15), ("late", 1.5)):
            r, w = _trial(seed, t, SHARP)
            if r == "hooked" and any(e.kind == "hooked" and e.detail.get("site") == "throat" for e in w.events):
                r = "throat"  # 飲み込んだ魚は長く咥えており、遅い合わせでは喉に掛かる（§7.21）
            res[label][r] += 1
    # 適正だけは割合を見るので回数を増やす（10 回では 5〜7 回と揺れる。24 回では 2026-12-22 の修正の前後とも 15 回）
    for seed in range(10, 24):
        res["good"][_trial(seed, 0.15, SHARP)[0]] += 1
    n = len(seeds)
    # 早すぎでも稀に掛かる（2026-12-19 の姿勢制限後は 10 回中 2 回）。適正より明確に少なければよい
    assert res["early"]["hooked"] <= n // 4 and res["early"]["slipped"] >= n - 3
    assert res["early"]["hooked"] / n < res["good"]["hooked"] / 24
    assert res["good"]["hooked"] >= 24 // 2 + 1
    # 遅すぎ（1.5 s）は、飲み込んだ魚の喉掛かりを除けばほぼ空振り。刻み（咥えたまま長く処理する、2026-12-20 追加）で
    # 保持が延びた魚にはまだ口掛かりしうるので、口掛かりは 1 回まで許す（10 シード中 1 回、喉掛かりは 2 回）
    # 2026-12-22 にエサ落ち目盛りを実釣の目安（トップの付け根から 1/3）へ下げてオモリが重くなり、
    # 遅すぎでも口掛かりが 10 回中 2 回出るようになった（長く咥えている魚）。大半が空振り・喉掛かりであればよい
    assert res["late"]["miss"] + res["late"]["throat"] >= n - 2 and res["late"]["hooked"] <= 2
    assert res["good"]["throat"] == 0


@pytest.mark.slow
def test_slow_lift_slips_where_sharp_hooks():
    """同じ時刻でも、ゆっくり聞き上げると口掛かりが減る（張力で吐かれる・破断前に外れる）。"""
    sharp = sum(_trial(s, 0.15, SHARP)[0] == "hooked" for s in SEEDS)
    slow = sum(_trial(s, 0.15, 1.0)[0] == "hooked" for s in SEEDS)
    assert sharp > slow


@pytest.mark.slow
def test_hooked_fish_and_tension_path():
    """口掛かりしたとき、張力は竿→道糸→ウキ→オモリ→ハリスの経路で伝わり、合わせ切れしない。"""
    for seed in SEEDS:
        r, w = _trial(seed, 0.15, SHARP)
        if r == "hooked":
            ev = next(e for e in w.events if e.kind == "hooked")
            assert ev.detail["contact"] in ("lip", "wall")
            assert w.main_line.peak_tension > 0 and w.lower_line.peak_tension > 0
            assert ev.detail["peak_tension"] < w.params.line.tippet_break
            return
    pytest.fail("口掛かりが 1 回も起きなかった")


@pytest.mark.slow
def test_v5_float_signal_magnitudes():
    """V5: サワリ（品定め中の揺れ）は数 mm、保持中のアタリは 1〜3 目盛りの桁。"""
    # バラケの粒子系は切る（1 s のなじみでは粒子が下バリまで届かず、サワリから食う経路が変わる。調査メモ §7.16）
    w = bite_ready_world(CoreParams().override({"groundbait": {"enabled": False}}), seed=0)
    # シード 1 は吸い込んだ 0.04 s 後にハリが抜けて保持にならない（以前は抜けたハリが口の中を跳ね回り、保持が 0.3 s 続いていた。§7.22）
    sim = Simulator(w)
    fish = w.fish[0]
    from theawase.core.fish.behavior import HeraState

    fish.brain.force_state(HeraState.INSPECT, 3.0)
    sawari, hold = [], []
    for k in range(3000):
        sim.advance(sim.dt)
        state = fish.state_name
        if state == "品定め" and k >= 500:
            sawari.append(w.float.exposure_length())
        elif fish.held is not None:  # 状態「保持」は口を閉じてから始まる。取り込みの瞬間のツンを含めるため、咥えた時から測る
            hold.append(w.float.exposure_length())
        elif hold:
            break  # 小吸引からそのまま食った場合は、その保持をアタリとして使う
    sawari = np.array(sawari) * 1e3
    detrended = sawari - np.polyval(np.polyfit(np.arange(len(sawari)), sawari, 1), np.arange(len(sawari)))
    # 品定め中の揺れは数 mm 以下（下限は小吸引のサワリとして test_feeding_behavior の V5 で確かめる。
    # このシードでは小吸引からすぐ食うので、品定めの区間が短く揺れも小さい）
    assert np.ptp(detrended) < 10.0

    if not hold:
        assert run_until(sim, lambda w: w.fish[0].held is not None, 10.0)
        while fish.held is not None:
            sim.advance(sim.dt)
            hold.append(w.float.exposure_length())
    marks = np.ptp(hold) / w.params.float.mark_spacing
    assert 0.3 < marks < 6.0


@pytest.mark.slow
def test_strike_reaches_hook_one_minute_after_cast():
    """投入から 60 s 待っても、沈んだ道糸のたるみを竿 0.3 rad のアワセで取りきってハリが掛かる。

    以前は糸の C_D を低 Re に外挿して沈む速さが約 1.8 倍、ウキ下の糸の抵抗が約 1/10 で、
    ウキが約 0.55 cm/s で手前へ寄り、45 s 以降は 6 シードとも掛からなかった（調査メモ §7.17）。
    """
    p = CoreParams().override({"hook": {"mu_point": MU}})
    results = []
    for seed in range(4):
        w = bite_ready_world(p, seed=seed, settle=60.0)
        sim = Simulator(w)
        run_until(sim, lambda w: w.fish[0].suction.phase.value == "suction", 2.0)
        run_until(sim, lambda w: False, 0.15)
        t0 = awase(sim, D_ANGLE, SHARP)
        first = next((e for e in w.events if t0 <= e.t <= t0 + 0.6 and e.kind in ("hooked", "shallow", "slipped", "foul")), None)
        results.append((classify_awase(w.events, t0, 0.6), first and (first.t - t0, first.detail.get("peak_tension", 0.0))))
    # 見るのは「力がハリに届くか」。届いた後に刺さるか唇を滑るかは、この配置では摩擦の限界（μ_p = 0.5 で 27°）の前後 1〜数°で
    # 決まり、口の中心からの 0.2〜0.5 mm のずれで変わる（12 シードの掛かりは 8 → 2 回、§7.25）ので、掛かった回数は合否にしない。
    # 届いていれば、竿を振り終えてすぐ（12 シードで 0.174〜0.184 s）0.18 N 以上の張力でハリが動く
    for kind, hit in results:
        assert kind != "miss" and hit is not None, results
        assert hit[0] < 0.25 and hit[1] > 0.1, results


@pytest.mark.slow
def test_guard_ignores_legitimate_fast_strike():
    """とても速い合わせで仕掛けが水から飛び出しても、糸の張力で出せる加速度なのでガードは働かない（以前は数十回作動した）。

    発散のような、糸の切断荷重でも出せない加速度では今も働く。
    """
    w = bite_ready_world(CoreParams(), seed=0, settle=1.0)
    sim = Simulator(w)
    awase(sim, 0.9, 0.12, hold_after=0.4)
    assert max(b.pos[1] for b in w.baits + [w.sinker]) > 0.0  # 水面の上まで飛び出している
    assert w.guard_trips == 0
    limit = w._body_limit(w.sinker, w.lower_line.breaking_load)
    out = w._guard(np.array([10.0 * limit, 0.0, 0.0]), limit)
    assert w.guard_trips == 1 and np.linalg.norm(out) == pytest.approx(limit)
    assert np.all(w._guard(np.array([np.nan, 0.0, 0.0]), limit) == 0.0) and w.guard_trips == 2
