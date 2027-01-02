// ヘラブナの行動層。考え方・出典・状態遷移は src/theawase/core/fish/behavior.py。
// 乱数を引く順番も Python 版と同じにしてある（同じ種で同じ行動になる）。
#pragma once
#include <limits>
#include <optional>

#include "params_gen.hpp"
#include "rng.hpp"
#include "vec.hpp"

namespace theawase {

enum class StrikeKind { Take, Nibble };

struct FishCommand {
    V2 v_des;
    double psi_des = 0;
    bool strike = false, spit = false, shake = false, track = false, swallow = false;
    double strike_scale = 1.0;
    StrikeKind strike_kind = StrikeKind::Take;
};

struct FishObservation {
    double t = 0;
    V2 pos;
    double psi = 0;
    V2 mouth;
    std::optional<V2> target;
    double scent = 0;
    bool holding = false;
    double held_tension = 0;
    bool suction_busy = false, hooked = false;
    V2 home;
    double target_offset = 0, target_speed = 0;
    bool groundbait = false;
    std::optional<V2> nibble_particle;
};

enum class HeraState { Cruise, Approach, Inspect, Strike, Hold, Spit, Retreat, Flee };
enum class HoldStyle { Tsun, Kuiage, Keshikomi, Back };

class HeraBrain {
  public:
    HeraBrain() = default;
    HeraBrain(const BehaviorParams& p, const HoldParams& hold, Rng* rng, double water_temp, double caution_extra);

    HeraState state = HeraState::Cruise;
    HoldStyle style = HoldStyle::Tsun;
    double cooldown = 0, caution_extra = 0;
    int alarms = 0;
    bool strike_started = false;
    std::optional<double> activity_override, hold_median_override;

    FishCommand decide(const FishObservation& obs, double dt);
    void alarm();
    void startle();
    /// 検証用に状態を強制する
    void force_state(HeraState s, double duration = 0.0) {
        go(s, duration);
        psi_cmd_.reset();
    }

  private:
    FishCommand decide_raw(const FishObservation& obs, double dt);
    FishCommand begin_hold(double psi, double facing);
    void begin_dive(double t);
    void extend_hold(double factor) {
        hold_factor_ = std::max(hold_factor_, factor);
        duration_ = hold_base_ * hold_factor_;
    }
    void go(HeraState s, double duration = 0.0) {
        state = s;
        timer_ = 0.0;
        duration_ = duration;
    }
    double caution() const { return std::min(p_.caution + caution_extra, 1.0); }
    double activity() const { return clampd(activity_override ? *activity_override : p_.hunger * temp_factor_, 0.0, 1.0); }
    double speed(double v) const { return v * clampd(temp_factor_, 0.3, 1.5); }
    double inspect_time() {
        return rng_->exponential(p_.inspect_time_mean * (1.0 + 2.0 * caution()) / std::max(activity(), 0.05)) + 0.2;
    }

    BehaviorParams p_;
    HoldParams hold_;
    Rng* rng_ = nullptr;
    double temp_factor_ = 1, timer_ = 0, duration_ = 0, nibble_timer_ = 0, lure_ready_at_ = -1, rise_time_ = 0,
           dive_end_ = std::numeric_limits<double>::infinity(), motion_t0_ = 0, hold_base_ = 0, hold_factor_ = 1,
           turn_limit_ = std::numeric_limits<double>::infinity(), sway_phase_ = 0, take_scale_ = 1;
    bool feeding_ = true, short_retreat_ = false, swallowed_ = false, kizami_ = false;
    std::optional<V2> nibble_target_;
    std::optional<double> psi_cmd_, spit_decided_at_;
};

}  // namespace theawase
