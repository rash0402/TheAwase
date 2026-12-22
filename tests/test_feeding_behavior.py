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


def _inspect_world(seed, groundbait=False, **behavior):
    # 既定ではバラケの粒子系を切り、粒子がエサの手前にあると仮定した小吸引を見る。
    # 実在する粒子を吸うサワリはエサから離れた粒子も吸うので、ウキの揺れがさらに小さい（調査メモ §7.16）
    p = CoreParams().override({"behavior": behavior, "groundbait": {"enabled": groundbait}})
    w = bite_ready_world(p, seed=seed)
    w.fish[0].brain.force_state(HeraState.INSPECT, 1e9)
    return w


@pytest.mark.slow
def test_v5_sawari_from_nibbles_is_small():
    """V5（サワリ）: 品定め中の小吸引で、ウキが 1 目盛り（10 mm）未満・0.2 mm 以上ふらつく。

    小吸引がないとき、品定め中のウキはエサの溶解によるゆっくりした戻りしか示さない。
    振れ幅は小吸引がエサに届くかどうかで二峰的に分かれ、シードでばらつくので分位点で見る
    （エサを軽くしてなじみ約 3 目盛りにした 2026-12-20 以降、中央値は 0.2 mm 前後）。
    """
    amps = []
    for seed in range(10):
        w = _inspect_world(seed)
        ts, ys = [], []
        for _ in range(6000):
            w.step(0.001)
            ts.append(w.t)
            ys.append(w.float.top_point()[1])
        ts, ys = np.array(ts), np.array(ys)
        caps = [e.t for e in w.events if e.kind == "capture"]
        for e in w.events:
            # 小吸引でエサごと口に入った場合（サワリから食った）は、その後の動きはアタリなので除く
            if e.kind != "nibble" or any(e.t <= c <= e.t + 0.4 for c in caps) or any(c < e.t for c in caps):
                continue
            i = int(np.searchsorted(ts, e.t))
            base = ys[max(i - 50, 0):i].mean()
            seg = ys[i:i + 400]
            amps.append(max(seg.max() - base, base - seg.min()))
    assert len(amps) >= 4
    amps = np.array(amps)
    assert np.percentile(amps, 90) < 0.010  # ほとんどは 1 目盛り未満
    assert np.percentile(amps, 75) > 2e-4  # 見える程度のふらつきが珍しくない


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
    t_sw = w.t
    while w.t < t_sw + 0.4:  # throat.transport_speed で奥へ運ばれる
        sim.advance(sim.dt)
    assert f.mouth_state is not None and f.mouth_state.depth > p.suction.cavity_length
    t0 = awase(sim, 0.12, 0.08)
    hooked = [e for e in w.events if e.kind == "hooked" and e.t >= t0]
    if hooked:
        assert hooked[0].detail["swallowed"] is True


