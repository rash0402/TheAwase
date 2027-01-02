#include "theawase_c.h"

#include <cstdio>
#include <cstring>
#include <memory>
#include <stdexcept>

#include "theawase/handrod.hpp"
#include "theawase/session.hpp"

using namespace theawase;

struct TAGame {
    GameConfig cfg;
    std::unique_ptr<GameSession> s;
    MotionRod motion;
    FingerRod finger;
    bool use_motion = true, has_attitude = false, touching = false;
    V3 right, up, toward;
    double tx = 0, ty = 0;
    std::string details;
    int felt = 0;  // この合わせで、もう返した手応え
};

namespace {
const std::string kEmpty;
bool armed(const TAGame* g) { return g->use_motion ? g->motion.armed() : true; }
int feel(const std::string& kind) {
    if (kind == "hooked") return TA_EVENT_CATCH;
    if (kind == "slipped" || kind == "shallow") return TA_EVENT_SLIP;
    if (kind == "tippet_break" || kind == "line_break") return TA_EVENT_SNAP;
    return kind == "foul" || kind == "self_hooked" ? TA_EVENT_HEAVY : 0;
}
const RoundResult* result(const TAGame* g) { return g->s->result() ? &*g->s->result() : nullptr; }
}  // namespace

TAGame* ta_create(const char* physics, const char* physics_override, const char* game, const char* game_override, int64_t seed, char* error,
                  size_t error_size) {
    try {
        CoreParams p = load_params_json(physics);
        if (physics_override) p = load_params_json(physics_override, p);
        auto g = std::make_unique<TAGame>();
        g->cfg = load_game_json(game);
        if (game_override) g->cfg = load_game_json(game_override, g->cfg);
        const InputConfig& in = g->cfg.input;
        g->motion = MotionRod(in.phone_gain, in.phone_band);
        g->finger = FingerRod(in.sensitivity, in.rest_band, in.yaw_sensitivity, in.yaw_band);
        g->s = std::make_unique<GameSession>(p, g->cfg.session, seed);
        return g.release();
    } catch (const std::exception& e) {
        if (error && error_size) std::snprintf(error, error_size, "%s", e.what());
        return nullptr;
    }
}
void ta_destroy(TAGame* g) { delete g; }

void ta_use_motion(TAGame* g, bool on) {
    g->use_motion = on;
    g->motion.request_arm(true);
    g->finger.reset();
}
void ta_attitude(TAGame* g, const double r[3], const double u[3], const double t[3]) {
    g->right = {r[0], r[1], r[2]};
    g->up = {u[0], u[1], u[2]};
    g->toward = {t[0], t[1], t[2]};
    g->has_attitude = true;
}
void ta_touch(TAGame* g, bool touching, double x, double y) {
    g->touching = touching;
    g->tx = x;
    g->ty = y;
}
void ta_rearm(TAGame* g) { g->motion.request_arm(true); }

int ta_update(TAGame* g, double dt) {
    GameSession& s = *g->s;
    const bool was_armed = armed(g);
    const Phase before = s.phase();
    RodInput in;
    if (g->use_motion) {
        if (g->has_attitude) g->motion.update(dt, g->right, g->up, g->toward);
        in = g->motion.input();
    } else {
        g->finger.update(dt, g->touching, g->tx, g->ty);
        in = g->finger.input();
    }
    s.update(dt, s.rest_angle() + in.lift, in.yaw);
    int ev = 0, now = 0;
    if (before == Phase::Fishing) g->felt = 0;
    if (!was_armed && armed(g)) ev |= TA_EVENT_ARMED;
    if (before == Phase::Fishing && s.phase() != Phase::Fishing && (s.phase() == Phase::Awase || result(g)->struck)) ev |= TA_EVENT_STRIKE;
    if (before != Phase::Result && s.phase() == Phase::Result) {
        ev |= TA_EVENT_RESULT;
        g->details.clear();
        for (const auto& d : result(g)->details) g->details += (g->details.empty() ? "" : "\n") + d;
    }
    if (s.phase() == Phase::Awase) {
        for (const auto& e : s.world().events)
            if (e.t >= *s.awase_time() && (e.kind == EventKind::Slipped || e.kind == EventKind::Shallow || e.kind == EventKind::Foul))
                now |= feel(event_name(e.kind));
    } else if (ev & TA_EVENT_RESULT) {
        now = feel(result(g)->kind);
    }
    now &= ~g->felt;
    g->felt |= now;
    return ev | now;
}
void ta_recast(TAGame* g) {
    g->s->recast();
    g->details.clear();
    g->motion.request_arm(false);
    g->finger.reset();
}

