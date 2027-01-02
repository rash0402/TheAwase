// 自動生成（tools/gen_cpp_params.py）。直接書き換えない。元は src/theawase/core/params.py
#pragma once
#include <array>
#include <cstdint>
#include <optional>
#include <string>
#include <vector>

namespace theawase {

struct FloatSegment {
    std::string name = "part";
    double length = 0.01;
    double r_bottom = 0.001;
    double r_top = 0.001;
    double density = 500.0;
};
template <class F> void visit(FloatSegment& p, F&& f) {
    f("name", p.name, "-");
    f("length", p.length, "m");
    f("r_bottom", p.r_bottom, "m");
    f("r_top", p.r_top, "m");
    f("density", p.density, "kg/m^3");
}
struct EnvParams {
    double rho_w = 998.0;
    double nu_w = 1e-06;
    double g = 9.81;
    double surface_tension = 0.072;
    double water_temp = 18.0;
};
template <class F> void visit(EnvParams& p, F&& f) {
    f("rho_w", p.rho_w, "kg/m^3");
    f("nu_w", p.nu_w, "m^2/s");
    f("g", p.g, "m/s^2");
    f("surface_tension", p.surface_tension, "N/m");
    f("water_temp", p.water_temp, "degC");
}
struct FishParams {
    double length = 0.35;
    double mass = 0.8;
    double added_mass_coeff = 0.2;
    double frontal_area = 0.004;
    double drag_coeff = 0.1;
    double thrust_max = 2.0;
    double yaw_inertia = 0.004;
    double yaw_damping = 0.01;
    double torque_max = 0.05;
    double body_depth = 0.12;
    double body_width = 0.04;
    double mouth_offset = 0.175;
    double velocity_gain = 8.0;
    double heading_kp = 60.0;
    double heading_kd = 14.0;
    int64_t count = 1;
    double home_spread = 0.15;
    std::array<double, 2> home_offset{{0.5, -0.15}};
    double yaw_spread = 1.5707963267948966;
    double near_side_prob = 0.5;
    double turn_spread = 0.7853981633974483;
    double turn_rate = 1.0;
    double track_gain = 4.0;
};
template <class F> void visit(FishParams& p, F&& f) {
    f("length", p.length, "m");
    f("mass", p.mass, "kg");
    f("added_mass_coeff", p.added_mass_coeff, "-");
    f("frontal_area", p.frontal_area, "m^2");
    f("drag_coeff", p.drag_coeff, "-");
    f("thrust_max", p.thrust_max, "N");
    f("yaw_inertia", p.yaw_inertia, "kg m^2");
    f("yaw_damping", p.yaw_damping, "N m s");
    f("torque_max", p.torque_max, "N m");
    f("body_depth", p.body_depth, "m");
    f("body_width", p.body_width, "m");
    f("mouth_offset", p.mouth_offset, "m");
    f("velocity_gain", p.velocity_gain, "1/s");
    f("heading_kp", p.heading_kp, "1/s^2");
    f("heading_kd", p.heading_kd, "1/s");
    f("count", p.count, "-");
    f("home_spread", p.home_spread, "m");
    f("home_offset", p.home_offset, "m");
    f("yaw_spread", p.yaw_spread, "rad");
    f("near_side_prob", p.near_side_prob, "-");
    f("turn_spread", p.turn_spread, "rad");
    f("turn_rate", p.turn_rate, "rad/s");
    f("track_gain", p.track_gain, "1/s");
}
struct SizeParams {
    double length_median = 0.3;
    double length_logsigma = 0.15;
    double length_min = 0.2;
    double length_max = 0.45;
    double flow_exponent = 0.78;
    double gape_time_exponent = 0.31;
};
template <class F> void visit(SizeParams& p, F&& f) {
    f("length_median", p.length_median, "m");
    f("length_logsigma", p.length_logsigma, "-");
    f("length_min", p.length_min, "m");
    f("length_max", p.length_max, "m");
    f("flow_exponent", p.flow_exponent, "-");
    f("gape_time_exponent", p.gape_time_exponent, "-");
}
struct SuctionParams {
    double gape_rest = 0.005;
    double gape_max = 0.015;
    double t_peak_gape = 0.034;
    double flow_peak_ratio = 1.75;
    double U_max = 1.0;
    double alpha_gape = 2.0;
    double alpha_flow = 2.0;
    double kappa = 2.8;
    double xi_max = 2.0;
    double angular_exponent = 2.0;
    double duration = 0.17;
    double cavity_length = 0.03;
    double cavity_radius = 0.008;
    double protrusion_max = 0.006;
    double flow_sustain = 0.7;
    std::optional<double> mouth_width = std::nullopt;
    double close_time = 0.03;
    double window_start = 1.5;
    double cavity_wall_damping = 0.05;
};
template <class F> void visit(SuctionParams& p, F&& f) {
    f("gape_rest", p.gape_rest, "m");
    f("gape_max", p.gape_max, "m");
    f("t_peak_gape", p.t_peak_gape, "s");
    f("flow_peak_ratio", p.flow_peak_ratio, "-");
    f("U_max", p.U_max, "m/s");
    f("alpha_gape", p.alpha_gape, "-");
    f("alpha_flow", p.alpha_flow, "-");
    f("kappa", p.kappa, "-");
    f("xi_max", p.xi_max, "-");
    f("angular_exponent", p.angular_exponent, "-");
    f("duration", p.duration, "s");
    f("cavity_length", p.cavity_length, "m");
    f("cavity_radius", p.cavity_radius, "m");
    f("protrusion_max", p.protrusion_max, "m");
    f("flow_sustain", p.flow_sustain, "-");
    f("mouth_width", p.mouth_width, "m");
    f("close_time", p.close_time, "s");
    f("window_start", p.window_start, "-");
    f("cavity_wall_damping", p.cavity_wall_damping, "N s/m");
}
struct HoldParams {
    double gape_hold = 0.004;
    double T_hold_median = 0.5;
    double T_hold_logsigma = 0.5;
    double tension_detect = 0.02;
    double reaction_latency = 0.1;
    double lambda_0 = 0.0;
    double beta_T = 50.0;
};
template <class F> void visit(HoldParams& p, F&& f) {
    f("gape_hold", p.gape_hold, "m");
    f("T_hold_median", p.T_hold_median, "s");
    f("T_hold_logsigma", p.T_hold_logsigma, "-");
    f("tension_detect", p.tension_detect, "N");
    f("reaction_latency", p.reaction_latency, "s");
    f("lambda_0", p.lambda_0, "1/s");
    f("beta_T", p.beta_T, "1/(N s)");
}
struct ExpelParams {
    double U_exp = 0.5;
    double duration = 0.05;
};
template <class F> void visit(ExpelParams& p, F&& f) {
    f("U_exp", p.U_exp, "m/s");
    f("duration", p.duration, "s");
}
struct BaitParams {
    double diameter = 0.008;
    double density = 1020.0;
    double drag_coeff = 0.47;
    double added_mass_coeff = 0.5;
    double dissolve_rate = 0.01;
    bool use_re_dependent_drag = true;
    double dissolve_flow_ref = 0.05;
    double min_diameter = 0.0015;
    double hook_hold_force = 0.05;
    bool on_upper = true;
    bool on_lower = true;
};
template <class F> void visit(BaitParams& p, F&& f) {
    f("diameter", p.diameter, "m");
    f("density", p.density, "kg/m^3");
    f("drag_coeff", p.drag_coeff, "-");
    f("added_mass_coeff", p.added_mass_coeff, "-");
    f("dissolve_rate", p.dissolve_rate, "1/s");
    f("use_re_dependent_drag", p.use_re_dependent_drag, "-");
    f("dissolve_flow_ref", p.dissolve_flow_ref, "m/s");
    f("min_diameter", p.min_diameter, "m");
    f("hook_hold_force", p.hook_hold_force, "N");
    f("on_upper", p.on_upper, "-");
    f("on_lower", p.on_lower, "-");
}
struct HookParams {
    double mass = 3e-05;
    double shank_length = 0.008;
    double gap = 0.004;
    double wire_diameter = 0.0005;
    double point_angle = 0.0;
    double seat_depth = 0.002;
    bool barbless = true;
    double mu_point = 0.5;
    double point_length = 0.002;
    double density = 7850.0;
};
template <class F> void visit(HookParams& p, F&& f) {
    f("mass", p.mass, "kg");
    f("shank_length", p.shank_length, "m");
    f("gap", p.gap, "m");
    f("wire_diameter", p.wire_diameter, "m");
    f("point_angle", p.point_angle, "rad");
    f("seat_depth", p.seat_depth, "m");
    f("barbless", p.barbless, "-");
    f("mu_point", p.mu_point, "-");
    f("point_length", p.point_length, "m");
    f("density", p.density, "kg/m^3");
}
struct TissueParams {
    double f_rupture_0 = 0.8;
    double f_rupture_inf = 0.4;
    double v_sat = 0.05;
    double tau_s = 0.5;
    double k_static_1 = 26.0;
    double k_static_2 = 10000.0;
    double k_dynamic = 46.0;
    double cutting_force = 0.2;
    double friction_per_depth = 50.0;
    double shallow_timeout = 0.1;
    double lip_radius = 0.002;
};
template <class F> void visit(TissueParams& p, F&& f) {
    f("f_rupture_0", p.f_rupture_0, "N");
    f("f_rupture_inf", p.f_rupture_inf, "N");
    f("v_sat", p.v_sat, "m/s");
    f("tau_s", p.tau_s, "s");
    f("k_static_1", p.k_static_1, "N/m");
    f("k_static_2", p.k_static_2, "N/m^2");
    f("k_dynamic", p.k_dynamic, "N/m");
    f("cutting_force", p.cutting_force, "N");
    f("friction_per_depth", p.friction_per_depth, "N/m");
    f("shallow_timeout", p.shallow_timeout, "s");
    f("lip_radius", p.lip_radius, "m");
}
struct LineParams {
    double E = 2500000000.0;
    double main_diameter = 0.000165;
    double tippet_diameter = 0.000117;
    double tippet_length = 0.45;
    double tippet_break = 6.0;
    double damping_ratio = 0.05;
    double normal_drag_coeff = 1.2;
    std::optional<double> sinker_mass = std::nullopt;
    double tippet_upper_length = 0.35;
    double main_break = 19.6;
    double air_length = 2.6;
    double float_to_sinker = 0.8;
    double initial_slack_ratio = 0.97;
    std::string main_line_model = "sinking";
    double main_density = 1140.0;
    int64_t main_links = 16;
    double main_tangent_drag_coeff = 0.02;
    double main_cd_coeff = 4.4123;
    double main_cd_exponent = -0.2027;
    bool main_cd_white_floor = true;
    bool tether_cd_re = true;
    double main_added_mass_coeff = 1.0;
    double main_sink_depth = 0.2;
    double main_sink_span = 0.5;
    double main_entry_span = 0.15;
    bool tether_water_flow = true;
    double sinker_density = 11340.0;
    double sinker_drag_shape_factor = 1.5;
    double sinker_added_mass_coeff = 0.5;
};
template <class F> void visit(LineParams& p, F&& f) {
    f("E", p.E, "Pa");
    f("main_diameter", p.main_diameter, "m");
    f("tippet_diameter", p.tippet_diameter, "m");
    f("tippet_length", p.tippet_length, "m");
    f("tippet_break", p.tippet_break, "N");
    f("damping_ratio", p.damping_ratio, "-");
    f("normal_drag_coeff", p.normal_drag_coeff, "-");
    f("sinker_mass", p.sinker_mass, "kg");
    f("tippet_upper_length", p.tippet_upper_length, "m");
    f("main_break", p.main_break, "N");
    f("air_length", p.air_length, "m");
    f("float_to_sinker", p.float_to_sinker, "m");
    f("initial_slack_ratio", p.initial_slack_ratio, "-");
    f("main_line_model", p.main_line_model, "-");
    f("main_density", p.main_density, "kg/m^3");
    f("main_links", p.main_links, "-");
    f("main_tangent_drag_coeff", p.main_tangent_drag_coeff, "-");
    f("main_cd_coeff", p.main_cd_coeff, "-");
    f("main_cd_exponent", p.main_cd_exponent, "-");
    f("main_cd_white_floor", p.main_cd_white_floor, "-");
    f("tether_cd_re", p.tether_cd_re, "-");
    f("main_added_mass_coeff", p.main_added_mass_coeff, "-");
    f("main_sink_depth", p.main_sink_depth, "m");
    f("main_sink_span", p.main_sink_span, "-");
    f("main_entry_span", p.main_entry_span, "-");
    f("tether_water_flow", p.tether_water_flow, "-");
    f("sinker_density", p.sinker_density, "kg/m^3");
    f("sinker_drag_shape_factor", p.sinker_drag_shape_factor, "-");
    f("sinker_added_mass_coeff", p.sinker_added_mass_coeff, "-");
}
struct RodParams {
    double length = 3.6;
    double tip_mass_eq = 0.02;
    double f1 = 3.0;
    double zeta = 0.05;
    double prbm_gamma = 0.85;
    std::array<double, 2> pivot{{0.0, 0.5}};
    double angle = -0.167;
    double tip_diameter = 0.001;
    int64_t water_drag_points = 8;
};
template <class F> void visit(RodParams& p, F&& f) {
    f("length", p.length, "m");
    f("tip_mass_eq", p.tip_mass_eq, "kg");
    f("f1", p.f1, "Hz");
    f("zeta", p.zeta, "-");
    f("prbm_gamma", p.prbm_gamma, "-");
    f("pivot", p.pivot, "m");
    f("angle", p.angle, "rad");
    f("tip_diameter", p.tip_diameter, "m");
    f("water_drag_points", p.water_drag_points, "-");
}
struct FloatParams {
    std::vector<FloatSegment> segments{FloatSegment{"foot", 0.06, 0.0005, 0.0005, 1600.0}, FloatSegment{"body_lower", 0.03, 0.0008, 0.0031, 200.0}, FloatSegment{"body_mid", 0.03, 0.0031, 0.0031, 200.0}, FloatSegment{"body_upper", 0.03, 0.0031, 0.0004, 200.0}, FloatSegment{"top", 0.15, 0.0004, 0.0003, 900.0}};
    std::string top_segment = "top";
    double mark_spacing = 0.01;
    double slice_length = 0.004;
    double exposure_marks_unbaited = 10.0;
    double added_mass_coeff_normal = 1.0;
    double added_mass_ratio_axial = 0.015;
    double end_drag_coeff = 0.3;
    double side_damping_per_area = 2.35;
    double contact_angle = 1.5708;
    double contact_line_friction = 0.0008;
    double meniscus_hysteresis = 0.0;
    double main_line_attach = 0.055;
};
template <class F> void visit(FloatParams& p, F&& f) {
    f("segments", p.segments, "-");
    f("top_segment", p.top_segment, "-");
    f("mark_spacing", p.mark_spacing, "m");
    f("slice_length", p.slice_length, "m");
    f("exposure_marks_unbaited", p.exposure_marks_unbaited, "-");
    f("added_mass_coeff_normal", p.added_mass_coeff_normal, "-");
    f("added_mass_ratio_axial", p.added_mass_ratio_axial, "-");
    f("end_drag_coeff", p.end_drag_coeff, "-");
    f("side_damping_per_area", p.side_damping_per_area, "N s/m^3");
    f("contact_angle", p.contact_angle, "rad");
    f("contact_line_friction", p.contact_line_friction, "Pa s");
    f("meniscus_hysteresis", p.meniscus_hysteresis, "-");
    f("main_line_attach", p.main_line_attach, "m");
}
struct BehaviorParams {
    double hunger = 0.6;
    double caution = 0.4;
    double scent_threshold = 0.0002;
    double reapproach_distance = 0.06;
    double approach_speed = 0.08;
    double inspect_distance = 0.035;
    double inspect_time_mean = 1.5;
    double inspect_sway_amplitude = 0.008;
    double inspect_sway_period = 1.6;
    double strike_distance = 0.008;
    double strike_speed = 0.05;
    std::array<double, 4> hold_motion_prior{{0.55, 0.2, 0.15, 0.1}};
    double motion_k_activity = 2.0;
    double motion_k_bottom = 1.0;
    double activity_mean = 0.5;
    bool bottom_fishing = false;
    double hold_back_speed = 0.03;
    double hold_down_speed = 0.03;
    double hold_up_speed = 0.04;
    double hold_dive_speed = 0.15;
    double retreat_speed = 0.1;
    double retreat_time = 0.5;
    double cooldown_time = 2.0;
    double max_pitch_cruise = 0.25;
    double max_pitch_feed = 0.5;
    double max_pitch_flee = 0.7;
    double kuiage_rise_time = 0.35;
    double p_rise_then_dive = 0.5;
    double spit_timeout = 0.5;
    double activity_q10 = 2.0;
    double activity_temp_ref = 20.0;
    double feeding_temp_min = 4.0;
    double nibble_rate = 1.2;
    double nibble_intensity = 0.5;
    double nibble_reach = 0.01;
    double swallow_rate = 0.4;
    double dive_hold_factor = 2.5;
    double dive_swallow_factor = 4.0;
    double dive_time = 1.0;
    double motion_ramp_time = 0.25;
    double swallow_hold_factor = 3.0;
    double regrasp_prob = 0.6;
    double angler_blame_time = 1.0;
    double miss_caution_gain = 0.15;
    double miss_rise = 0.05;
    double spook_speed = 0.3;
    double spook_radius = 0.15;
    double mood_recovery = 0.3;
    double max_turn_rate = 1.0;
    double lure_speed_min = 0.01;
    double lure_response = 0.7;
    double lure_delay = 0.4;
    double muzu_prob = 1.0;
    double muzu_scale = 0.65;
    double kizami_prob = 0.4;
    double kizami_rate = 1.7;
    double kizami_duty = 0.4;
    double kizami_speed = 0.05;
    double kizami_hold_factor = 3.0;
};
template <class F> void visit(BehaviorParams& p, F&& f) {
    f("hunger", p.hunger, "-");
    f("caution", p.caution, "-");
    f("scent_threshold", p.scent_threshold, "kg/m^3");
    f("reapproach_distance", p.reapproach_distance, "m");
    f("approach_speed", p.approach_speed, "m/s");
    f("inspect_distance", p.inspect_distance, "m");
    f("inspect_time_mean", p.inspect_time_mean, "s");
    f("inspect_sway_amplitude", p.inspect_sway_amplitude, "m");
    f("inspect_sway_period", p.inspect_sway_period, "s");
    f("strike_distance", p.strike_distance, "m");
    f("strike_speed", p.strike_speed, "m/s");
    f("hold_motion_prior", p.hold_motion_prior, "-");
    f("motion_k_activity", p.motion_k_activity, "-");
    f("motion_k_bottom", p.motion_k_bottom, "-");
    f("activity_mean", p.activity_mean, "-");
    f("bottom_fishing", p.bottom_fishing, "-");
    f("hold_back_speed", p.hold_back_speed, "m/s");
    f("hold_down_speed", p.hold_down_speed, "m/s");
    f("hold_up_speed", p.hold_up_speed, "m/s");
    f("hold_dive_speed", p.hold_dive_speed, "m/s");
    f("retreat_speed", p.retreat_speed, "m/s");
    f("retreat_time", p.retreat_time, "s");
    f("cooldown_time", p.cooldown_time, "s");
    f("max_pitch_cruise", p.max_pitch_cruise, "rad");
    f("max_pitch_feed", p.max_pitch_feed, "rad");
    f("max_pitch_flee", p.max_pitch_flee, "rad");
    f("kuiage_rise_time", p.kuiage_rise_time, "s");
    f("p_rise_then_dive", p.p_rise_then_dive, "-");
    f("spit_timeout", p.spit_timeout, "s");
    f("activity_q10", p.activity_q10, "-");
    f("activity_temp_ref", p.activity_temp_ref, "degC");
    f("feeding_temp_min", p.feeding_temp_min, "degC");
    f("nibble_rate", p.nibble_rate, "1/s");
    f("nibble_intensity", p.nibble_intensity, "-");
    f("nibble_reach", p.nibble_reach, "m");
    f("swallow_rate", p.swallow_rate, "1/s");
    f("dive_hold_factor", p.dive_hold_factor, "-");
    f("dive_swallow_factor", p.dive_swallow_factor, "-");
    f("dive_time", p.dive_time, "s");
    f("motion_ramp_time", p.motion_ramp_time, "s");
    f("swallow_hold_factor", p.swallow_hold_factor, "-");
    f("regrasp_prob", p.regrasp_prob, "-");
    f("angler_blame_time", p.angler_blame_time, "s");
    f("miss_caution_gain", p.miss_caution_gain, "-");
    f("miss_rise", p.miss_rise, "m");
    f("spook_speed", p.spook_speed, "m/s");
    f("spook_radius", p.spook_radius, "m");
    f("mood_recovery", p.mood_recovery, "-");
    f("max_turn_rate", p.max_turn_rate, "rad/s");
    f("lure_speed_min", p.lure_speed_min, "m/s");
    f("lure_response", p.lure_response, "-");
    f("lure_delay", p.lure_delay, "s");
    f("muzu_prob", p.muzu_prob, "-");
    f("muzu_scale", p.muzu_scale, "-");
    f("kizami_prob", p.kizami_prob, "-");
    f("kizami_rate", p.kizami_rate, "1/s");
    f("kizami_duty", p.kizami_duty, "-");
    f("kizami_speed", p.kizami_speed, "m/s");
    f("kizami_hold_factor", p.kizami_hold_factor, "-");
}
struct ScentParams {
    double diffusivity = 0.0002;
    double decay_length = 0.6;
};
template <class F> void visit(ScentParams& p, F&& f) {
    f("diffusivity", p.diffusivity, "m^2/s");
    f("decay_length", p.decay_length, "m");
}
struct GroundbaitParams {
    bool enabled = true;
    bool on_upper = true;
    double upper_dissolve_factor = 3.0;
    double lower_dissolve_factor = 0.2;
    double release_fraction = 0.9;
    double parcel_volume = 1.5e-09;
    int64_t max_parcels = 400;
    double density = 1100.0;
    double diameter_median = 0.0004;
    double diameter_log_sigma = 0.6;
    double diameter_min = 0.0001;
    double diameter_max = 0.002;
    double fc_c1 = 18.0;
    double fc_c2 = 1.0;
    double eddy_diffusivity = 1e-05;
    double dissolve_rate = 0.05;
    double soluble_fraction = 0.7;
    double remaining_min = 0.05;
    double max_fall = 1.0;
    double update_interval = 0.005;
    double flow_radius = 0.15;
    double nibble_search = 0.03;
};
template <class F> void visit(GroundbaitParams& p, F&& f) {
    f("enabled", p.enabled, "-");
    f("on_upper", p.on_upper, "-");
    f("upper_dissolve_factor", p.upper_dissolve_factor, "-");
    f("lower_dissolve_factor", p.lower_dissolve_factor, "-");
    f("release_fraction", p.release_fraction, "-");
    f("parcel_volume", p.parcel_volume, "m^3");
    f("max_parcels", p.max_parcels, "-");
    f("density", p.density, "kg/m^3");
    f("diameter_median", p.diameter_median, "m");
    f("diameter_log_sigma", p.diameter_log_sigma, "-");
    f("diameter_min", p.diameter_min, "m");
    f("diameter_max", p.diameter_max, "m");
    f("fc_c1", p.fc_c1, "-");
    f("fc_c2", p.fc_c2, "-");
    f("eddy_diffusivity", p.eddy_diffusivity, "m^2/s");
    f("dissolve_rate", p.dissolve_rate, "1/s");
    f("soluble_fraction", p.soluble_fraction, "-");
    f("remaining_min", p.remaining_min, "-");
    f("max_fall", p.max_fall, "m");
    f("update_interval", p.update_interval, "s");
    f("flow_radius", p.flow_radius, "m");
    f("nibble_search", p.nibble_search, "m");
}
struct WakeParams {
    bool enabled = true;
    double strouhal = 0.3;
    double tail_amplitude_ratio = 0.2;
    double min_beat_frequency = 0.5;
    double max_beat_frequency = 4.0;
    double ring_radius_ratio = 0.3;
    double core_ratio = 0.2;
    double decay_time = 5.0;
    double drop_fraction = 0.02;
    double min_impulse = 1e-06;
    int64_t max_rings = 60;
    double vent_volume = 6e-06;
    double vent_frequency = 0.363;
    double gill_offset_ratio = 0.2;
    double vent_core = 0.005;
};
template <class F> void visit(WakeParams& p, F&& f) {
    f("enabled", p.enabled, "-");
    f("strouhal", p.strouhal, "-");
    f("tail_amplitude_ratio", p.tail_amplitude_ratio, "-");
    f("min_beat_frequency", p.min_beat_frequency, "Hz");
    f("max_beat_frequency", p.max_beat_frequency, "Hz");
    f("ring_radius_ratio", p.ring_radius_ratio, "-");
    f("core_ratio", p.core_ratio, "-");
    f("decay_time", p.decay_time, "s");
    f("drop_fraction", p.drop_fraction, "-");
    f("min_impulse", p.min_impulse, "N s");
    f("max_rings", p.max_rings, "-");
    f("vent_volume", p.vent_volume, "m^3");
    f("vent_frequency", p.vent_frequency, "Hz");
    f("gill_offset_ratio", p.gill_offset_ratio, "-");
    f("vent_core", p.vent_core, "m");
}
struct ContactParams {
    bool enabled = true;
    double hull_scale = 1.0;
    double zeta_point = 0.35;
    double front_alarm_prob = 0.5;
    double release_grace = 0.5;
    double side_normal_cos = 0.2;
    double fish_stiffness = 30.0;
};
template <class F> void visit(ContactParams& p, F&& f) {
    f("enabled", p.enabled, "-");
    f("hull_scale", p.hull_scale, "-");
    f("zeta_point", p.zeta_point, "-");
    f("front_alarm_prob", p.front_alarm_prob, "-");
    f("release_grace", p.release_grace, "s");
    f("side_normal_cos", p.side_normal_cos, "-");
    f("fish_stiffness", p.fish_stiffness, "N/m");
}
struct ThroatParams {
    bool enabled = true;
    double slit_height = 0.002;
    double slit_width = 0.008;
    double edge_radius = 0.001;
    double swallow_depth = 0.006;
    double transport_speed = 0.1;
};
template <class F> void visit(ThroatParams& p, F&& f) {
    f("enabled", p.enabled, "-");
    f("slit_height", p.slit_height, "m");
    f("slit_width", p.slit_width, "m");
    f("edge_radius", p.edge_radius, "m");
    f("swallow_depth", p.swallow_depth, "m");
    f("transport_speed", p.transport_speed, "m/s");
}
struct SimParams {
    double dt_phys = 0.001;
    double dt_strike = 0.0001;
    double max_omega_dt = 1.0;
    double max_frame_time = 0.0333;
    double max_acceleration = 5000.0;
    double max_angular_acceleration = 50000.0;
    int64_t seed = 0;
};
template <class F> void visit(SimParams& p, F&& f) {
    f("dt_phys", p.dt_phys, "s");
    f("dt_strike", p.dt_strike, "s");
    f("max_omega_dt", p.max_omega_dt, "-");
    f("max_frame_time", p.max_frame_time, "s");
    f("max_acceleration", p.max_acceleration, "m/s^2");
    f("max_angular_acceleration", p.max_angular_acceleration, "rad/s^2");
    f("seed", p.seed, "-");
}
struct CoreParams {
    EnvParams env;
    FishParams fish;
    SizeParams size;
    SuctionParams suction;
    HoldParams hold;
    ExpelParams expel;
    BaitParams bait;
    HookParams hook;
    TissueParams tissue;
    LineParams line;
    RodParams rod;
    FloatParams float_;
    BehaviorParams behavior;
    ScentParams scent;
    GroundbaitParams groundbait;
    WakeParams wake;
    ContactParams contact;
    ThroatParams throat;
    SimParams sim;
};
template <class F> void visit_groups(CoreParams& p, F&& f) {
    f("env", p.env);
    f("fish", p.fish);
    f("size", p.size);
    f("suction", p.suction);
    f("hold", p.hold);
    f("expel", p.expel);
    f("bait", p.bait);
    f("hook", p.hook);
    f("tissue", p.tissue);
    f("line", p.line);
    f("rod", p.rod);
    f("float", p.float_);
    f("behavior", p.behavior);
    f("scent", p.scent);
    f("groundbait", p.groundbait);
    f("wake", p.wake);
    f("contact", p.contact);
    f("throat", p.throat);
    f("sim", p.sim);
}
inline const std::vector<std::string>& positive_params() {
    static const std::vector<std::string> v{"bait.density", "bait.diameter", "bait.dissolve_flow_ref", "env.g", "env.nu_w", "env.rho_w", "expel.duration", "fish.body_depth", "fish.body_width", "fish.count", "fish.frontal_area", "fish.length", "fish.mass", "fish.mouth_offset", "fish.yaw_inertia", "float.mark_spacing", "groundbait.density", "groundbait.diameter_median", "groundbait.max_parcels", "groundbait.parcel_volume", "groundbait.update_interval", "hold.T_hold_median", "hold.gape_hold", "hook.density", "hook.gap", "hook.mass", "hook.seat_depth", "hook.shank_length", "hook.wire_diameter", "line.E", "line.air_length", "line.float_to_sinker", "line.main_break", "line.main_density", "line.main_diameter", "line.main_links", "line.sinker_density", "line.sinker_mass", "line.tippet_break", "line.tippet_diameter", "line.tippet_length", "line.tippet_upper_length", "rod.f1", "rod.length", "rod.prbm_gamma", "rod.tip_mass_eq", "scent.decay_length", "scent.diffusivity", "sim.dt_phys", "sim.dt_strike", "sim.max_acceleration", "sim.max_angular_acceleration", "sim.max_frame_time", "sim.max_omega_dt", "size.length_max", "size.length_median", "size.length_min", "suction.cavity_length", "suction.cavity_radius", "suction.close_time", "suction.duration", "suction.flow_peak_ratio", "suction.gape_max", "suction.gape_rest", "suction.mouth_width", "suction.t_peak_gape", "tissue.lip_radius", "tissue.tau_s", "tissue.v_sat"};
    return v;
}

}  // namespace theawase