@pytest.mark.slow
def test_regrasp_after_spit():
    """吐き出した後、同じエサをまた吸い込みに来る（繰り返しのカラツンの素地）。"""
    p = CoreParams().override({
        # 事後動作は「その場」に固定する（潜行は保持が長く、潜った先から戻るのに時間がかかる。§7.20）
        "behavior": {"regrasp_prob": 1.0, "hunger": 1.0, "inspect_time_mean": 0.2, "swallow_rate": 0.0,
                     "hold_motion_prior": (1.0, 0.0, 0.0, 0.0), "kizami_prob": 0.0},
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
    w.baits[1].vel[:] = [0.0, 1.0, 0.0]  # 空振りのアワセでエサが跳ね上がった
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


def _obs(t, target_speed, busy=False):
    from theawase.core.fish.behavior import FishObservation
    return FishObservation(
        t=t, pos=np.array([-0.2, 0.0]), vel=np.zeros(2), psi=0.0, mouth=np.array([-0.035, 0.0]),
        target=np.zeros(2), scent=1.0, holding=False, held_tension=0.0, suction_busy=busy,
        captured=False, hooked=False, home=np.array([-0.5, 0.0]), target_speed=target_speed,
    )


def test_lure_shortens_inspection():
    """誘い: 品定め中にエサがゆっくり動くと、一拍（lure_delay）おいて吸い込みに移る［経験則］。"""
    p = CoreParams().override({"behavior": {"lure_response": 1.0, "hunger": 1.0, "nibble_rate": 0.0}})
    bp = p.behavior
    b = HeraBrain(bp, p.hold, np.random.default_rng(0), water_temp=20.0)
    b.force_state(HeraState.INSPECT, 100.0)
    dt = 0.001
    t = 0.0
    for _ in range(200):  # 静止したエサ: 品定めのまま
        t += dt
        b.decide(_obs(t, 0.0), dt)
    assert b.state is HeraState.INSPECT
    b.decide(_obs(t + dt, 0.05), dt)  # 誘いでエサが 5 cm/s で動いた
    t += dt
    n = 0
    while b.state is HeraState.INSPECT and n < 2000:
        t += dt
        n += 1
        b.decide(_obs(t, 0.0), dt)
    assert b.state is HeraState.STRIKE
    assert n * dt == pytest.approx(bp.lure_delay, abs=0.01)


def test_lure_ignores_fast_jerk_and_own_suction():
    p = CoreParams().override({"behavior": {"lure_response": 1.0, "hunger": 1.0, "nibble_rate": 0.0}})
    b = HeraBrain(p.behavior, p.hold, np.random.default_rng(0), water_temp=20.0)
    b.force_state(HeraState.INSPECT, 100.0)
    b.decide(_obs(0.001, 0.05, busy=True), 0.001)  # 自分の吸い込み中
    b.decide(_obs(0.002, 0.05), 0.001)  # 直後（0.5 s 以内）
    assert b.duration == pytest.approx(100.0)
    b.decide(_obs(1.0, p.behavior.spook_speed + 0.1), 0.001)  # 驚くほど速い動きは誘いではない
    assert b.duration == pytest.approx(100.0)


def test_atari_labeler_operational_definitions():
    """文書 §8.2 の操作的定義でラベルが付く（合成した目盛りの時系列）。"""
    from theawase.core.atari import label_series

    dt = 0.005
    ts = np.arange(0.0, 6.0, dt)
    h = np.full_like(ts, 10.0)
    h[(ts > 1.0) & (ts < 1.5)] += 0.3 * np.sin(2 * np.pi * 4 * ts[(ts > 1.0) & (ts < 1.5)])  # サワリ
    m = (ts >= 2.0) & (ts < 2.5)
    h[m] = 10.0 - np.minimum((ts[m] - 2.0) / 0.1, 1.5)  # 0.1 s で 1.5 目盛り沈む → ツン
    m = (ts >= 3.0) & (ts < 3.6)
    h[m] = 14.5  # エサ落ち（13）を 1.5 目盛り超える → 食い上げ
    h[(ts >= 4.5) & (ts < 4.8)] = 0.0  # 水没 → 消し込み
    labels = [e.label for e in label_series(ts, h, h0=13.0)]
    for lab in ("sawari", "tsun", "kuiage", "keshikomi"):
        assert lab in labels
    assert labels.index("sawari") < labels.index("tsun") < labels.index("kuiage") < labels.index("keshikomi")


def test_atari_labeler_muzu_and_kizami():
    """ムズッ（押さえるような沈み）と刻み（小刻みな段）の操作的定義（合成した目盛りの時系列）。"""
    from theawase.core.atari import label_series

    dt = 0.005
    ts = np.arange(0.0, 12.0, dt)
    h = np.full_like(ts, 10.0)
    m = (ts >= 1.5) & (ts < 3.0)
    h[m] = 10.0 - np.minimum((ts[m] - 1.5) / 0.4, 1.0) * 0.8  # 0.4 s で 0.8 目盛り → ムズッ
    h[ts >= 3.0] = 10.0
    for k in range(4):  # 0.4 s おきに 0.05 s で 0.3 目盛りずつ沈む段 → 刻み
        m = ts >= 5.0 + 0.4 * k
        h[m] -= np.minimum((ts[m] - (5.0 + 0.4 * k)) / 0.05, 1.0) * 0.3
    h[ts >= 7.5] = 10.0
    m = (ts >= 9.0) & (ts < 9.6)
    h[m] = 10.0 - np.minimum((ts[m] - 9.0) / 0.1, 1.5)  # 鋭い 1.5 目盛り → ツン（ムズッではない）
    ev = label_series(ts, h, h0=13.0)
    lab = [(e.label, e.t) for e in ev if e.label != "sawari"]
    assert any(name == "muzu" and 1.5 <= t <= 2.2 for name, t in lab)
    assert any(name == "kizami" and 5.0 <= t <= 6.6 for name, t in lab)
    assert any(name == "tsun" and 9.0 <= t <= 9.2 for name, t in lab)
    assert not any(name == "muzu" and t >= 8.9 for name, t in lab)
    assert not any(name == "tsun" and t < 8.9 for name, t in lab)


def test_atari_labeler_ignores_continued_sink_and_smooth_sink():
    """吐き出し後の惰性の沈み続けや、止まらずに続く滑らかな沈みは、ムズッ・刻みにしない。"""
    from theawase.core.atari import label_series

    dt = 0.005
    ts = np.arange(0.0, 8.0, dt)
    h = np.full_like(ts, 10.0)
    # 1) 保持で引かれて 2 目盛り/s で沈んでいたウキが、吐き出し（2.0 s）の後も惰性で 0.6 目盛り沈んで止まる
    #    （自然な寄りでの実測: 吐き出し直前 2〜3 目盛り/s、その後 0.3〜1.9 目盛り・0.3〜0.8 s）
    m = (ts >= 1.0) & (ts < 2.0)
    h[m] = 10.0 - (ts[m] - 1.0) * 2.0
    m = ts >= 2.0
    h[m] = 8.0 - 2.0 * 0.3 * (1 - np.exp(-(ts[m] - 2.0) / 0.3))
    # 2) 戻ったあと、5 s から 1 目盛り/s で 1 s 滑らかに沈む（止まらない沈みは段ではない）
    h[ts >= 4.0] = 10.0
    m = ts >= 5.0
    h[m] = 10.0 - np.clip(ts[m] - 5.0, 0.0, 1.0)
    ev = label_series(ts, h, h0=13.0)
    lab = [(e.label, round(e.t, 2)) for e in ev if e.label != "sawari"]
    assert not any(name == "muzu" and 1.9 <= t <= 4.0 for name, t in lab), lab
    assert not any(name == "kizami" for name, t in lab), lab


def test_atari_labeler_kizami_after_tsun_and_muzu_onset():
    """ツンで始まった刻みも刻みとして出す。ムズッには沈み始めの時刻を付ける。"""
    from theawase.core.atari import label_series

    dt = 0.005
    ts = np.arange(0.0, 6.0, dt)
    h = np.full_like(ts, 10.0)
    h -= np.clip((ts - 1.0) / 0.1, 0.0, 1.0) * 1.3  # 1.0 s にツン（0.1 s で 1.3 目盛り）、そこで止まる
    for k in range(3):  # 止まった後、0.5 s おきに 0.1 s で 0.4 目盛りずつ沈む段
        t0 = 1.6 + 0.5 * k
        h -= np.clip((ts - t0) / 0.1, 0.0, 1.0) * 0.4
    h[ts >= 3.5] = 10.0
    m = ts >= 4.5
    h[m] -= np.clip((ts[m] - 4.5) / 0.4, 0.0, 1.0) * 0.8  # 4.5 s から 0.4 s で 0.8 目盛り → ムズッ
    ev = [e for e in label_series(ts, h, h0=13.0) if e.label != "sawari"]
    assert any(e.label == "tsun" and 1.0 <= e.t <= 1.15 for e in ev)
    assert any(e.label == "kizami" and 2.5 <= e.t <= 2.8 for e in ev), [(e.label, e.t) for e in ev]
    mz = [e for e in ev if e.label == "muzu"]
    assert mz and 4.4 <= mz[0].onset <= 4.6 < mz[0].t


def test_activity_override_from_world_and_session():
    """活性は外から 1 つの値で与えられ（ゲームの活性バー）、行動層の活性 a として使われる。"""
    from theawase.game.session import GameSession

    w = World(CoreParams())
    a0 = w.fish[0].brain.activity
    w.set_activity(0.9)
    assert w.fish[0].brain.activity == pytest.approx(0.9)
    w.set_activity(None)
    assert w.fish[0].brain.activity == pytest.approx(a0)
    s = GameSession(seed=0)
    assert s.set_activity(1.7) == 1.0
    assert s.world.fish[0].brain.activity == pytest.approx(1.0)
    s.recast()
    assert s.world.fish[0].brain.activity == pytest.approx(1.0)  # 次の投にも持ち越す


@pytest.mark.slow
def test_muzu_gentle_take_sinks_float_slowly():
    """ムズッ: 活性が低いと弱く吸い込み、エサは口に残ったまま、ウキはツンより遅く小さく沈む。"""
    held, drops, nibble_captures = 0, [], 0
    for seed in (2, 3, 5, 8):  # 自然な寄り（投入から）。品定めの後に吸い込み方が決まる
        # バラケの粒子系を切る（両バリとも径 8 mm の団子）。粒子系があるとバラケが速く小さくなり、
        # 弱い吸い込みで小さくなったバラケは口から抜ける（カラツン、調査メモ §7.16）。ここではムズッのしくみだけを見る
        p = CoreParams().override({"sim": {"seed": seed}, "behavior": {"muzu_prob": 10.0, "kizami_prob": 0.0},
                                   "groundbait": {"enabled": False}})
        w = World(p, start="cast")
        w.set_activity(0.3)  # muzu_prob·(1 − a) > 1 なので本吸い込みは必ず弱い
        ts, hs = [], []
        while w.t < 16.0 and not any(e.kind == "capture" and w.t > e.t + 0.3 for e in w.events):
            w.step(0.001)
            ts.append(w.t)
            hs.append(w.float.exposure_marks())
        cap = next((e.t for e in w.events if e.kind == "capture"), None)
        if cap is None:
            continue
        # 品定めの小吸引（サワリ）でバラケごと口に入ることがある（糸の抗力を魚の流れに対する相対速度にし、
        # 低 Re の C_D を大きくした後、シード 2 で発生。2026-12-21）。それはムズッではないので数えない
        if any(e.kind == "nibble" and cap - 0.1 <= e.t <= cap for e in w.events) and not any(
                e.kind in ("gentle_take", "take") and cap - 0.3 <= e.t <= cap for e in w.events):
            nibble_captures += 1
            continue
        assert any(e.kind == "gentle_take" and cap - 0.3 <= e.t <= cap for e in w.events)
        if not any(e.kind == "slipped" and e.t < cap + 0.2 for e in w.events):
            held += 1
        ts, hs = np.array(ts), np.array(hs)
        base = hs[(ts > cap - 0.1) & (ts <= cap)].mean()
        drops.append(base - hs[(ts > cap) & (ts <= cap + 0.15)].min())
    assert nibble_captures <= 1
    assert len(drops) >= 3 and held >= 3
    assert np.median(drops) < 0.8  # 0.15 s での沈みはツン（1 目盛り以上）より小さい


def test_dive_hold_is_longer():
    """潜行（消し込み）を選んだ魚は保持の上限が dive_hold_factor 倍（深く食い込んだ魚, 調査メモ §7.20）。"""
    durations = {}
    for name, prior in (("stay", (1.0, 0.0, 0.0, 0.0)), ("dive", (0.0, 0.0, 1.0, 0.0))):
        p = CoreParams().override({"behavior": {"hold_motion_prior": prior, "kizami_prob": 0.0}})
        b = HeraBrain(p.behavior, p.hold, np.random.default_rng(3))
        b._begin_hold(0.0, 1.0)
        durations[name] = b.duration
    assert durations["dive"] == pytest.approx(durations["stay"] * CoreParams().behavior.dive_hold_factor)


def _diving_brain(**behavior):
    p = CoreParams().override({"behavior": {"hold_motion_prior": [0.0, 0.0, 1.0, 0.0], **behavior}})
    b = HeraBrain(p.behavior, p.hold, np.random.default_rng(0))
    b._begin_hold(0.0, 1.0)
    return p, b


def test_hold_extensions_do_not_multiply():
    """潜行と飲み込みが重なっても、保持時間の倍率は掛け合わせず大きい方を使う（以前は 7.5 倍、最長 14 s）。"""
    p, b = _diving_brain()
    base = b.hold_base
    assert b.duration == pytest.approx(base * p.behavior.dive_hold_factor)
    b._extend_hold(p.behavior.swallow_hold_factor)
    assert b.duration == pytest.approx(base * max(p.behavior.dive_hold_factor, p.behavior.swallow_hold_factor))


def test_dive_ends_and_mouth_speed_is_limited():
    """潜行は dive_time 程度で終わってその場の保持に移り、回転と並進を合わせた口の速さは hold_dive_speed を超えない。"""
    p, b = _diving_brain(swallow_rate=0.0)
    b.duration = 1e9
    obs = _obs(0.0, 0.0)
    obs.holding = True
    obs.pos = obs.mouth - np.array([p.fish.mouth_offset, 0.0])
    dt, psi_prev, v_max = 1e-3, 0.0, 0.0
    while b.timer < b.dive_end:
        cmd = b.decide(obs, dt)
        turn = abs(cmd.psi_des - psi_prev) / dt
        psi_prev = obs.psi = cmd.psi_des
        v_max = max(v_max, abs(cmd.v_des[1]) + turn * p.fish.mouth_offset)
        assert b.timer < 20.0
    b.decide(obs, dt)
    assert v_max <= p.behavior.hold_dive_speed * 1.01
    assert b.style.name == "TSUN"


@pytest.mark.slow
def test_diving_fish_does_not_pull_hook_out_by_itself():
    """竿を動かさなければ、潜った魚が自分の引きでハリをエサから抜くことはない（以前は取り込みの約 0.3 s 後に大半が抜けた）。"""
    for seed in (1, 3, 8):
        w = bite_ready_world(CoreParams().override({"behavior": {"hold_motion_prior": [0.0, 0.0, 1.0, 0.0]}}), seed=seed)
        sim = Simulator(w)
        assert run_until(sim, lambda w: w.fish[0].held is not None, 2.0)
        assert run_until(sim, lambda w: w.fish[0].held is None, 6.0)
        assert not any(e.kind == "slipped" for e in w.events)
        assert any(e.kind == "expelled" for e in w.events)


def test_only_anglers_action_raises_caution():
    """竿を動かしていないときに魚が自分でエサを外しても、警戒・泳層の浮き（ウワズリ）はたまらない。"""
    for moved in (False, True):
        w = _inspect_world(0, nibble_rate=0.0)
        if moved:
            w.set_hand(w.rod.pivot, w.rod.hand_angle, (0.0, 0.0), 1.0)
        w.run(0.001)
        w._alarm(w.fish[0], "pulled_out")
        assert w.fish[0].brain.state is HeraState.RETREAT
        assert (w.mood_out().caution_extra > 0.0) is moved
        assert (w.mood_out().rise > 0.0) is moved


def test_atari_labeler_ignores_settling_and_tails():
    """打ち込み直後の高いトップを食い上げに、ツンの出だし・尾をサワリに数えない。"""
    from theawase.core.atari import label_series

    dt = 0.005
    ts = np.arange(0.0, 8.0, dt)
    h = 16.0 - 6.0 * np.clip(ts / 2.0, 0.0, 1.0)  # トップが全部出た状態から 2 s でなじむ
    assert not [e.label for e in label_series(ts, h, h0=13.0) if e.label == "kuiage"]
    h = np.full_like(ts, 10.0)
    h -= np.clip((ts - 4.0) / 0.1, 0.0, 1.0) * 1.5 * (ts < 4.6)  # ツン
    m = ts >= 4.6
    h[m] = 8.5 + 1.5 * np.clip((ts[m] - 4.6) / 0.5, 0.0, 1.0)  # 戻り
    lab = [e.label for e in label_series(ts, h, h0=13.0)]
    assert lab == ["tsun"], lab