TAView ta_view(const TAGame* g) {
    const GameSession& s = *g->s;
    const Snap& n = s.snap();
    TAView v{};
    v.t = n.t;
    v.top_x = n.top.z;  // 釣り人の目から見る（沖と手前は奥行きなので、左右には出ない）
    v.top_y = n.top.y;
    v.bottom_x = n.bottom.z;
    v.bottom_y = n.bottom.y;
    v.marks = n.marks;
    v.rod_lift = s.rod_lift();
    v.rod_yaw = s.rod_yaw();
    v.phase = s.phase() == Phase::Result ? TA_RESULT : s.phase() == Phase::Awase ? TA_AWASE : armed(g) ? TA_FISHING : TA_ARMING;
    if (v.phase == TA_ARMING) v.hint = g->motion.hint() == MotionRod::Hint::LowerHand ? TA_HINT_LOWER_HAND : TA_HINT_HOLD_STILL;
    v.bait_gone = !s.world().baits[0].has_bait() && !s.world().baits[1].has_bait();
    v.landed = s.landed();
    v.hits = s.hits();
    v.strikes = s.attempts();
    if (const Fish* f = s.caught()) {
        v.fish_length = f->params->fish.length;
        v.fish_mass = f->params->fish.mass;
    }
    return v;
}
int ta_segments(const TAGame* g, TASegment* out, int cap) {
    const FloatParams& f = g->s->world().params.float_;
    int n = 0;
    for (const auto& q : f.segments) {
        if (n < cap) out[n] = {q.length, q.r_bottom, q.r_top, q.name == f.top_segment};
        ++n;
    }
    return n;
}
double ta_mark_spacing(const TAGame* g) { return g->s->world().params.float_.mark_spacing; }

const char* ta_result_kind(const TAGame* g) { return (result(g) ? result(g)->kind : kEmpty).c_str(); }
const char* ta_result_title(const TAGame* g) { return (result(g) ? result(g)->title : kEmpty).c_str(); }
const char* ta_result_subtitle(const TAGame* g) { return (result(g) ? result(g)->subtitle : kEmpty).c_str(); }
const char* ta_result_details(const TAGame* g) { return g->details.c_str(); }
double ta_result_yaw(const TAGame* g) { return result(g) ? result(g)->yaw : 0.0; }

size_t ta_replay(const TAGame* g, uint8_t* out, size_t cap) {
    std::vector<uint8_t> b = g->s->replay();
    if (out && cap >= b.size() && !b.empty()) std::memcpy(out, b.data(), b.size());
    return b.size();
}

TASetting ta_setting(const TAGame* g, TAKnob k) {
    const SessionConfig& c = g->cfg.session;
    const GameSession& s = *g->s;
    if (k == TA_ACTIVITY) return {s.activity(), 0.0, 1.0, c.activity_step};
    // 物理パラメータの値がバーの範囲の外なら、その値まで広げてある
    if (k == TA_INTAKE) return {s.intake_time(), std::min(c.intake_time_min, s.intake_time()), std::max(c.intake_time_max, s.intake_time()), c.intake_time_step};
    if (k == TA_FISH_COUNT) return {s.fish_count_max(), 1.0, 5.0, 1.0};
    return {s.hold_time(), std::min(c.hold_time_min, s.hold_time()), std::max(c.hold_time_max, s.hold_time()), c.hold_time_step};
}
double ta_set(TAGame* g, TAKnob k, double v) {
    if (k == TA_ACTIVITY) return g->s->set_activity(v);
    if (k == TA_FISH_COUNT) return g->s->set_fish_count_max(v);
    return k == TA_INTAKE ? g->s->set_intake_time(v) : g->s->set_hold_time(v);
}
