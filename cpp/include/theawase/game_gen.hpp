// 自動生成（tools/gen_cpp_params.py）。直接書き換えない。元は src/theawase/game/config.py と session.py
#pragma once
#include <string>
#include <vector>

namespace theawase {

struct InputConfig {
    double sensitivity = 350.0;
    double rest_band = 14.0;
    double yaw_sensitivity = 350.0;
    double yaw_band = 14.0;
    bool show_overview = false;
    bool show_particles = false;
    double phone_gain = 0.7;
    double phone_band = 0.04;
    double phone_delay = 0.03;
    double phone_port = 8443;
};
template <class F> void visit(InputConfig& p, F&& f) {
    f("sensitivity", p.sensitivity, "-");
    f("rest_band", p.rest_band, "-");
    f("yaw_sensitivity", p.yaw_sensitivity, "-");
    f("yaw_band", p.yaw_band, "-");
    f("show_overview", p.show_overview, "-");
    f("show_particles", p.show_particles, "-");
    f("phone_gain", p.phone_gain, "-");
    f("phone_band", p.phone_band, "-");
    f("phone_delay", p.phone_delay, "-");
    f("phone_port", p.phone_port, "-");
}
struct SessionConfig {
    double trigger_rise = 0.06;
    double trigger_window = 0.35;
    double trigger_rate = 0.4;
    double eval_time = 0.8;
    double angle_min_offset = 0.0;
    double angle_max_offset = 1.0;
    double activity = 0.5;
    double yaw_limit = 0.8;
    double sweep_rest_tolerance = 0.02;
    double sweep_drop_tolerance = 0.03;
    double min_lift_ratio = 0.5;
    double activity_step = 0.1;
    double intake_time_min = 0.12;
    double intake_time_max = 0.3;
    double intake_time_step = 0.02;
    double hold_time_min = 0.25;
    double hold_time_max = 2.0;
    double hold_time_step = 0.25;
    double fish_count_max = 1;
    bool fish_size_varies = false;
};
template <class F> void visit(SessionConfig& p, F&& f) {
    f("trigger_rise", p.trigger_rise, "-");
    f("trigger_window", p.trigger_window, "-");
    f("trigger_rate", p.trigger_rate, "-");
    f("eval_time", p.eval_time, "-");
    f("angle_min_offset", p.angle_min_offset, "-");
    f("angle_max_offset", p.angle_max_offset, "-");
    f("activity", p.activity, "-");
    f("yaw_limit", p.yaw_limit, "-");
    f("sweep_rest_tolerance", p.sweep_rest_tolerance, "-");
    f("sweep_drop_tolerance", p.sweep_drop_tolerance, "-");
    f("min_lift_ratio", p.min_lift_ratio, "-");
    f("activity_step", p.activity_step, "-");
    f("intake_time_min", p.intake_time_min, "-");
    f("intake_time_max", p.intake_time_max, "-");
    f("intake_time_step", p.intake_time_step, "-");
    f("hold_time_min", p.hold_time_min, "-");
    f("hold_time_max", p.hold_time_max, "-");
    f("hold_time_step", p.hold_time_step, "-");
    f("fish_count_max", p.fish_count_max, "-");
    f("fish_size_varies", p.fish_size_varies, "-");
}
inline const std::vector<std::string>& game_positive() {
    static const std::vector<std::string> v{"activity_step", "angle_max_offset", "eval_time", "fish_count_max", "hold_time_max", "hold_time_min", "hold_time_step", "intake_time_max", "intake_time_min", "intake_time_step", "phone_gain", "phone_port", "sensitivity", "trigger_rise", "trigger_window"};
    return v;
}
inline const std::vector<std::string>& game_non_negative() {
    static const std::vector<std::string> v{"activity", "phone_band", "phone_delay", "rest_band", "sweep_drop_tolerance", "sweep_rest_tolerance", "trigger_rate", "yaw_band", "yaw_limit", "yaw_sensitivity"};
    return v;
}

}  // namespace theawase
