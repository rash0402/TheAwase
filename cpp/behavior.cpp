#include "theawase/behavior.hpp"

namespace theawase {
namespace {
constexpr double kInf = std::numeric_limits<double>::infinity();

/// 左右の向きを保ったまま、体軸の仰角を ±limit に制限した角度
double limit_pitch(double psi, double facing, double limit) {
    double pitch = clampd(std::atan2(std::sin(psi), facing * std::cos(psi)), -limit, limit);
    return std::atan2(std::sin(pitch), facing * std::cos(pitch));
}
double pitch_toward(V2 v, double facing, double limit) {
    double pitch = hyp(v) > 1e-4 ? std::atan2(v.y, std::abs(v.x) + 0.02) : 0.0;
    pitch = clampd(pitch, -limit, limit);
    return std::atan2(std::sin(pitch), facing * std::cos(pitch));
}
V2 capped(V2 v, double limit) {
    double sp = hyp(v);
    return sp > limit ? v * (limit / sp) : v;
}
double wrap(double a) { return std::atan2(std::sin(a), std::cos(a)); }
FishCommand move(V2 v, double psi) {
    FishCommand c;
    c.v_des = v;
    c.psi_des = psi;
    return c;
}
}  // namespace

HeraBrain::HeraBrain(const BehaviorParams& p, const HoldParams& hold, Rng* rng, double water_temp, double caution)
    : caution_extra(caution), p_(p), hold_(hold), rng_(rng) {
    temp_factor_ = clampd(std::pow(p.activity_q10, (water_temp - p.activity_temp_ref) / 10.0), 0.2, 2.0);
    feeding_ = water_temp >= p.feeding_temp_min;
    sway_phase_ = rng->uniform(0.0, 2.0 * kPi);
}

void HeraBrain::alarm() {
    ++alarms;
    caution_extra = std::min(caution_extra + p_.miss_caution_gain, 1.0);
    startle();
}

void HeraBrain::startle() {
    if (state == HeraState::Approach || state == HeraState::Inspect || state == HeraState::Strike || state == HeraState::Retreat) {
        short_retreat_ = false;
        nibble_target_.reset();
        go(HeraState::Retreat, p_.retreat_time);
    }
}

void HeraBrain::begin_dive(double t) {
    style = HoldStyle::Keshikomi;
    motion_t0_ = t;
    dive_end_ = t + rng_->exponential(p_.dive_time);
    extend_hold(p_.dive_hold_factor);
}

FishCommand HeraBrain::begin_hold(double psi, double facing) {
    double median = hold_median_override.value_or(hold_.T_hold_median);
    go(HeraState::Hold, rng_->lognormal(std::log(median), hold_.T_hold_logsigma));
    hold_base_ = duration_;
    hold_factor_ = 1.0;
    motion_t0_ = 0.0;
    // P(m) ∝ p0(m)·exp(k_a (a − ā) [上昇・潜行] + k_b [底釣りの上昇])
    double a = p_.motion_k_activity * (activity() - p_.activity_mean);
    double ell[4] = {0.0, a + (p_.bottom_fishing ? p_.motion_k_bottom : 0.0), a, 0.0}, w[4], sum = 0.0;
    double top = std::max(std::max(ell[0], ell[1]), std::max(ell[2], ell[3]));
    for (int i = 0; i < 4; ++i) sum += w[i] = p_.hold_motion_prior[i] * std::exp(ell[i] - top);
    for (double& x : w) x /= sum;
    style = HoldStyle(rng_->choice(w, 4));
    kizami_ = style == HoldStyle::Tsun && rng_->random() < p_.kizami_prob;
    if (kizami_) extend_hold(p_.kizami_hold_factor);
    if (style == HoldStyle::Keshikomi) begin_dive(0.0);
    rise_time_ = rng_->exponential(p_.kuiage_rise_time);
    spit_decided_at_.reset();
    nibble_target_.reset();
    swallowed_ = false;
    return move({}, limit_pitch(psi, facing, p_.max_pitch_feed));
}

FishCommand HeraBrain::decide(const FishObservation& obs, double dt) {
    turn_limit_ = kInf;
    FishCommand cmd = decide_raw(obs, dt);
    cmd.track = (state == HeraState::Approach || state == HeraState::Inspect || state == HeraState::Strike) && obs.target && !obs.holding;
    if (state == HeraState::Flee || p_.max_turn_rate <= 0.0) {
        psi_cmd_ = cmd.psi_des;
        return cmd;
    }
    if (!psi_cmd_) psi_cmd_ = obs.psi;
    double step = std::min(p_.max_turn_rate, turn_limit_) * dt;
    *psi_cmd_ += clampd(wrap(cmd.psi_des - *psi_cmd_), -step, step);
    cmd.psi_des = *psi_cmd_;
    return cmd;
}

FishCommand HeraBrain::decide_raw(const FishObservation& obs, double dt) {
    const BehaviorParams& p = p_;
    timer_ += dt;
    cooldown = std::max(0.0, cooldown - dt);
    const double psi = obs.psi, facing = std::cos(psi) >= 0.0 ? 1.0 : -1.0;
    const double level = limit_pitch(psi, facing, p.max_pitch_cruise);
    const V2 heading{std::cos(psi), std::sin(psi)};

    if (obs.hooked && state != HeraState::Flee) go(HeraState::Flee);

    if (state == HeraState::Flee) {
        double dive = std::atan2(std::sin(-p.max_pitch_flee), facing * std::cos(p.max_pitch_flee));
        return move(V2{std::cos(dive), std::sin(dive)} * 0.5, dive);
    }
    if (state == HeraState::Cruise) {
        V2 to_home = (obs.home - obs.pos) * 0.5, v{clampd(to_home.x, -0.03, 0.03), clampd(to_home.y, -0.03, 0.03)};
        if (obs.target && feeding_ && cooldown <= 0.0 &&
            obs.scent > p.scent_threshold * (1.0 + caution()) / std::max(activity(), 0.05))
            go(HeraState::Approach);
        return move(v, pitch_toward(v, facing, p.max_pitch_cruise));
    }
    if (!obs.target && !obs.holding) {
        go(HeraState::Cruise);
        return move({}, level);
    }

    const V2 bait = obs.target ? *obs.target : obs.mouth + heading * 1e-3;
    const V2 to_bait = bait - obs.mouth;
    const double dist = hyp(to_bait);
    const V2 dir_b = dist > 1e-9 ? to_bait / dist : heading;
    const double face = limit_pitch(std::atan2(dir_b.y, dir_b.x), facing, p.max_pitch_feed);
    const V2 e_face{std::cos(face), std::sin(face)};
    const V2 station = bait - e_face * p.inspect_distance;  // 口をここに置く

    switch (state) {
    case HeraState::Approach: {
        V2 err = station - obs.mouth, v = capped(err * 2.0, speed(p.approach_speed));
        if (hyp(err) < 0.01 && obs.target_offset < 0.01) go(HeraState::Inspect, inspect_time());
        return move(v, face);
    }
    case HeraState::Inspect: {
        if (obs.holding) return begin_hold(psi, facing);  // 小吸引でエサごと口に入った
        double sway = p.inspect_sway_amplitude * std::sin(2.0 * kPi / p.inspect_sway_period * timer_ + sway_phase_);
        V2 normal{-e_face.y, e_face.x}, target = station + normal * sway;
        bool strike_now = false;
        if (!nibble_target_ && !obs.suction_busy && p.nibble_rate > 0.0 && !(obs.groundbait && !obs.nibble_particle)) {
            if (rng_->random() < 1.0 - std::exp(-p.nibble_rate * activity() * dt)) {
                if (obs.groundbait) {
                    nibble_target_ = *obs.nibble_particle;
                } else {
                    double ang = rng_->uniform(-0.5 * kPi, 0.5 * kPi);
                    nibble_target_ = bait + (e_face * -std::cos(ang) + normal * std::sin(ang)) * p.nibble_reach;
                }
                nibble_timer_ = 0.0;
            }
        }
        if (nibble_target_) {
            nibble_timer_ += dt;
            target = *nibble_target_ - e_face * (0.5 * p.strike_distance);
            if (hyp(target - obs.mouth) < 0.003 || nibble_timer_ > 0.6) {
                strike_now = !obs.suction_busy;
                nibble_target_.reset();
            }
        }
        V2 v = capped((target - obs.mouth) * 4.0, speed(p.approach_speed));
        if (hyp(station - obs.mouth) > p.reapproach_distance && !obs.suction_busy && !nibble_target_) {
            go(HeraState::Approach);  // 狙いが離れた: 寄り直す
            return move(v, face);
        }
        // 誘い: エサがゆっくり動くと、品定めを切り上げて一拍おいて吸い込む
        if (obs.suction_busy) lure_ready_at_ = std::max(lure_ready_at_, obs.t + 0.5);
        if (p.lure_speed_min < obs.target_speed && obs.target_speed < p.spook_speed && obs.t >= lure_ready_at_) {
            lure_ready_at_ = obs.t + 1.0;
            if (rng_->random() < p.lure_response * activity()) duration_ = std::min(duration_, timer_ + p.lure_delay);
        }
        if (timer_ >= duration_ && !obs.suction_busy && !strike_now) {
            go(HeraState::Strike);
            strike_started = false;
            take_scale_ = rng_->random() < p.muzu_prob * (1.0 - activity()) ? p.muzu_scale : 1.0;  // ムズッ
            nibble_target_.reset();
        }
        FishCommand cmd = move(v, face);
        if (strike_now) {
            cmd.strike = true;
            cmd.strike_scale = p.nibble_intensity;
            cmd.strike_kind = StrikeKind::Nibble;
        }
        return cmd;
    }
    case HeraState::Strike: {
        V2 lateral = to_bait - e_face * dot(to_bait, e_face);
        FishCommand cmd = move(e_face * p.strike_speed + capped(lateral * 4.0, speed(p.approach_speed)), face);
        if (!strike_started) {
            if (std::hypot(dist, obs.target_offset) <= p.strike_distance || timer_ > 1.0) {
                cmd.strike = true;
                cmd.strike_scale = take_scale_;
                strike_started = true;
                timer_ = 0.0;
            }
            return cmd;
        }
        if (obs.holding) {
            if (!obs.suction_busy) return begin_hold(psi, facing);
            return move({}, limit_pitch(psi, facing, p.max_pitch_feed));
        }
        if (!obs.suction_busy && timer_ > 0.02) {
            short_retreat_ = true;
            go(HeraState::Retreat, 0.2);
        }
        return cmd;
    }
    case HeraState::Hold: {
        if (!obs.holding) {  // すっぽ抜けなどで口から外れた
            go(HeraState::Retreat, p.retreat_time);
            return move({}, level);
        }
        double hold_psi = limit_pitch(psi, facing, p.max_pitch_feed);
        if (style == HoldStyle::Keshikomi && timer_ >= dive_end_) style = HoldStyle::Tsun;
        double ramp = p.motion_ramp_time > 0.0 ? std::min((timer_ - motion_t0_) / p.motion_ramp_time, 1.0) : 1.0;
        FishCommand cmd = move({}, hold_psi);
        if (style == HoldStyle::Tsun && kizami_) {
            bool on = std::fmod(timer_ * p.kizami_rate, 1.0) < p.kizami_duty;
            cmd.v_des = {0.0, on ? -speed(p.kizami_speed) : 0.0};
        } else if (style == HoldStyle::Tsun) {
            cmd.v_des = {0.0, -speed(p.hold_down_speed)};
        } else if (style == HoldStyle::Back) {
            cmd.v_des = {-facing * speed(p.hold_back_speed) * ramp, 0.0};
        } else if (style == HoldStyle::Kuiage && timer_ < rise_time_) {
            cmd.v_des = {0.0, speed(p.hold_up_speed) * ramp};
        } else if (style == HoldStyle::Kuiage) {
            if (rng_->random() < p.p_rise_then_dive) begin_dive(timer_);
            else style = HoldStyle::Tsun;
        } else {  // 頭を下げて潜る。口の沈む速さが hold_dive_speed を超えないよう、回転と並進で分ける
            double vd = speed(p.hold_dive_speed) * ramp;
            cmd.psi_des = std::atan2(std::sin(-p.max_pitch_feed), facing * std::cos(p.max_pitch_feed));
            double arm = std::max(hyp(obs.mouth - obs.pos), 1e-3);
            turn_limit_ = 0.5 * vd / arm;
            double v_body = std::abs(wrap(cmd.psi_des - psi)) > 0.05 ? 0.5 * vd : vd;
            cmd.v_des = {std::cos(psi) * 0.3 * v_body, -v_body};
        }
        double sw = p.swallow_rate * (style == HoldStyle::Keshikomi ? p.dive_swallow_factor : 1.0);
        cmd.swallow = !swallowed_ && sw > 0.0 && rng_->random() < 1.0 - std::exp(-sw * activity() * dt);
        if (cmd.swallow) {
            swallowed_ = true;
            extend_hold(p.swallow_hold_factor);
        }
        if (!spit_decided_at_) {
            double rate = hold_.lambda_0 + hold_.beta_T * std::max(0.0, obs.held_tension - hold_.tension_detect);
            if (timer_ >= duration_ || (rate > 0.0 && rng_->random() < 1.0 - std::exp(-rate * dt))) spit_decided_at_ = timer_;
        } else if (timer_ - *spit_decided_at_ >= hold_.reaction_latency) {
            go(HeraState::Spit);
            cmd.swallow = false;
            cmd.spit = true;
        }
        return cmd;
    }
    case HeraState::Spit: {
        FishCommand cmd = move(dir_b * -p.retreat_speed, level);
        if (!obs.holding) {
            if (rng_->random() < p.regrasp_prob * activity()) {
                short_retreat_ = true;
                go(HeraState::Retreat, 0.25);
            } else {
                go(HeraState::Retreat, p.retreat_time);
            }
            return cmd;
        }
        if (timer_ >= p.spit_timeout) {  // 首を振って外す
            go(HeraState::Retreat, p.retreat_time);
            cmd.shake = true;
            return cmd;
        }
        cmd = move({}, limit_pitch(psi, facing, p.max_pitch_feed));
        cmd.spit = !obs.suction_busy;
        return cmd;
    }
    case HeraState::Retreat: {
        if (obs.holding) {
            go(HeraState::Spit);
            FishCommand cmd = move({}, level);
            cmd.spit = !obs.suction_busy;
            return cmd;
        }
        if (timer_ >= duration_) {
            if (short_retreat_) {
                short_retreat_ = false;
                go(HeraState::Inspect, 0.3 + inspect_time() * 0.3);
            } else {
                cooldown = p.cooldown_time;
                go(HeraState::Cruise);
            }
        }
        return move(dir_b * -p.retreat_speed, level);
    }
    default: break;
    }
    return move({}, level);
}

}  // namespace theawase
