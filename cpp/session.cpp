#include "theawase/session.hpp"

#include <cstdio>
#include <map>
#include <stdexcept>

namespace theawase {
namespace {

struct Text {
    const char *title, *sub;
};
const std::map<std::string, Text>& result_text() {
    static const std::map<std::string, Text> m{
        {"hooked", {"口掛かり！", "成功"}},
        {"foul", {"スレ掛かり", "口以外に掛かった"}},
        {"tippet_break", {"ハリス切れ", "合わせが強すぎた"}},
        {"line_break", {"道糸切れ", "合わせが強すぎた"}},
        {"shallow", {"浅掛かりで外れた", "ハリ先が刺さりきらなかった"}},
        {"slipped", {"すっぽ抜け", "エサごと抜けた・ハリが滑った"}},
        {"miss", {"空振り", "口の中にハリがなかった"}},
        {"self_hooked", {"向こう合わせ", "魚が自分で掛かった"}},
        {"sim_error", {"計算エラー", "この投は数えません"}},
    };
    return m;
}
const char* slip_text(const std::string& r) {
    if (r == "through") return "ハリがどこにも当たらず口から抜けた";
    if (r == "lip_slide") return "ハリ先が唇に立たず滑った";
    if (r == "opened") return "口が開いてハリ先が外れた";
    if (r == "pulled_out") return "エサごと口から引き抜いた";
    return nullptr;
}
const char* state_text(HeraState s) {
    switch (s) {
    case HeraState::Cruise: return "回遊";
    case HeraState::Approach: return "接近";
    case HeraState::Inspect: return "品定め";
    case HeraState::Strike: return "吸い込み";
    case HeraState::Hold: return "保持";
    case HeraState::Spit: return "吐き出し";
    case HeraState::Retreat: return "離脱";
    case HeraState::Flee: return "逃走";
    }
    return "?";
}
const char* site_text(const std::string& s) {
    if (s == "upper") return "上唇";
    if (s == "lower") return "下唇";
    if (s == "corner") return "口角";
    if (s == "wall") return "口腔壁";
    if (s == "throat") return "喉の奥（喉掛かり）";
    return nullptr;
}
template <class... A> std::string fmt(const char* f, A... a) {
    char buf[256];
    std::snprintf(buf, sizeof buf, f, a...);
    return buf;
}
double deg(double r) { return r * 180.0 / kPi; }

std::string direction_text(double lift, double yaw) {
    if (std::hypot(lift, yaw) < 1e-3) return "—";
    double d = deg(std::atan2(yaw, std::max(lift, 0.0))), a = std::abs(d);
    const char* side = d > 0 ? "右" : "左";
    if (a < 15.0) return "真上";
    if (a < 70.0) return fmt("%s斜め上（%.0f°）", side, a);
    return std::string(side) + "（横）";
}
double round3(double v) { return std::round(v * 1000.0) / 1000.0; }
bool is(const Event& e, const std::string& kind) { return kind == event_name(e.kind); }

constexpr double kReplayBefore = 2.5, kReplayRate = 30.0, kUnit = 2e-4;
constexpr int kNoAwase = 0xFFFF;

}  // namespace

std::string classify_awase(const std::vector<Event>& events, double t_start, double t_eval) {
    for (EventKind k : {EventKind::TippetBreak, EventKind::Hooked, EventKind::Foul, EventKind::Shallow, EventKind::Slipped})
        for (const auto& e : events)
            if (e.kind == k && t_start <= e.t && e.t <= t_start + t_eval) return event_name(k);
    return "miss";
}

std::optional<double> AwaseDetector::feed(double t, double angle, double yaw) {
    const bool first = hist_.empty();
    const Row prev = first ? Row{t, angle, 0.0} : hist_.back();
    const double raw = angle;
    raw_.push_back({t, raw, 0.0});
    while (raw_.front().t < t - cfg.trigger_window) raw_.pop_front();
    if (rest_angle) angle = std::max(angle, *rest_angle);
    const double sweep = std::abs(yaw);
    hist_.push_back({t, angle, sweep});
    while (hist_.front().t < t - cfg.trigger_window) hist_.pop_front();
    if (first || t <= prev.t) return std::nullopt;
    const double dt = t - prev.t;
    // 立てる・振り出す向きの成分だけを足す。下げている最中・構えより下では左右のずれを数えない
    double hi = -1e300, hi_raw = -1e300;
    for (const auto& r : hist_) hi = std::max(hi, r.a);
    for (const auto& r : raw_) hi_raw = std::max(hi_raw, r.a);
    const bool lowered = rest_angle && raw < *rest_angle - cfg.sweep_rest_tolerance;
    const bool dropping = hi - angle > cfg.sweep_drop_tolerance || (raw_.size() > 1 && hi_raw - raw > cfg.sweep_drop_tolerance);
    const double ws = lowered || dropping ? 0.0 : 1.0;
    const double rate = std::max(angle - prev.a, 0.0) / dt + ws * std::max(sweep - prev.s, 0.0) / dt;
    const Row* low = nullptr;  // 窓の中で最も低い（振れの小さい）点
    for (const auto& r : hist_)
        if (!low || r.a + ws * r.s < low->a + ws * low->s) low = &r;
    const double lift = std::max(angle - low->a, 0.0), swept = ws * std::max(sweep - low->s, 0.0);
    if (lift + swept < cfg.trigger_rise || rate < cfg.trigger_rate || lift < cfg.trigger_rise || lift < cfg.min_lift_ratio * swept) return std::nullopt;
    double start = low->t;
    for (const auto& r : hist_)
        if (std::max(r.a - low->a, 0.0) + ws * std::max(r.s - low->s, 0.0) <= 0.1 * cfg.trigger_rise) start = std::max(start, r.t);
    return start;
}

GameSession::GameSession(const CoreParams& p, const SessionConfig& c, int64_t seed)
    : base_(p), cfg_(c), seed_(seed), activity_(clampd(c.activity, 0.0, 1.0)), intake_(round3(p.suction.duration + p.suction.close_time)),
      hold_(p.hold.T_hold_median), intake_lo_(std::min(c.intake_time_min, intake_)), intake_hi_(std::max(c.intake_time_max, intake_)),
      hold_lo_(std::min(c.hold_time_min, hold_)), hold_hi_(std::max(c.hold_time_max, hold_)), fish_count_max_(c.fish_count_max), detector_(c) {
    if (intake_lo_ <= p.suction.close_time) throw std::runtime_error("session.intake_time_min は suction.close_time より大きい値が必要です");
    new_round();
}

/// この投に寄る魚の数と体長。数も大きさも変えない設定なら false
bool GameSession::draw_fish(int64_t seed) {
    lengths_.clear();
    const int n_max = std::max(int(fish_count_max_), 1);
    if (n_max == 1 && !cfg_.fish_size_varies) return false;
    const SizeParams& z = base_.size;
    Rng rng(std::vector<uint64_t>{uint64_t(seed), 0x5C00});
    const int n = 1 + int(rng.random() * n_max);
    for (int i = 0; i < n; ++i)
        lengths_.push_back(cfg_.fish_size_varies ? clampd(rng.lognormal(std::log(z.length_median), z.length_logsigma), z.length_min, z.length_max)
                                                 : base_.fish.length);
    return true;
}

const Fish& GameSession::nearest_fish() const {
    const Fish* best = nullptr;
    double d_best = 0;
    for (const auto& f : world_->fish) {
        const V3 m = f->mouth3();
        const double d = std::min(norm(world_->baits[0].pos - m), norm(world_->baits[1].pos - m));
        if (!best || d < d_best) {
            best = &*f;
            d_best = d;
        }
    }
    return *best;
}

std::string GameSession::fish_text(int i) const {
    static const char* kWords[8] = {"沖", "右の沖", "右", "右の手前", "手前", "左の手前", "左", "左の沖"};
    const auto& all = world_->fish;
    const Fish& f = *all[size_t(i)];
    const FishParams& p = f.params->fish;
    const int k = (int(std::floor(deg(f.bearing) / 45.0 + 0.5)) + 8) % 8;
    std::string s = fmt("%.0f cm・%.2f kg、%sから来た", p.length * 100.0, p.mass, kWords[k]);
    return all.size() > 1 ? s + fmt("、%d 尾のうちの 1 尾", int(all.size())) : s;
}

void GameSession::new_round() {
    CoreParams p = base_;
    p.sim.seed = seed_ + round_;
    const bool school = draw_fish(p.sim.seed);
    world_ = std::make_unique<World>(p, mood_, true, false, school ? &lengths_ : nullptr);
    world_->set_activity(activity_);
    world_->set_intake_time(intake_);
    world_->set_hold_median(hold_);
    hand_ = {world_->rod.hand_angle, world_->rod.hand_yaw};
    acc_ = 0.0;
    rest_angle_ = hand_.angle;
    rest_yaw_ = hand_.yaw;
    yaw_ = 0.0;
    hand_log_.clear();
    state_log_.clear();
    phase_ = Phase::Fishing;
    awase_t_.reset();
    result_.reset();
    failed_ = false;
    detector_.reset();
    detector_.rest_angle = rest_angle_;
    rec_.clear();
    snap_ = take_snap();
}

double GameSession::set_activity(double a) {
    world_->set_activity(activity_ = round3(clampd(a, 0.0, 1.0)));
    return activity_;
}
double GameSession::set_intake_time(double s) {
    world_->set_intake_time(intake_ = round3(clampd(s, intake_lo_, intake_hi_)));
    return intake_;
}
double GameSession::set_hold_time(double s) {
    world_->set_hold_median(hold_ = round3(clampd(s, hold_lo_, hold_hi_)));
    return hold_;
}

void GameSession::recast() {
    mood_ = world_->mood_out().recovered(base_.behavior.mood_recovery);
    ++round_;
    new_round();
}

/// 描画フレームを物理の刻みに分け、手元の入力を線形補間する（simulator.py）
void GameSession::advance(double frame_dt, Hand end) {
    const double dt = base_.sim.dt_phys, limit = base_.sim.max_frame_time;
    frame_dt = std::max(frame_dt, 0.0);
    const Hand start = hand_;
    if (frame_dt > limit) {
        double r = limit / frame_dt;
        end = {start.angle + (end.angle - start.angle) * r, start.yaw + (end.yaw - start.yaw) * r};
        frame_dt = limit;
    }
    acc_ += frame_dt;
    const int n = int(acc_ / dt + 1e-9);
    acc_ -= n * dt;
    if (n <= 0) return;
    const V3 piv = world_->rod.pivot;
    const double span = n * dt, ar = (end.angle - start.angle) / span, yr = (end.yaw - start.yaw) / span;
    for (int i = 1; i <= n; ++i) {
        double s = double(i) / n;
        world_->set_hand(piv, start.angle + (end.angle - start.angle) * s, {}, ar, start.yaw + (end.yaw - start.yaw) * s, yr);
        world_->step(dt);
    }
    hand_ = end;
    world_->set_hand(piv, end.angle, {}, 0.0, end.yaw, 0.0);
}

Snap GameSession::take_snap() const {
    const World& w = *world_;
    Snap s;
    s.t = w.t;
    s.marks = w.float_body.exposure_marks();
    s.top = w.float_body.point(w.float_body.total_length);
    s.bottom = w.float_body.point(0.0);
    s.sinker = w.sinker.pos.xy();
    for (const auto& f : w.fish) s.fish.push_back({f->mouth3(), f->plane.point(f->body.pos), f->suction.gape()});
    for (int i = 0; i < 2; ++i) {
        const BaitHook& b = w.baits[i];
        Snap::Bait& o = s.baits[i];
        o.state = b.state;
        o.diameter = b.has_bait() ? b.bait_diameter() : 0.0;
        o.pos = o.hook = b.pos.xy();
        if (b.holder && (b.state == BaitState::InMouth || b.state == BaitState::Hooked)) {
            V3 m = b.holder->mouth3(), c = b.holder->plane.point(b.holder->body.pos);
            if (dot(b.pos - m, m - c) > 0.0) o.hook = m.xy();  // 目だけが口の外へ引き出されている
        }
    }
    return s;
}

void GameSession::update(double frame_dt, double angle, double yaw) {
    const double raw = angle, lo = rest_angle_ + cfg_.angle_min_offset, hi = rest_angle_ + cfg_.angle_max_offset;
    angle = clampd(angle, lo, hi);
    const double hand_yaw = clampd(yaw, -cfg_.yaw_limit, cfg_.yaw_limit);  // 手が振ろうとした量（判定に渡す）
    double cap = cfg_.yaw_limit;  // 竿は立てた分だけ左右へ傾けられる
    if (cfg_.min_lift_ratio > 0.0) cap = std::min(cap, std::max(angle - lo, 0.0) / cfg_.min_lift_ratio);
    yaw_ = clampd(hand_yaw, -cap, cap);
    if (landed()) {  // 口掛かりの後は物理を止め、表示の時計だけ進める
        snap_.t += frame_dt;
        return;
    }
    if (failed_) return;
    World& w = *world_;
    try {
        advance(frame_dt, {angle, rest_yaw_ + yaw_});
    } catch (const std::runtime_error&) {
        failed_ = true;
        if (phase_ != Phase::Result) {
            RoundResult r;
            r.kind = "sim_error";
            r.title = result_text().at(r.kind).title;
            r.subtitle = result_text().at(r.kind).sub;
            r.t_start = w.t;
            r.struck = false;
            finish(r);
        }
        return;
    }
    snap_ = take_snap();
    if (!w.fish.empty()) state_log_.emplace_back(w.t, nearest_fish().brain.state);
    if (state_log_.size() > 1200) state_log_.pop_front();
    hand_log_.push_back({w.t, w.rod.hand_angle, w.rod.hand_yaw - rest_yaw_});
    if (hand_log_.size() > 2000) hand_log_.pop_front();

    if (phase_ == Phase::Fishing) {
        auto t0 = detector_.feed(w.t, raw < lo ? raw : w.rod.hand_angle, hand_yaw);
        if (auto early = result_without_awase()) finish(*early);
        else if (t0) {
            phase_ = Phase::Awase;
            awase_t_ = t0;
        }
    } else if (phase_ == Phase::Awase) {
        std::string kind = classify_awase(w.events, *awase_t_, cfg_.eval_time);
        if (w.t >= *awase_t_ + cfg_.eval_time || kind == "hooked" || kind == "tippet_break" || w.result == "line_break")
            finish(make_result(w.result == "line_break" ? "line_break" : kind, *awase_t_, true));
    }
    record();
}

std::optional<RoundResult> GameSession::result_without_awase() {
    const World& w = *world_;
    std::string kind = w.result;
    for (const auto& e : w.events)
        if (e.kind == EventKind::TippetBreak) kind = "tippet_break";
    if (kind != "hooked" && kind != "foul" && kind != "tippet_break" && kind != "line_break") return std::nullopt;
    const double from = std::max(w.t - 4.0, 0.0);
    HandRow low{w.t, rest_angle_, 0.0};
    bool first = true;
    for (const auto& r : hand_log_)
        if (r.t >= from && (first || r.a + std::abs(r.y) < low.a + std::abs(low.y))) {
            low = r;
            first = false;
        }
    const bool struck = (w.rod.hand_angle - low.a) + std::abs(yaw_) - std::abs(low.y) > cfg_.trigger_rise;
    if (kind == "hooked" && !struck) return make_result("self_hooked", w.t, false);
    RoundResult r = make_result(kind, struck ? low.t : w.t, struck);
    if (kind == "hooked") {
        r.title = "口掛かり！";
        r.subtitle = "聞き上げて掛けた";
    } else if (!struck) {
        r.subtitle = kind == "foul" ? "合わせる前に、口以外に掛かった" : "合わせる前に切れた";
    }
    return r;
}

void GameSession::finish(RoundResult r) {
    attempts_ += r.struck;
    hits_ += r.kind == "hooked";
    result_ = std::move(r);
    phase_ = Phase::Result;
}

void GameSession::motion(double t0, double& lift, double& yaw) const {
    lift = yaw = 0.0;
    const HandRow* base = nullptr;
    for (const auto& r : hand_log_)
        if (r.t < t0) base = &r;
    for (const auto& r : hand_log_) {
        if (r.t < t0) continue;
        if (!base) base = &r;
        lift = std::max(lift, r.a - base->a);
        if (std::abs(r.y - base->y) > std::abs(yaw)) yaw = r.y - base->y;
    }
}

RoundResult GameSession::make_result(const std::string& kind, double t0, bool struck) {
    RoundResult r;
    r.kind = kind;
    r.t_start = t0;
    r.struck = struck;
    r.title = result_text().at(kind).title;
    r.subtitle = result_text().at(kind).sub;
    const auto& ev = world_->events;
    const std::string ev_kind = kind == "self_hooked" ? "hooked" : kind;
    const Event* hit = nullptr;
    for (const auto& e : ev)
        if (is(e, ev_kind) && (e.t >= t0 || !struck)) {
            hit = &e;
            break;
        }
    // 合わせ始めたとき、エサ（ハリ）は口の中にあったか。2 本のハリを別々に数える
    std::map<int, double> held;
    std::optional<double> last_cap;
    for (const auto& e : ev) {
        if (e.t > t0) break;
        if (e.kind == EventKind::Capture) {
            held[e.bait] = e.t;
            last_cap = e.t;
        } else if (e.kind == EventKind::Expelled || e.kind == EventKind::Slipped || e.kind == EventKind::Shallow || e.kind == EventKind::Hooked ||
                   e.kind == EventKind::TippetBreak) {
            held.erase(e.bait);
        }
    }
    if (struck && !held.empty()) {
        double since = 1e300;
        for (const auto& h : held) since = std::min(since, h.second);
        if (hit && held.count(hit->bait)) since = held[hit->bait];
        r.details.push_back(fmt("エサを吸い込んでから %.2f 秒後に合わせた", t0 - since));
    } else if (struck) {
        if (last_cap && t0 - *last_cap < 3.0) {
            r.details.push_back(fmt("エサはすでに口から出ていた（吸い込みから %.2f 秒）", t0 - *last_cap));
        } else {
            const char* st = nullptr;
            for (const auto& s : state_log_)
                if (s.first <= t0) st = state_text(s.second);
            if (st) r.details.push_back(fmt("合わせたとき魚は「%s」中だった", st));
        }
    }
    if (kind == "miss" && !held.empty()) {
        bool spat = false;
        for (const auto& e : ev) spat |= e.kind == EventKind::Expelled && e.t > t0 && held.count(e.bait);
        if (spat) {
            r.subtitle = "口の中にあったが、力が届く前に吐かれた";
        } else {
            r.title = "合わせが届かなかった";
            r.subtitle = "口の中にあったが、ハリまで力が伝わらなかった";
        }
    }
    if (hit && hit->fish >= 0 && hit->kind == EventKind::Hooked) caught_ = hit->fish;
    if (hit) {
        if (!lengths_.empty() && (hit->kind == EventKind::Hooked || hit->kind == EventKind::Foul)) r.details.push_back(fish_text(hit->fish));
        if (kind == "slipped")
            if (const char* s = slip_text(hit->reason)) r.subtitle = s;
        if (hit->swallowed) r.details.push_back("エサを飲み込まれていた（深掛かり）");
        const std::string site = hit->site;
        if (kind == "hooked" && site == "throat") {
            r.title = "喉掛かり";
            r.subtitle = "飲まれていた（深掛かり）";
        }
        if (const char* s = site_text(site)) r.details.push_back(std::string("掛かった位置: ") + s);
        else if (hit->contact == Contact::Lip) r.details.push_back("掛かった位置: 上下の唇");
        else if (hit->contact == Contact::Wall) r.details.push_back("掛かった位置: 口腔壁");
        if (hit->kind == EventKind::Hooked || hit->kind == EventKind::Slipped || hit->kind == EventKind::Shallow)
            r.details.push_back(fmt("ハリスの最大張力: %.2f N", hit->peak_tension));
    }
    if (kind == "tippet_break")
        r.details.push_back(fmt("ハリスの強度 %.1f N を超えた（最大 %.1f N）", world_->params.line.tippet_break,
                                std::max(world_->harisu[0].peak_tension, world_->harisu[1].peak_tension)));
    motion(t0, r.lift, r.yaw);
    if (struck) {
        std::string amount = fmt("竿を立てた量: %.0f°", deg(r.lift));
        if (std::abs(r.yaw) > 0.05) amount += fmt("、左右 %.0f°", deg(std::abs(r.yaw)));
        r.details.push_back(amount);
        r.details.push_back("合わせの向き: " + direction_text(r.lift, r.yaw));
    }
    return r;
}

// -- 振り返り ----------------------------------------------------------------------
void GameSession::record() {
    if (!rec_.empty() && snap_.t < rec_.back().t + 0.9 / kReplayRate && phase_ != Phase::Result) return;
    if (rec_.empty() || snap_.t > rec_.back().t) rec_.push_back(snap_);
    const double t0 = awase_t_ ? *awase_t_ - kReplayBefore : snap_.t - kReplayBefore - 0.5;
    while (rec_.size() > 2 && rec_[1].t <= t0) rec_.pop_front();
}

std::vector<uint8_t> GameSession::replay() const {
    std::vector<uint8_t> out;
    if (phase_ != Phase::Result || !result_ || result_->kind == "sim_error" || rec_.size() < 2) return out;
    auto u8 = [&out](double v) { out.push_back(uint8_t(clampd(std::nearbyint(v), 0.0, 255.0))); };
    auto u16 = [&out](long v) {
        out.push_back(uint8_t(v & 0xFF));
        out.push_back(uint8_t((v >> 8) & 0xFF));
    };
    const double t0 = rec_[0].t, x0 = rec_[0].top.x;
    auto ms = [t0](double t) { return long(clampd(std::nearbyint((t - t0) * 1000.0), 0.0, kNoAwase - 1.0)); };
    auto q = [&u16](double v) { u16(long(clampd(std::nearbyint(v / kUnit), -32767.0, 32767.0)) & 0xFFFF); };
    auto xy = [&](double x, double y) {
        q(x - x0);
        q(y);
    };
    double foot = 0, top = 0, all = 0, radius = 0;
    const FloatParams& fp = world_->params.float_;
    for (const auto& g : fp.segments) {
        all += g.length;
        if (g.name.rfind("foot", 0) == 0) foot += g.length;
        if (g.name == fp.top_segment) top += g.length;
        radius = std::max(radius, std::max(g.r_bottom, g.r_top));
    }
    bool sized = false;  // 版 1 は、すべての魚が体長 0.35 m のとき
    for (const auto& f : world_->fish) sized |= f->params->fish.length != 0.35;
    u8(sized ? 2 : 1);
    u8(double(rec_[0].fish.size()));
    u16(long(rec_.size()));
    u16(result_->struck ? ms(result_->t_start) : kNoAwase);
    u16(std::lround(foot * 1e4));
    u16(std::lround((all - foot - top) * 1e4));
    u16(std::lround(fp.mark_spacing * 1e4));
    u8(radius * 1e4);
    if (sized)
        for (const auto& f : world_->fish) u8(f->params->fish.length / 2e-3);
    for (const auto& s : rec_) {
        u16(ms(s.t));
        xy(s.top.x, s.top.y);
        xy(s.bottom.x, s.bottom.y);
        xy(s.sinker.x, s.sinker.y);
        u16(long(clampd(std::nearbyint(s.marks * 100.0), -32767.0, 32767.0)) & 0xFFFF);
        for (const auto& b : s.baits) {
            xy(b.hook.x, b.hook.y);
            u8(b.diameter * 1e4);
            u8(double(int(b.state)));
        }
        for (const auto& f : s.fish) {
            xy(f.mouth.x, f.mouth.y);
            xy(f.pos.x, f.pos.y);
            u8(f.gape / kUnit);
        }
    }
    return out;
}

}  // namespace theawase
