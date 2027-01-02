#include "theawase/world.hpp"

#include <limits>
#include <stdexcept>

namespace theawase {
namespace {
constexpr double kS[5] = {0.0, 0.25, 0.5, 0.75, 1.0};
constexpr double kW[5] = {1.0 / 12.0, 4.0 / 12.0, 2.0 / 12.0, 4.0 / 12.0, 1.0 / 12.0};  // Simpson
double mu(double a, double b) { return a * b / (a + b); }
constexpr double kNaN = std::numeric_limits<double>::quiet_NaN();
}  // namespace

const char* event_name(EventKind k) {
    switch (k) {
    case EventKind::Nibble: return "nibble";
    case EventKind::GentleTake: return "gentle_take";
    case EventKind::Swallowed: return "swallowed";
    case EventKind::ExpelStart: return "expel_start";
    case EventKind::Expelled: return "expelled";
    case EventKind::LineTouch: return "line_touch";
    case EventKind::LineRelease: return "line_release";
    case EventKind::Hooked: return "hooked";
    case EventKind::Slipped: return "slipped";
    case EventKind::Shallow: return "shallow";
    case EventKind::Capture: return "capture";
    case EventKind::LipBlock: return "lip_block";
    case EventKind::Alarm: return "alarm";
    case EventKind::Startle: return "startle";
    case EventKind::BaitDropped: return "bait_dropped";
    case EventKind::LineBreak: return "line_break";
    case EventKind::TippetBreak: return "tippet_break";
    case EventKind::Foul: return "foul";
    }
    return "?";
}

World::World(const CoreParams& params_, FishMood mood, bool with_fish, bool cast, const std::vector<double>* lengths) : params(params_), mood_in_(mood) {
    const CoreParams& p = params;
    const EnvParams& env = p.env;
    const LineParams& L = p.line;
    const uint64_t seed = uint64_t(p.sim.seed);
    Rng rng(seed);

    rod = Rod(p.rod, L, env);
    float_body = FloatBody(p.float_, env);
    main_attach_s = clampd(p.float_.main_line_attach, 0.0, float_body.total_length);
    // 沈んだ道糸がウキ足を下へ引く力の目安（オモリ合わせ用）
    double line_area = kPi * (0.5 * L.main_diameter) * (0.5 * L.main_diameter);
    double line_load = 0.5 * (L.air_length / std::max<double>(double(L.main_links), 1.0)) * (L.main_density - env.rho_w) * line_area * env.g;
    double m_s = L.sinker_mass ? *L.sinker_mass
                               : float_body.sinker_mass_for_exposure(p.float_.exposure_marks_unbaited * p.float_.mark_spacing, p.hook, 2, L, line_load);
    sinker = Sinker(L, m_s, env);
    baits[0] = BaitHook(p.hook, p.bait, p.bait.on_upper, env);
    baits[1] = BaitHook(p.hook, p.bait, p.bait.on_lower, env);
    const double harisu_length[2] = {L.tippet_upper_length, L.tippet_length};
    if (p.groundbait.enabled) {
        groundbait = Groundbait(p.groundbait, env, Rng(seed + 7919));
        if (p.groundbait.on_upper) {
            baits[0].dissolve_factor = p.groundbait.upper_dissolve_factor;
            baits[0].particle_fraction = p.groundbait.release_fraction;
            baits[1].dissolve_factor = p.groundbait.lower_dissolve_factor;
        }
    }
    lower_line = Tether::make(L.E, L.main_diameter, L.float_to_sinker, L.damping_ratio, mu(float_body.mass, sinker.effective_mass()), L.main_break);
    for (int i = 0; i < 2; ++i)
        harisu[i] = Tether::make(L.E, L.tippet_diameter, harisu_length[i], L.damping_ratio, mu(sinker.effective_mass(), baits[i].effective_mass()), L.tippet_break);

    // 初期配置（直立・静止のつり合い）
    const double rho = env.rho_w;
    double apparent = sinker.mass() - rho * sinker.volume();
    for (auto& b : baits) apparent += cast ? b.hook_p.mass * (1.0 - rho / b.hook_p.density) : b.mass() - rho * b.volume();
    double tip_y = float_body.equilibrium_exposure(apparent + line_load / env.g);
    V3 rod_tip = rod.tip();
    double dy = rod_tip.y - (tip_y - (float_body.total_length - main_attach_s)), dist = L.initial_slack_ratio * L.air_length;
    float_body.place_upright(tip_y, rod_tip.x + std::sqrt(std::max(dist * dist - dy * dy, 0.0)));
    {  // 道糸: ウキ足から斜め下へ沈み、竿寄りで水面に出て竿先へ
        V3 foot = float_body.point(main_attach_s);
        double span = foot.x - rod_tip.x;
        auto zl = [&](double x) { return std::abs(span) > 1e-9 ? rod_tip.z + (foot.z - rod_tip.z) * (x - rod_tip.x) / span : foot.z; };
        double xl = foot.x - L.main_sink_span * span;
        std::vector<V3> path{foot, {xl, -std::max(L.main_sink_depth, -foot.y + 0.01), zl(xl)}};
        if (rod_tip.y > 0.0) {
            double xe = rod_tip.x + L.main_entry_span * span;
            path.push_back({xe, 0.0, zl(xe)});
        }
        path.push_back(rod_tip);
        main_line = SinkingLine(L, env, path);
    }
    sinker.pos = float_body.point(0.0) - V3{0.0, L.float_to_sinker + apparent * env.g / lower_line.stiffness, 0.0};
    for (int i = 0; i < 2; ++i) {
        BaitHook& b = baits[i];
        if (cast) b.pos = sinker.pos + V3{i == 0 ? 0.004 : -0.004, 0.0, 0.0};
        else b.pos = sinker.pos - V3{0.0, harisu_length[i] + (b.mass() - rho * b.volume()) * env.g / harisu[i].stiffness, 0.0};
    }

    wake_ = WakeField(p.wake, rho);
    yaw_rng_ = Rng(std::vector<uint64_t>{seed, 0x7A77});
    contact_rng_ = Rng(std::vector<uint64_t>{seed, 0xC0A7});
    if (with_fish) {
        const V3 lower = baits[1].pos;
        Rng home_rng(std::vector<uint64_t>{seed, 0x40AE});
        Rng side_rng(std::vector<uint64_t>{seed, 0x51DE});
        const int count = lengths ? int(lengths->size()) : int(p.fish.count);
        for (int i = 0; i < count; ++i) {
            auto f = std::make_unique<Fish>();
            f->name = "fish" + std::to_string(i);
            f->params = std::make_shared<const CoreParams>(for_length(p, lengths ? (*lengths)[size_t(i)] : p.fish.length));
            const CoreParams& own = *f->params;
            mouths_.emplace_back(own);
            f->rng = Rng(rng.integer63());
            f->body = FishBody(own.fish, env);
            f->suction = Suction(own.suction, own.hold, own.expel);
            f->brain = HeraBrain(p.behavior, p.hold, &f->rng, env.water_temp, mood.caution_extra);
            const double side = side_rng.random() < p.fish.near_side_prob ? -1.0 : 1.0;
            f->home = lower.xy() + V2{side * p.fish.home_offset[0], p.fish.home_offset[1]} + V2{0.0, -0.05 * i + mood.rise};
            if ((i > 0 || lengths) && p.fish.home_spread > 0.0) {
                double ang = home_rng.uniform(0.0, 2.0 * kPi), rad = p.fish.home_spread * std::sqrt(home_rng.random());
                f->home += V2{std::cos(ang), std::sin(ang)} * rad;
            }
            f->body.pos = f->home;
            V2 to = lower.xy() - f->home;
            f->body.set_psi(std::atan2(to.y, to.x));
            double spread = p.fish.yaw_spread, yaw = spread > 0.0 ? yaw_rng_.uniform(-spread, spread) : 0.0;
            f->plane = FishPlane(yaw, lower.x);
            const V3 d3 = f->plane.point(f->home) - lower;
            f->bearing = std::atan2(d3.z, d3.x);
            fish.push_back(std::move(f));
        }
    }
    links_.resize(3 * fish.size());
    spook_until_.assign(fish.size(), -1.0);
    s1_prev_.assign(2 * fish.size(), kNaN);
    fish_ext_.resize(fish.size());
    line_flow_.resize(main_line.x.size());
}

int World::index(const Fish* f) const {
    for (size_t i = 0; i < fish.size(); ++i)
        if (fish[i].get() == f) return int(i);
    return -1;
}

Event& World::emit(EventKind k, int f, int b) {
    Event e;
    e.t = t;
    e.kind = k;
    e.fish = f;
    e.bait = b;
    events.push_back(e);
    return events.back();
}

double World::scent_at(const V3& pt) const {
    const ScentParams& sp = params.scent;
    double c = 0.0;
    for (const auto& b : baits) {
        if (b.state != BaitState::Free || b.dissolve_rate <= 0.0) continue;
        double r = std::max(std::max(norm(pt - b.pos), b.bait_radius()), 1e-3);
        double q = b.bait_p.density * b.dissolve_rate * (1.0 - b.particle_fraction);
        c += q / (4.0 * kPi * sp.diffusivity * r) * std::exp(-r / sp.decay_length);
    }
    return params.groundbait.enabled ? c + groundbait.scent_at(pt.xy(), sp) : c;
}

V3 World::water_velocity(const V3& pt) const {
    if (fish.empty()) return {};
    V3 u = wake_.ring_velocity(pt);
    for (const auto& fp : fish) {
        const Fish& f = *fp;
        const FishBody& b = f.body;
        // 魚体が押しのける流れ（等価球の双極子）
        V3 v3 = f.plane.vec(b.vel), r_vec = pt - f.plane.point(b.pos);
        double r = norm(r_vec), R = b.sphere_radius;
        if (r <= R) {
            u += v3;
        } else {
            V3 rh = r_vec / r;
            u += (rh * (3.0 * dot(rh, v3)) - v3) * (R * R * R / (2.0 * r * r * r));
        }
        WakeField::Breath breath = wake_.breath(f, t);
        if (breath.q != 0.0) u += wake_.breath_velocity(pt, breath);
        if (f.suction.flow_speed() != 0.0) {  // 吸い込み流は口軸まわりに軸対称
            V3 rel = pt - f.mouth3();
            double reach = 1.001 * f.suction.reach();
            if (dot(rel, rel) > reach * reach) continue;
            V3 a3 = f.plane.vec(b.axis());
            double a = dot(rel, a3);
            V3 radial = rel - a3 * a;
            double rho = norm(radial);
            V2 s = f.suction.flow(a, rho);
            u += a3 * s.x + (rho > 1e-12 ? radial / rho : f.plane.vec(b.normal())) * s.y;
        }
    }
    return u;
}

M3 World::velocity_gradient(const V3& pt) const {
    constexpr double eps = 5e-4;
    const V3 axes[3] = {{eps, 0, 0}, {0, eps, 0}, {0, 0, eps}};
    M3 g;
    for (int j = 0; j < 3; ++j) {
        V3 d = (water_velocity(pt + axes[j]) - water_velocity(pt - axes[j])) / (2.0 * eps);
        g.a[0][j] = d.x;
        g.a[1][j] = d.y;
        g.a[2][j] = d.z;
    }
    return g;
}

void World::attached(const BaitHook& b, V2& at, V3& pos, V3& vel) const {
    const Fish& f = *b.holder;
    V2 off = attach_[&b - baits];
    at = f.body.pos + f.body.axis() * off.x + f.body.normal() * off.y;
    pos = f.plane.point(at);
    vel = f.plane.vec(f.body.point_velocity(at));
}

void World::attach_to_fish(int bait, const Fish& f, V2 pt) {
    V2 r = pt - f.body.pos;
    attach_[bait] = {dot(r, f.body.axis()), dot(r, f.body.normal())};
}

void World::release(int fi, const V3& pos, const V3& vel, bool strip) {
    Fish& f = *fish[size_t(fi)];
    if (!f.held) return;
    BaitHook& b = *f.held;
    int bi = int(&b - baits);
    link(bi, fi).released_at = t;
    // 咥えられている間は他の魚との接触を解いていないので、いま重なっている体は脇にあるとみなす（離れれば自動で外れる）
    for (size_t g = 0; g < fish.size(); ++g) link(bi, int(g)).beside = true;
    b.pos = pos;
    b.vel = vel;
    b.forget_flow();
    if (strip) b.strip_bait();
    b.state = BaitState::Free;
    b.holder = nullptr;
    f.held = nullptr;
    f.mouth_state.reset();
    f.suction.set_holding(false);
    s1_prev_[size_t(2 * fi + bi)] = f.body.to_mouth_frame(f.plane.unpoint(b.pos)).x;
}

void World::alarm(int fi, const char* reason) {
    if (t < spook_until_[size_t(fi)]) return;
    spook_until_[size_t(fi)] = t + 1.0;
    std::string why = reason;
    bool angler = why == "spooked" || why == "line_touch" || t - rod_moved_t_ <= params.behavior.angler_blame_time;
    HeraBrain& brain = fish[size_t(fi)]->brain;
    angler ? brain.alarm() : brain.startle();
    emit(angler ? EventKind::Alarm : EventKind::Startle, fi).reason = reason;
}

FishMood World::mood_out() const {
    double caution = mood_in_.caution_extra;
    int alarms = 0;
    for (const auto& f : fish) {
        caution = std::max(caution, f->brain.caution_extra);
        alarms = std::max(alarms, f->brain.alarms);
    }
    return {caution, mood_in_.rise + params.behavior.miss_rise * alarms};
}

int World::substeps(double dt) const {
    const FloatBody& fl = float_body;
    double w2_float = 0.0;
    const double at[2] = {main_attach_s, 0.0}, k[2] = {main_line.stiffness, lower_line.stiffness};
    for (int i = 0; i < 2; ++i) {
        double r = at[i] - fl.s_com;
        w2_float += k[i] * (1.0 / fl.normal_mass() + r * r / fl.effective_inertia());
    }
    if (dot(fl.w, fl.w) > 25.0) w2_float *= 3.0;  // 速く振れているときだけ余裕を取る
    double m_s = sinker.effective_mass(), m_fl = fl.axial_mass();
    double w2 = main_line.stiffness * (1.0 / params.rod.tip_mass_eq + 1.0 / m_fl);
    w2 = std::max(std::max(w2, lower_line.stiffness * (1.0 / m_fl + 1.0 / m_s)), w2_float);
    for (int i = 0; i < 2; ++i) {
        if (harisu[i].broken) continue;
        const BaitHook& b = baits[i];
        double mb = b.state == BaitState::Free ? b.effective_mass() : 1.0e3;
        if (b.state == BaitState::Free && !b.has_bait()) mb += harisu[i].stiffness * dt * dt;
        w2 = std::max(w2, harisu[i].stiffness * (1.0 / m_s + 1.0 / mb));
    }
    return std::max(1, int(std::ceil(std::sqrt(w2) * dt / params.sim.max_omega_dt)));
}

void World::morison(const Tether& tether, const V3& va, const V3& vb, const V3& pa, const V3& pb, int key, V3& fa, V3& fb) {
    fa = fb = V3{};
    V3 d = pb - pa;
    double ln = norm(d);
    if (ln < 1e-9 || tether.broken) return;
    V3 tan = d / ln;
    const LineParams& L = params.line;
    const EnvParams& env = params.env;
    const bool flow = L.tether_water_flow && !fish.empty(), near_surface = pa.y > -0.001 || pb.y > -0.001;
    double damp = 0.0;
    for (int i = 0; i < kSeg; ++i) {
        V3 v = va + (vb - va) * kS[i];
        if (flow) v -= key >= 0 && seg_[key].valid ? seg_[key].u[i] : water_velocity(pa + d * kS[i]);
        v -= tan * dot(v, tan);
        double sp = norm(v), cd = L.normal_drag_coeff;
        if (L.tether_cd_re && L.main_cd_coeff > 0.0)
            cd = fluid::line_cd(clampd(sp * tether.diameter / env.nu_w, 1.0, 1.0e4), L.main_cd_coeff, L.main_cd_exponent, L.main_cd_white_floor);
        double c = 0.5 * env.rho_w * tether.diameter * ln * kW[i] * cd * sp;
        if (near_surface) c *= clampd(0.5 - (pa.y + kS[i] * d.y) / 0.002, 0.0, 1.0);
        damp += c * kS[i] * kS[i];
        fa -= v * (c * (1.0 - kS[i]));
        fb -= v * (c * kS[i]);
    }
    if (key >= 0) {
        line_damp_[key] = {damp, tan};
        has_damp_[key] = true;
    }
}

/// 魚どうしの体の接触（体軸の線分＋太さ）。world.py の _fish_contact と同じ
void World::fish_contact() {
    const double k = params.contact.fish_stiffness;
    if (k <= 0.0) return;
    for (size_t i = 0; i < fish.size(); ++i) {
        const Fish& p = *fish[i];
        const FishParams& fi = p.params->fish;
        const V3 ci = p.plane.point(p.body.pos), a = p.plane.vec(p.body.axis()) * (0.5 * (fi.length - fi.body_width));
        for (size_t j = i + 1; j < fish.size(); ++j) {
            const Fish& q = *fish[j];
            const FishParams& fj = q.params->fish;
            const V3 r = ci - q.plane.point(q.body.pos);
            if (norm(r) > 0.5 * (fi.length + fj.length + fi.body_depth + fj.body_depth)) continue;
            const V3 b = q.plane.vec(q.body.axis()) * (0.5 * (fj.length - fj.body_width));
            const double aa = dot(a, a), bb = dot(b, b), ab = dot(a, b), ar = dot(a, r), br = dot(b, r), den = aa * bb - ab * ab;
            double s = den > 1e-9 * aa * bb ? clampd((ab * br - bb * ar) / den, -1.0, 1.0) : 0.0;
            const double u = clampd((ab * s + br) / bb, -1.0, 1.0);
            s = clampd((ab * u - ar) / aa, -1.0, 1.0);
            V3 n = r + a * s - b * u;
            double dist = norm(n);
            if (dist > 1e-9) {
                n = n / dist;
            } else {
                n = {0.0, 1.0, 0.0};
                dist = 0.0;
            }
            const double nv2 = n.y * n.y, nh2 = std::max(1.0 - nv2, 0.0);
            auto half = [&](const FishParams& f) { return std::sqrt(f.body_width * f.body_width * nh2 + f.body_depth * f.body_depth * nv2); };
            const double reach = 0.5 * (half(fi) + half(fj));
            if (dist >= reach) continue;
            const V3 push = n * (k * (reach - dist));
            fish_ext_[i].push_back({p.body.pos, p.plane.to_plane(push)});
            fish_ext_[j].push_back({q.body.pos, q.plane.to_plane(-push)});
        }
    }
}

bool World::contact_detour(const V3& pa, const V3& pb, int key, Detour& best) {
    const ContactParams& cp = params.contact;
    if (!cp.enabled || fish.empty()) return false;
    V3 d2 = pb - pa;
    double seg = norm(d2);
    if (seg < 1e-6) return false;
    const V3 n2 = V3{-d2.y, d2.x, 0.0} / std::max(std::hypot(d2.x, d2.y), 1e-12);
    best.fish = -1;
    for (size_t i = 0; i < fish.size(); ++i) {
        const Fish& f = *fish[i];
        const FishParams& fp = f.params->fish;
        const double semi[3] = {cp.hull_scale * 0.5 * fp.length, cp.hull_scale * 0.5 * fp.body_depth, cp.hull_scale * 0.5 * fp.body_width};
        const double far = 1.001 * std::max(std::max(semi[0], semi[1]), semi[2]);
        LineState& st = link(key, int(i));
        bool beside = t - st.released_at < cp.release_grace;
        V3 c3 = f.plane.point(f.body.pos), rel = c3 - pa;
        V3 miss = rel - d2 * clampd(dot(rel, d2) / (seg * seg), 0.0, 1.0);
        if (dot(miss, miss) > far * far) {
            st.beside = false;
            continue;
        }
        V3 e1 = f.plane.vec(f.body.axis()), e2 = f.plane.vec(f.body.normal()), e3 = cross(e1, e2);
        const V3 rows[3] = {e1 / semi[0], e2 / semi[1], e3 / semi[2]};  // 楕円体を単位球にする写像
        auto E = [&rows](const V3& v) { return V3{dot(rows[0], v), dot(rows[1], v), dot(rows[2], v)}; };
        V3 q0 = E(pa - c3), qd = E(d2), q1 = q0 + qd;
        double reach = 1.0 + norm(qd);
        if (dot(q0, q0) > reach * reach) {
            st.beside = false;
            continue;
        }
        if (dot(q0, q0) < 1.0 || dot(q1, q1) < 1.0) beside = true;  // 端が体の中（口元のエサなど）
        double s_star = clampd(-dot(q0, qd) / std::max(dot(qd, qd), 1e-18), 0.0, 1.0);
        V3 qs = q0 + qd * s_star;
        double rho2 = dot(qs, qs);
        if (rho2 >= 1.0) {
            st.beside = false;
            continue;
        }
        if (beside) st.beside = true;
        if (st.beside) continue;
        V3 nn = n2, qn = E(nn);
        if (dot(qs, qn) < 0.0) {  // 近い側の表面へ押し出す
            nn = -nn;
            qn = -qn;
        }
        if (!st.touching) {
            V3 grad = rows[0] * qs.x + rows[1] * qs.y + rows[2] * qs.z;  // 外向きの法線
            if (dot(grad, nn) < cp.side_normal_cos * norm(grad)) {
                st.beside = true;  // 横腹に触れた: 体の脇を滑る
                continue;
            }
        }
        double A = dot(qn, qn), B = 2.0 * dot(qs, qn);
        double lam = (-B + std::sqrt(B * B - 4.0 * A * (rho2 - 1.0))) / (2.0 * A);
        if (best.fish < 0 || lam > best.lam) {
            best.q = pa + d2 * s_star + nn * lam;
            best.vq = f.plane.vec(f.body.point_velocity(f.plane.unpoint(best.q)));
            best.fish = int(i);
            best.lam = lam;
            best.xi = (0.5 * fp.length - dot(best.q - c3, e1)) / fp.length;
        }
    }
    return best.fish >= 0;
}

void World::end_touch(int key, int fi) {
    link(key, fi).touching = false;
    emit(EventKind::LineRelease, fi, key);
}

void World::tether_force(Tether& tether, int key, const V3& pa, const V3& va, const V3& pb, const V3& vb, V3& fa, V3& fb) {
    contact_used_[key] = true;
    Detour hit;
    if (tether.broken || !contact_detour(pa, pb, key, hit)) {
        for (size_t i = 0; i < fish.size(); ++i)
            if (link(key, int(i)).touching) end_touch(key, int(i));
        fa = tether.force_on_a(pa, va, pb, vb);
        fb = -fa;
        return;
    }
    V3 ra = hit.q - pa, rb = hit.q - pb;
    double la = std::max(norm(ra), 1e-9), lb = std::max(norm(rb), 1e-9);
    V3 ua = ra / la, ub = rb / lb;
    double tn = tether.tension_from(la + lb, dot(hit.vq - va, ua) + dot(hit.vq - vb, ub));
    tether.tension = tn;
    tether.peak_tension = std::max(tether.peak_tension, tn);
    fa = ua * tn;
    fb = ub * tn;
    Fish& f = *fish[size_t(hit.fish)];
    if (tn > 0.0) fish_ext_[size_t(hit.fish)].push_back({f.plane.unpoint(hit.q), f.plane.to_plane(-(fa + fb))});
    LineState& st = link(key, hit.fish);
    if (!st.touching) {
        st.touching = true;
        st.touch_t0 = t;
        st.max_push = hit.lam;
        emit(EventKind::LineTouch, hit.fish, key);
        // ζ ポイントより前で触れると後退しうる
        if (hit.xi < params.contact.zeta_point && contact_rng_.random() < params.contact.front_alarm_prob) alarm(hit.fish, "line_touch");
    } else {
        st.max_push = std::max(st.max_push, hit.lam);
    }
}

void World::step(double dt) {
    int n = substeps(dt);
    for (int i = 0; i < n; ++i) substep(dt / n);
}

BaitHook* World::choose_target(const Fish& f) {
    V3 m = f.mouth3();
    BaitHook* best = nullptr;
    double d = 0.0;
    for (auto& b : baits) {
        if (b.state != BaitState::Free || !b.has_bait()) continue;
        double r = norm(b.pos - m);
        if (!best || r < d) {
            best = &b;
            d = r;
        }
    }
    return best;
}

V3 World::guard(const V3& v, double limit) {
    double n = norm(v);
    if (n <= limit) return v;
    ++guard_trips;
    return std::isfinite(n) ? v * (limit / n) : V3{};
}
V2 World::guard(V2 v, double limit) {
    double n = norm(v);
    if (n <= limit) return v;
    ++guard_trips;
    return std::isfinite(n) ? v * (limit / n) : V2{};
}
double World::guard(double v, double limit) {
    if (std::abs(v) <= limit) return v;
    ++guard_trips;
    return std::isfinite(v) ? std::copysign(limit, v) : 0.0;
}

void World::substep(double h) {
    const CoreParams& p = params;
    const double lim_a = p.sim.max_acceleration, lim_al = p.sim.max_angular_acceleration;
    t += h;
    if (std::abs(rod.hand_rate) + std::abs(rod.hand_yaw_rate) > 0.05 ||
        std::abs(rod.pivot_vel.x) + std::abs(rod.pivot_vel.y) + std::abs(rod.pivot_vel.z) > 0.05)
        rod_moved_t_ = t;

    // 1) 行動層 → 指令（行動層は物理状態を読むだけ）
    for (size_t i = 0; i < fish.size(); ++i) {
        Fish& f = *fish[i];
        const int fi = int(i);
        const BaitHook* target = choose_target(f);
        FishObservation obs;
        obs.t = t;
        obs.pos = f.body.pos;
        obs.psi = f.body.psi();
        obs.mouth = f.body.mouth();
        obs.scent = scent_at(f.mouth3());
        obs.holding = f.held != nullptr;
        obs.held_tension = f.held ? harisu[f.held - baits].tension : 0.0;
        obs.suction_busy = f.suction.busy();
        obs.hooked = f.hooked;
        obs.home = f.home;
        obs.groundbait = p.groundbait.enabled;
        if (target) {
            obs.target = f.plane.unpoint(target->pos);
            obs.target_offset = std::abs(f.plane.offset(target->pos));
            obs.target_speed = norm(target->vel);
            if (f.brain.state == HeraState::Inspect && p.groundbait.enabled)
                obs.nibble_particle = groundbait.nearest_to(target->pos.xy(), p.groundbait.nibble_search, f.body.mouth());
        }
        FishCommand& cmd = f.command = f.brain.decide(obs, h);
        if (cmd.strike && !f.held && !f.hooked) {
            bool take = cmd.strike_kind == StrikeKind::Take;  // 本吸い込みは弱く吸うときも口は大きく開ける
            if (f.suction.strike(cmd.strike_scale, take ? 1.0 : -1.0)) {
                if (!take) emit(EventKind::Nibble, fi);
                else if (cmd.strike_scale < 1.0) emit(EventKind::GentleTake, fi);
            }
        }
        if (f.held && !f.hooked) {
            const int bi = int(f.held - baits);
            if (cmd.swallow && f.mouth_state && f.mouth_state->phase == HookPhase::Embedded && !f.mouth_state->swallowed) {
                f.mouth_state->transporting = f.mouth_state->swallowed = true;
                emit(EventKind::Swallowed, fi, bi);
            }
            if (cmd.spit && f.suction.expel()) emit(EventKind::ExpelStart, fi, bi);
            if (cmd.shake) {  // 首振り: エサを口裂の外へ出す
                Event& e = emit(EventKind::Expelled, fi, bi);
                e.reason = "shake";
                e.peak_tension = f.mouth_state ? f.mouth_state->peak_tension : 0.0;
                release(fi, f.held->pos, f.plane.vec(f.body.point_velocity(f.body.mouth())), false);
            }
        }
    }

    // 1b) 水平の向きの変化
    for (auto& fp : fish) {
        Fish& f = *fp;
        const double lim = p.fish.turn_rate;
        if (f.command.track) {
            const BaitHook* target = choose_target(f);
            double err = 0.0, lead = 0.0;
            if (target) {
                err = f.plane.heading_error(f.body.pos, target->pos);
                if (!f.suction.busy()) {  // エサと自分の動きを見越して向く
                    double ahead = f.plane.heading_error(f.body.pos + f.body.vel * h, target->pos + target->vel * h);
                    lead = std::remainder(ahead - err, 2.0 * kPi) / h;
                }
            }
            double rate = clampd(p.fish.track_gain * err + lead, -lim, lim);
            f.plane.turn(f.plane.yaw + rate * h, f.body.pos.x, rate);
            continue;
        }
        if (!f.held || f.hooked || !f.yaw_target) {
            f.plane.yaw_rate = 0.0;
            continue;
        }
        double err = *f.yaw_target - f.plane.yaw, rate = std::abs(err) > 1e-9 ? clampd(err / h, -lim, lim) : 0.0;
        if (rate != 0.0) f.plane.turn(f.plane.yaw + rate * h, f.body.pos.x, rate);
        else f.plane.yaw_rate = 0.0;
    }

    // 2) 口の運動
    for (auto& f : fish) {
        f->suction.set_holding(f->held != nullptr);
        f->suction.step(h);
        f->body.protrusion = f->suction.protrusion();
    }
    sinker.update_wet();
    for (auto& b : baits) b.update_wet();

    // 3) 流れ場（自由なエサ・オモリの位置と、糸の区間の標本点）
    FloatBody& fl = float_body;
    const bool line_flow = p.line.tether_water_flow && !fish.empty();
    const V3 bot_p = fl.point(0.0);
    const V3 u_sinker = water_velocity(sinker.pos);
    V3 u_bait[2];
    for (auto& s : seg_) s.valid = false;
    for (int i = 0; i < 2; ++i)
        if (baits[i].state == BaitState::Free) u_bait[i] = water_velocity(baits[i].pos);
    if (line_flow) {
        auto sample = [this](int key, const V3& a, const V3& b) {
            for (int i = 0; i < kSeg; ++i) seg_[key].u[i] = water_velocity(a + (b - a) * kS[i]);
            seg_[key].valid = true;
        };
        sample(kLower, bot_p, sinker.pos);
        for (int i = 0; i < 2; ++i)
            if (baits[i].state == BaitState::Free) sample(i, sinker.pos, baits[i].pos);
        if (!main_line.broken)
            for (size_t i = 0; i < main_line.x.size(); ++i) line_flow_[i] = water_velocity(main_line.x[i]);
    }

    // 4) 糸の張力
    SinkingLine::Ends ends = main_line.prepare(fl.point(main_attach_s), fl.point_velocity(main_attach_s), rod.tip(), rod.tip_velocity(), h);
    for (auto& e : fish_ext_) e.clear();
    if (fish.size() > 1) fish_contact();
    for (bool& c : contact_used_) c = false;
    V3 f_lower, f_sinker, drag_a, drag_b, f_bait[2];
    const V3 bot_v = fl.point_velocity(0.0);
    tether_force(lower_line, kLower, bot_p, bot_v, sinker.pos, sinker.vel, f_lower, f_sinker);
    morison(lower_line, bot_v, sinker.vel, bot_p, sinker.pos, kLower, drag_a, drag_b);
    const V3 f_float_bottom = f_lower + drag_a;
    f_sinker += drag_b;
    MouthStepResult mouth[2];
    bool in_mouth[2] = {false, false};
    for (int i = 0; i < 2; ++i) {
        BaitHook& b = baits[i];
        Tether& tether = harisu[i];
        if (b.state == BaitState::Detached || tether.broken) continue;
        if (b.state == BaitState::InMouth) {
            Fish& f = *b.holder;
            mouth[i] = mouths_[size_t(index(&f))].step(f, *f.mouth_state, tether, sinker.pos, sinker.vel, h);
            in_mouth[i] = true;
            f_sinker += mouth[i].sinker_force;
            auto& ext = fish_ext_[size_t(index(&f))];
            ext.insert(ext.end(), mouth[i].fish_forces.begin(), mouth[i].fish_forces.end());
            b.pos = mouth[i].eye3;
            b.vel = mouth[i].eye_velocity3;
        } else if (b.state == BaitState::Hooked || b.state == BaitState::Foul) {
            V2 at;
            V3 ep, ev;
            attached(b, at, ep, ev);
            V3 fs = tether.force_on_a(sinker.pos, sinker.vel, ep, ev);
            morison(tether, sinker.vel, ev, sinker.pos, ep, -1, drag_a, drag_b);
            f_sinker += fs + drag_a;
            fish_ext_[size_t(index(b.holder))].push_back({at, b.holder->plane.to_plane(-fs)});
        } else {
            V3 fs, fb;
            tether_force(tether, i, sinker.pos, sinker.vel, b.pos, b.vel, fs, fb);
            morison(tether, sinker.vel, b.vel, sinker.pos, b.pos, i, drag_a, drag_b);
            f_sinker += fs + drag_a;
            f_bait[i] = fb + drag_b;
        }
    }
    for (int k = 0; k < 3; ++k)  // 接触を解いていない糸の接触記録を閉じる
        if (!contact_used_[k])
            for (size_t i = 0; i < fish.size(); ++i)
                if (link(k, int(i)).touching) end_touch(k, int(i));

    // 5) 口内の結果（フッキング判定）
    for (int i = 0; i < 2; ++i) {
        if (!in_mouth[i] || mouth[i].outcome == MouthOutcome::None) continue;
        BaitHook& b = baits[i];
        Fish& f = *b.holder;
        const MouthStepResult& res = mouth[i];
        const int fi = index(&f);
        const MouthContents mc = *f.mouth_state;
        auto note = [&](EventKind k, const char* reason) {
            Event& e = emit(k, fi, i);
            e.contact = mc.contact;
            e.peak_tension = mc.peak_tension;
            e.swallowed = mc.swallowed;
            e.reason = reason;
            if (k == EventKind::Hooked) e.site = contact_site(mc, f.suction.gape(), f.suction.mouth_width());
        };
        if (res.outcome == MouthOutcome::Hooked) {
            b.state = BaitState::Hooked;
            f.hooked = true;
            f.held = nullptr;
            attach_to_fish(i, f, res.eye);
            if (result.empty()) result = "hooked";
            note(EventKind::Hooked, "");
        } else if (res.outcome == MouthOutcome::Expelled) {
            bool spat = f.suction.flow_speed() < 0.0;  // 吐出相でなければ、張力でエサごと引き抜かれた
            note(spat ? EventKind::Expelled : EventKind::Slipped, spat ? "" : "pulled_out");
            if (!spat) alarm(fi, "pulled_out");
            release(fi, res.eye3, res.eye_velocity3, false);
        } else {
            bool slipped = res.outcome == MouthOutcome::Slipped;
            note(slipped ? EventKind::Slipped : EventKind::Shallow, mc.slip_reason);
            release(fi, res.eye3, res.eye_velocity3, mc.phase != HookPhase::Embedded);
            alarm(fi, slipped ? "slipped" : "shallow");
        }
    }

    // 6) 積分
    V2 alpha_rod = rod.angular_acceleration(ends.tip_force);
    main_line.integrate(h, line_flow && !main_line.broken ? line_flow_.data() : nullptr);
    rod.integrate(guard(alpha_rod, lim_al), h);

    const FloatBody::PointForce pf[2] = {{main_attach_s, ends.float_force}, {0.0, f_float_bottom}};
    FloatBody::Accel af = fl.compute(pf, 2, h);
    const double f_max = main_line.breaking_load + lower_line.breaking_load;
    V3 acc = guard(af.linear, std::max(lim_a, f_max / fl.axial_mass()));
    V3 ang = guard(af.angular, std::max(lim_al, f_max * fl.total_length / fl.effective_inertia()));
    fl.integrate(acc, ang, h);

    V3 acc_s = sinker.acceleration(f_sinker, u_sinker, h);
    double pull = lower_line.breaking_load;
    for (const auto& s : harisu) pull += s.broken ? 0.0 : s.breaking_load;
    sinker.integrate(guard(acc_s, body_limit(sinker, pull)), h);

    bool flowing = false;
    for (const auto& f : fish) flowing |= f->suction.flow_speed() != 0.0;
    for (int i = 0; i < 2; ++i) {
        BaitHook& b = baits[i];
        if (b.state != BaitState::Free && b.state != BaitState::Detached) continue;
        const Tether& tether = harisu[i];
        // 口から離れたばかりのエサは、流速をここで求める
        V3 u = seg_[i].valid || (!line_flow && b.state == BaitState::Free && !in_mouth[i]) ? u_bait[i] : water_velocity(b.pos);
        M3 grad;
        if (flowing) grad = velocity_gradient(b.pos);
        const bool damped = !tether.broken && b.state == BaitState::Free && has_damp_[i];
        double k_line = damped && !b.has_bait() && tether.tension > 0.0 ? tether.stiffness : 0.0;
        V3 a = b.acceleration(f_bait[i], u, h, flowing ? &grad : nullptr, damped ? &line_damp_[i] : nullptr, k_line);
        b.integrate(guard(a, body_limit(b, tether.broken ? 0.0 : tether.breaking_load)), h);
    }

    for (size_t i = 0; i < fish.size(); ++i) {
        Fish& f = *fish[i];
        FishBody::Accel a = f.body.compute(f.command.v_des, f.command.psi_des, fish_ext_[i]);
        f.body.integrate(guard(a.linear, lim_a), guard(a.angular, lim_al), h);
        wake_.accumulate(f, f.body.last_thrust, h);
    }
    wake_.step(h);
    for (auto& b : baits) {
        V2 at;
        if (b.state == BaitState::Hooked || b.state == BaitState::Foul) attached(b, at, b.pos, b.vel);
    }

    // 7) 口裂の通過（取り込み判定）
    for (size_t i = 0; i < fish.size(); ++i) {
        Fish& f = *fish[i];
        if (f.held || f.hooked) continue;
        const bool sucking = f.suction.flow_speed() > 0.0;
        const double g = f.suction.gape(), w = f.suction.mouth_width();
        for (int k = 0; k < 2; ++k) {
            BaitHook& b = baits[k];
            if (b.state != BaitState::Free) continue;
            V2 s = f.body.to_mouth_frame(f.plane.unpoint(b.pos));
            double s3 = f.plane.offset(b.pos) * mouth_facing(f);
            double& prev = s1_prev_[2 * i + size_t(k)];
            double s1_prev = std::isnan(prev) ? s.x : prev;
            prev = s.x;
            if (!(s1_prev > 0.0 && 0.0 >= s.x) || !sucking) continue;
            const double d = b.size(), a_eff = 0.5 * (g - d), b_eff = 0.5 * (w - d);
            auto inside = [&](double a, double c) { return (s.y / a) * (s.y / a) + (s3 / c) * (s3 / c) < 1.0; };
            V3 e1 = f.plane.vec(f.body.axis()), vm = f.plane.vec(f.body.point_velocity(f.body.mouth()));
            if (a_eff > 0.0 && b_eff > 0.0 && inside(a_eff, b_eff)) {
                b.state = BaitState::InMouth;
                b.holder = &f;
                f.held = &b;
                double ts = p.fish.turn_spread;
                f.yaw_target = f.plane.yaw + (ts > 0.0 ? yaw_rng_.uniform(-ts, ts) : 0.0);
                f.mouth_state = mouths_[size_t(index(&f))].capture(&b, s.y * mouth_facing(f), f.rng);
                f.mouth_state->side = s3;
                f.mouth_state->depth = std::max(-s.x, 1e-4);
                f.mouth_state->depth_rate = std::max(0.0, -dot(b.vel - vm, e1));
                emit(EventKind::Capture, int(i), k);
                break;
            }
            if (inside(0.5 * (g + d), 0.5 * (w + d))) {  // 口唇に当たって入れない
                b.pos += e1 * (1e-5 - s.x);
                double vn = dot(b.vel - vm, e1);
                if (vn < 0.0) b.vel -= e1 * vn;
                prev = 1e-5;
                emit(EventKind::LipBlock, int(i), k);
            }
        }
    }

    // 7b) 目の前でエサが跳ねた: 驚いて離れる
    bool any_busy = false;
    for (const auto& f : fish) any_busy |= f->suction.busy();
    for (size_t i = 0; i < fish.size() && !any_busy; ++i) {
        const Fish& f = *fish[i];
        if (f.hooked || f.held) continue;
        V3 m = f.mouth3();
        for (const auto& b : baits)
            if (b.state == BaitState::Free && norm(b.vel) > p.behavior.spook_speed && norm(b.pos - m) < p.behavior.spook_radius) {
                alarm(int(i), "spooked");
                break;
            }
    }

    // 8) エサの溶解・バラケの粒子
    for (int i = 0; i < 2; ++i) {
        BaitHook& b = baits[i];
        if (b.state != BaitState::Free) continue;
        if (b.dissolve(h)) emit(EventKind::BaitDropped, -1, i);
        if (p.groundbait.enabled && b.particle_fraction > 0.0)
            groundbait.release(b.dissolve_rate * b.particle_fraction * h, b.pos.xy(), b.bait_radius());
    }
    if (p.groundbait.enabled) groundbait.step(h, fish, [this](V2 q) { return water_velocity(rod3(q)).xy(); });

    // 9) 糸切れ
    bool cut = main_line.check_break();
    if (cut | lower_line.check_break()) {
        if (result.empty()) result = "line_break";
        emit(EventKind::LineBreak);
    }
    for (int i = 0; i < 2; ++i) {
        if (!harisu[i].check_break()) continue;
        BaitHook& b = baits[i];
        emit(EventKind::TippetBreak, -1, i);
        if (b.state == BaitState::Hooked || b.state == BaitState::Foul) result = "tippet_break";
        else if (b.state == BaitState::InMouth && result.empty()) result = "tippet_break";
        if (b.holder) {
            b.holder->held = nullptr;
            b.holder->mouth_state.reset();
        }
        b.state = BaitState::Detached;
    }

    // 10) スレ掛かり（簡略）
    for (int i = 0; i < 2; ++i) {
        BaitHook& b = baits[i];
        const double tn = harisu[i].tension;
        if (b.state != BaitState::Free || tn < p.tissue.f_rupture_inf) continue;
        for (size_t k = 0; k < fish.size(); ++k) {
            Fish& f = *fish[k];
            V2 at = f.plane.unpoint(b.pos);
            if (f.hooked || norm(b.pos - f.plane.point(at)) > 0.5 * f.params->fish.body_width || !f.body.contains(at)) continue;
            if (norm(b.pos - f.mouth3()) < f.params->suction.gape_max) continue;
            double v_rel = norm(b.vel - f.plane.vec(f.body.point_velocity(at)));
            if (tn >= rupture_force(v_rel, p.tissue.f_rupture_0, p.tissue.f_rupture_inf, p.tissue.v_sat)) {
                b.state = BaitState::Foul;
                b.holder = &f;
                f.hooked = true;
                attach_to_fish(i, f, at);
                if (result.empty()) result = "foul";
                emit(EventKind::Foul, int(k), i);
                break;
            }
        }
    }
    if (!finite_state()) throw std::runtime_error("物理状態が発散しました（ウキまたはオモリ）");
}

}  // namespace theawase
