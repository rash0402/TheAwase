"""採餌行動の拡張（2026-12-19 調査、docs/research/hera_feeding.md）。

サワリ（バラケ粒子の小吸引）・事後動作の softmax・飲み込み・吐き出し後の再吸い込み・
ウワズリの持ち越し・水温。どれも行動層は魚体の目標速度と口の指令だけを出し、
ウキの動きは物理（流れ場→エサ→ハリス→オモリ→ウキ）から出ることを確かめる。
"""

import numpy as np
import pytest

from theawase.core import CoreParams, Simulator
from theawase.core.fish.behavior import HeraBrain, HeraState, motion_probabilities, temperature_factor
from theawase.core.scenarios import awase, bite_ready_world, run_until
from theawase.core.world import FishMood, World


def test_motion_probabilities_signs():
    """文書 v0.2 §4.4: 活性が高いと rise/dive が増え、底釣りでは rise が増える（符号だけが経験則）。"""
    prior = (0.55, 0.2, 0.15, 0.1)
    lo = motion_probabilities(prior, 0.2, False, 2.0, 1.0, 0.5)
    hi = motion_probabilities(prior, 0.9, False, 2.0, 1.0, 0.5)
    bottom = motion_probabilities(prior, 0.9, True, 2.0, 1.0, 0.5)
    for pr in (lo, hi, bottom):
        assert pr.sum() == pytest.approx(1.0)
    assert hi[1] + hi[2] > lo[1] + lo[2]
    assert bottom[1] > hi[1]
    # 活性が基準値なら基準確率そのもの
    np.testing.assert_allclose(motion_probabilities(prior, 0.5, False, 2.0, 1.0, 0.5), np.array(prior) / sum(prior))


def test_temperature_scales_activity_and_stops_feeding():
    p = CoreParams().behavior
    assert temperature_factor(10.0, 2.0, 20.0) == pytest.approx(0.5)
    assert temperature_factor(25.0, 2.0, 20.0) > 1.0
    rng = np.random.default_rng(0)
    warm = HeraBrain(p, CoreParams().hold, rng, water_temp=24.0)
    cold = HeraBrain(p, CoreParams().hold, rng, water_temp=8.0)
    assert warm.activity > cold.activity
    # 限界水温（4 ℃）未満では匂いが濃くても寄らない
    w = World(CoreParams().override({"env": {"water_temp": 3.0}}))
    w.run(3.0)
    assert w.fish[0].brain.feeding is False
    assert w.fish[0].brain.state is HeraState.CRUISE


def _inspect_world(seed, **behavior):
    p = CoreParams().override({"behavior": behavior}) if behavior else CoreParams()
    w = bite_ready_world(p, seed=seed)
    w.fish[0].brain.force_state(HeraState.INSPECT, 1e9)
    return w


@pytest.mark.slow
def test_v5_sawari_from_nibbles_is_small():
    """V5（サワリ）: 品定め中の小吸引で、ウキが 1 目盛り（10 mm）未満・0.2 mm 以上ふらつく。

    小吸引がないとき、品定め中のウキはエサの溶解によるゆっくりした戻りしか示さない。
    """
    amps = []
    for seed in (0, 1, 4):
        w = _inspect_world(seed)
        ts, ys = [], []
        for _ in range(6000):
            w.step(0.001)
            ts.append(w.t)
            ys.append(w.float.top_point()[1])
        ts, ys = np.array(ts), np.array(ys)
        if any(e.kind == "capture" for e in w.events):
            continue
        for e in w.events:
            if e.kind != "nibble":
                continue
            i = int(np.searchsorted(ts, e.t))
            base = ys[max(i - 50, 0):i].mean()
            seg = ys[i:i + 400]
            amps.append(max(seg.max() - base, base - seg.min()))
    assert len(amps) >= 4
    amps = np.array(amps)
    assert amps.max() < 0.010
    assert np.median(amps) > 2e-4


def test_no_nibble_means_no_sawari():
    w = _inspect_world(0, nibble_rate=0.0)
    ys = []
    for _ in range(3000):
        w.step(0.001)
        ys.append(w.float.top_point()[1])
    dy = np.diff(np.array(ys))
    # 溶解による単調な戻り（上向き）だけで、下向きの動きはほぼない
    assert dy.min() > -2e-5
    assert not any(e.kind == "nibble" for e in w.events)


@pytest.mark.slow
def test_swallow_moves_bait_to_back_of_mouth():
    """飲み込み: ハザードで起き、口内のエサを口腔の奥へ運ぶ。掛かれば hooked に swallowed が付く。"""
    p = CoreParams().override({
        "behavior": {"swallow_rate": 200.0, "hunger": 1.0},
        "hold": {"T_hold_median": 5.0, "T_hold_logsigma": 0.01},
    })
    w = bite_ready_world(p, seed=0)
    sim = Simulator(w)
    assert run_until(sim, lambda w: any(e.kind == "swallowed" for e in w.events), 2.0)
    f = w.fish[0]
    assert f.mouth_state is not None and f.mouth_state.swallowed
    assert f.mouth_state.depth > 0.5 * p.suction.cavity_length
    t0 = awase(sim, 0.12, 0.08)
    hooked = [e for e in w.events if e.kind == "hooked" and e.t >= t0]
    if hooked:
        assert hooked[0].detail["swallowed"] is True


@pytest.mark.slow
def test_regrasp_after_spit():
    """吐き出した後、同じエサをまた吸い込みに来る（繰り返しのカラツンの素地）。"""
    p = CoreParams().override({
        "behavior": {"regrasp_prob": 1.0, "hunger": 1.0, "inspect_time_mean": 0.2, "swallow_rate": 0.0},
        "hold": {"T_hold_median": 0.2, "T_hold_logsigma": 0.01},
    })
    w = bite_ready_world(p, seed=1)
    sim = Simulator(w)
    run_until(sim, lambda w: sum(e.kind == "capture" for e in w.events) >= 2, 6.0)
    kinds = [e.kind for e in w.events]
    assert kinds.count("capture") >= 2
    first_release = next(i for i, k in enumerate(kinds) if k in ("expelled", "slipped"))
    assert "capture" in kinds[first_release:]


def test_alarm_carries_over_as_uwazuri():
    """エサが目の前で跳ねると驚き、次の投へ警戒と泳層の浮き（ウワズリ）を持ち越す。"""
    w = _inspect_world(0, nibble_rate=0.0)
    w.run(0.2)
    w.baits[1].vel[:] = [0.0, 1.0]  # 空振りのアワセでエサが跳ね上がった
    w.run(0.002)
    assert any(e.kind == "alarm" for e in w.events)
    brain = w.fish[0].brain
    assert brain.state is HeraState.RETREAT
    mood = w.mood_out()
    bp = w.params.behavior
    assert mood.caution_extra == pytest.approx(bp.miss_caution_gain)
    assert mood.rise == pytest.approx(bp.miss_rise)
    nxt = mood.recovered(bp.mood_recovery)
    assert 0.0 < nxt.rise < mood.rise
    w0 = World(CoreParams())
    w2 = World(CoreParams(), mood=nxt)
    assert w2.fish[0].home[1] == pytest.approx(w0.fish[0].home[1] + nxt.rise)
    assert w2.fish[0].brain.caution > w0.fish[0].brain.caution
    assert isinstance(FishMood().recovered(0.5), FishMood)
