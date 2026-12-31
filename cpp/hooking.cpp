#include "theawase/hooking.hpp"

namespace theawase {
namespace {

struct Frame {
    V3 e1, e2, e3, mouth, v_mouth;
    V2 mouth2, e1_2, e2_2;
    V3 world(const V3& v) const { return mouth + dir(v); }
    V3 dir(const V3& v) const { return e1 * v.x + e2 * v.y + e3 * v.z; }
};

Frame mouth_frame(const Fish& f) {
    Frame r;
    r.e1_2 = f.body.axis();
    r.e2_2 = f.body.normal() * mouth_facing(f);
    r.mouth2 = f.body.mouth();
    r.e1 = f.plane.vec(r.e1_2);
    r.e2 = f.plane.vec(r.e2_2);
    r.e3 = cross(r.e1, r.e2);
    r.mouth = f.plane.point(r.mouth2);
    r.v_mouth = f.plane.vec(f.body.point_velocity(r.mouth2));
    if (f.plane.yaw_rate != 0.0) r.v_mouth += f.plane.turn_velocity(r.mouth, f.plane.point(f.body.pos));
    return r;
}

double sq(double x) { return x * x; }
double ellipse_index(const V3& c, double gape, double width) { return sq(c.y / (0.5 * gape)) + sq(c.z / (0.5 * width)); }

/// ハリスが口裂の縁に巻きかかる点。まっすぐ通れるなら false
bool wrap_point(const V3& eye, const V3& t, double gape, double width, V3& q) {
    double a = 0.5 * gape, b = 0.5 * width;
    if (t.x > 1e-9) {
        V3 c = eye + t * (-eye.x / t.x);
        if (sq(c.y / a) + sq(c.z / b) < 1.0) return false;
    }
    double d2 = t.y, d3 = t.z;
    if (std::hypot(d2, d3) < 1e-9) {
        d2 = 1.0;
        d3 = 0.0;
    }
    double s = 1.0 / std::sqrt(sq(d2 / a) + sq(d3 / b));
    q = {0.0, s * d2, s * d3};
    return true;
}

/// 丸い縁に当たった点での、組織へ向かう法線
V3 lip_normal(const V3& c, double gape, double width, double r_lip) {
    double a = 0.5 * gape, b = 0.5 * width, r = std::hypot(c.y, c.z);
    if (r < 1e-12) return {1.0, 0.0, 0.0};
    V3 n = unit({0.0, c.y / (a * a), c.z / (b * b)});
    double eps = r - r / std::max(std::sqrt(ellipse_index(c, gape, width)), 1e-9);
    double sin_a = clampd((r_lip - eps) / r_lip, 0.0, 1.0);
    return unit(V3{std::sqrt(1.0 - sin_a * sin_a), 0.0, 0.0} + n * sin_a);
}

/// 口内のエサから出るハリスの、張力計算用の仮想端点（口裂を通る最短経路, hooking.py の line_end）
void line_end(const Frame& fr, const MouthContents& mc, double gape, const V3& sinker, V3& end, V3& end_v) {
    V3 mouth = fr.mouth + fr.e3 * mc.side;
    V3 eye = mouth - fr.e1 * mc.depth + fr.e2 * mc.lateral, rel = sinker - mouth;
    double s1 = dot(rel, fr.e1), s2 = dot(rel, fr.e2), d = std::max(mc.depth, 1e-6);
    double eta = clampd(mc.lateral + (s2 - mc.lateral) * d / (d + std::abs(s1)), -0.5 * gape, 0.5 * gape);
    V3 a = mouth + fr.e2 * eta, r1 = a - eye;
    double l1 = norm(r1), l1_dot = l1 > 1e-12 ? mc.depth_rate * dot(fr.e1, r1) / l1 : mc.depth_rate;
    V3 u = unit(sinker - a);
    end = a - u * l1;
    end_v = fr.v_mouth - u * l1_dot;
}

}  // namespace

const char* contact_site(const MouthContents& mc, double gape, double width) {
    switch (mc.contact) {
    case Contact::None: return "";
    case Contact::Wall: return "wall";
    case Contact::Throat: return "throat";
    case Contact::Lip: break;
    }
    double u = mc.contact_point.y / std::max(0.5 * gape, 1e-9), v = mc.contact_point.z / std::max(0.5 * width, 1e-9);
    if (std::abs(v) > std::abs(u)) return "corner";
    return u > 0.0 ? "upper" : "lower";
}

MouthContents MouthModel::capture(BaitHook* bait, double s2, Rng& rng) const {
    MouthContents mc;
    mc.roll = rng.uniform(0.0, 2.0 * kPi);
    mc.bait = bait;
    mc.depth = std::max(0.5 * bait->size(), 1e-4);
    mc.lateral = s2;
    return mc;
}

void MouthModel::point_offset(const V3& t_in, double roll, V3& delta, V3& d_p) const {
    const HookParams& h = p_.hook;
    V3 e_s = -t_in, e2{0.0, 1.0, 0.0}, u = e2 - e_s * dot(e2, e_s);
    if (norm(u) < 1e-6) {
        V3 e3{0.0, 0.0, 1.0};
        u = e3 - e_s * dot(e3, e_s);
    }
    u = unit(u);
    V3 e_n = u * std::cos(roll) + cross(e_s, u) * std::sin(roll);
    delta = e_s * (h.shank_length - h.point_length) + e_n * h.gap;
    d_p = e_s * -std::cos(h.point_angle) - e_n * std::sin(h.point_angle);
}

bool MouthModel::cavity_blocks(const MouthContents& mc, const V3& eye, const V3& delta) const {
    double back = p_.suction.cavity_length;
    if (mc.in_throat) back = std::max(back, swallow_target(*mc.bait));
    double deep = std::min(eye.x, eye.x + delta.x), deep_old = std::min(mc.eye.x, mc.eye.x + delta.x);
    if (deep < -back && deep < deep_old) return true;
    if (eye.x >= 0.0) return false;
    double r = std::hypot(eye.y, eye.z), r_old = std::hypot(mc.eye.y, mc.eye.z);
    return r > p_.suction.cavity_radius && r > r_old;
}

// -- 段階 1・5: エサごと口腔内（飲み込みを含む） ------------------------------------
MouthStepResult MouthModel::step_embedded(const Fish& fish, MouthContents& mc, Tether& tether, const V3& sp3, const V3& sv3, double dt) const {
    const CoreParams& p = p_;
    const Suction& suction = fish.suction;
    const Frame fr = mouth_frame(fish);
    BaitHook& b = *mc.bait;
    const bool hold = suction.phase == SuctionPhase::Hold;
    V3 vend, vend_v;
    line_end(fr, mc, suction.gape(), sp3, vend, vend_v);
    V3 f_sinker = tether.force_on_a(sp3, sv3, vend, vend_v);
    double t_mag = tether.tension;
    mc.peak_tension = std::max(mc.peak_tension, t_mag);

    // 管内一様流による深さ方向の運動（奥向き正）
    double rho = p.env.rho_w, vol = b.volume(), size = b.size(), u_in = suction.cavity_flow();
    double du = mc.has_u_prev ? (u_in - mc.u_in_prev) / dt : 0.0;
    mc.u_in_prev = u_in;
    mc.has_u_prev = true;
    double v_rel = mc.depth_rate - u_in;
    double f = (1.0 + b.added_mass_coeff) * rho * vol * du;
    f -= fluid::sphere_drag_coeff(std::abs(v_rel), b.drag_radius(), rho, p.env.nu_w) * v_rel;
    if (hold) f -= p.suction.cavity_wall_damping * mc.depth_rate;
    f -= t_mag;
    f += (b.mass() - rho * vol) * p.env.g * fr.e1.y;
    mc.depth_rate += f / (b.mass() + b.added_mass_coeff * rho * vol) * dt;
    double swallow_to = swallow_target(b);
    if (mc.transporting && hold) {  // 飲み込み: 咽頭がエサを一定の速さで奥へ運ぶ
        mc.depth_rate = p.throat.transport_speed;
        if (mc.depth + mc.depth_rate * dt >= swallow_to) {
            mc.depth_rate = (swallow_to - mc.depth) / dt;
            mc.transporting = false;
            mc.in_throat = p.throat.enabled;
        }
    } else {
        mc.transporting = false;
    }
    mc.depth += mc.depth_rate * dt;

    double back = mc.in_throat || mc.transporting ? swallow_to : p.suction.cavity_length - 0.5 * size;
    if (mc.depth > back) {
        mc.depth = back;
        mc.depth_rate = std::min(mc.depth_rate, 0.0);
    }
    double g = suction.gape();
    mc.clamped_front = false;
    MouthStepResult res;
    auto stop_at = [&mc](double front) {
        if (mc.depth >= front) return;
        mc.depth = front;
        mc.depth_rate = std::max(mc.depth_rate, 0.0);
        mc.clamped_front = true;
    };
    if (mc.in_throat) {  // 喉の狭まり: 閉口保持中はエサが狭まりより前へ戻れない
        if (hold && size > p.throat.slit_height) stop_at(p.suction.cavity_length + 0.5 * size);
        else if (mc.depth < p.suction.cavity_length) mc.in_throat = false;
    }
    if (!mc.in_throat) {
        if (size > g) {  // 閉じる唇がエサを押し込む深さ（連続に増える）
            double g_h = p.hold.gape_hold, x = size > g_h ? clampd((g - g_h) / (size - g_h), 0.0, 1.0) : 0.0;
            stop_at(0.5 * size * std::sqrt(1.0 - x * x));
        } else if (mc.depth < 0.0) {
            res.outcome = MouthOutcome::Expelled;
        }
    }

    res.eye3 = fr.mouth - fr.e1 * mc.depth + fr.e2 * mc.lateral + fr.e3 * mc.side;
    res.eye_velocity3 = fr.v_mouth - fr.e1 * mc.depth_rate;
    res.eye = fr.mouth2 - fr.e1_2 * mc.depth + fr.e2_2 * mc.lateral;
    res.sinker_force = f_sinker;
    V2 f_fish = fish.plane.to_plane(-f_sinker);
    res.fish_forces.push_back({fr.mouth2, f_fish});

    // 張力がエサ保持力を超えるとハリがエサから抜ける（口唇でエサが止まっているとき）
    if (res.outcome == MouthOutcome::None && mc.clamped_front) {
        int n = std::max(1, int(std::ceil(dt / p.sim.dt_strike - 1e-9)));
        double h = dt / n;
        for (int k = 1; k <= n; ++k) {
            double tau = k * h;
            V3 dvec = sp3 + sv3 * tau - (vend + vend_v * tau);
            double d = norm(dvec), rate = d > 1e-12 ? dot(sv3 - vend_v, dvec / d) : 0.0;
            if (tether.tension_from(d, rate) > b.bait_p.hook_hold_force) {
                mc.phase = HookPhase::Sliding;
                mc.eye = {-mc.depth, mc.lateral, mc.side};
                mc.lam_rate = 0.0;
                double rest = dt - (k - 1) * h, wa = (dt - rest) / dt, wb = rest / dt;
                MouthStepResult sub = step_hook(fish, mc, tether, sp3 + sv3 * (dt - rest), sv3, rest);
                sub.sinker_force = f_sinker * wa + sub.sinker_force * wb;
                for (auto& e : sub.fish_forces) e.f *= wb;
                sub.fish_forces.push_back({fr.mouth2, f_fish * wa});
                return sub;
            }
        }
    }
    return res;
}

// -- 段階 2〜4: ハリの移動・接触・穿刺 -----------------------------------------------
MouthStepResult MouthModel::step_hook(const Fish& fish, MouthContents& mc, Tether& tether, const V3& sinker_pos, const V3& sinker_vel, double dt) const {
    const CoreParams& p = p_;
    const HookParams& hp = p.hook;
    const TissueParams& tp = p.tissue;
    const ThroatParams& thr = p.throat;
    const Suction& suction = fish.suction;
    const Frame fr = mouth_frame(fish);
    const double g = suction.gape(), w = suction.mouth_width(), x_t = p.suction.cavity_length;
    const double hook_volume = hp.mass / hp.density, m_h = hp.mass + 0.5 * p.env.rho_w * hook_volume;
    const double r_h = fluid::sphere_radius(hook_volume);
    const int n_sub = std::max(1, int(std::ceil(dt / p.sim.dt_strike - 1e-9)));
    const double h = dt / n_sub;
    V3 f_sink, f_bend, f_tissue;
    MouthStepResult res;
    double t_mag = 0.0;

    const V3 t_hat = unit(sinker_pos - fr.world(mc.eye)), t_m{dot(t_hat, fr.e1), dot(t_hat, fr.e2), dot(t_hat, fr.e3)};
    V3 q;
    bool bent = false;  // ハリスが縁 q で折れ曲がっているか
    if (mc.eye.x < 0.0) {
        if (thr.enabled && mc.eye.x < -x_t) {  // 目が喉の狭まりより奥
            const V3 off{x_t, 0.0, 0.0};
            bent = wrap_point(mc.eye + off, t_m, thr.slit_height, thr.slit_width, q);
            q -= off;
        } else {
            bent = wrap_point(mc.eye, t_m, g, w, q);
        }
        if (mc.phase == HookPhase::Sliding) mc.t_in = bent ? unit(q - mc.eye) : unit(t_m);
    }
    V3 delta_off, d_p;
    point_offset(mc.t_in, mc.roll, delta_off, d_p);
    const V3 tin_w = fr.dir(mc.t_in), q_w = fr.world(q);
    // ハリのまわりの水の、口に対する t_in 方向の速度（口内は口腔の流れ、口の外は静水）
    const double u_w = mc.eye.x < 0.0 ? -suction.cavity_flow() * mc.t_in.x : -dot(fr.v_mouth, tin_w);

    int i = 0;
    for (; i < n_sub; ++i) {
        V3 eye_w = fr.world(mc.eye) + fr.v_mouth * (i * h), sp = sinker_pos + sinker_vel * (i * h), uvec, u_eye;
        double d, rate;
        if (!bent) {
            V3 dvec = sp - eye_w;
            d = norm(dvec);
            uvec = u_eye = d > 1e-12 ? dvec / d : t_hat;
            rate = dot(sinker_vel - (fr.v_mouth + tin_w * mc.lam_rate), uvec);
        } else {  // 糸は縁で折れても摩擦なしで滑る。張力は経路の長さで決める
            V3 q_now = q_w + fr.v_mouth * (i * h), dvec = sp - q_now, inner = q_now - eye_w;
            double d_out = norm(dvec), d_in = norm(inner);
            d = d_out + d_in;
            uvec = d_out > 1e-12 ? dvec / d_out : t_hat;
            u_eye = d_in > 1e-12 ? inner / d_in : tin_w;
            rate = dot(sinker_vel - fr.v_mouth, uvec) - mc.lam_rate * dot(tin_w, u_eye);
        }
        t_mag = tether.tension_from(d, rate);
        double drive = t_mag * std::max(dot(u_eye, tin_w), 0.0), resist = 0.0;
        if (mc.phase == HookPhase::Deform || mc.phase == HookPhase::Cutting) resist = mc.c_p * mc.f_t;
        // 切断相で駆動が切断抵抗に届かなければ静止（静摩擦）
        bool stuck = mc.phase == HookPhase::Cutting && mc.lam_rate <= 0.0 &&
                     drive * mc.c_p <= tp.cutting_force + tp.friction_per_depth * mc.z;
        if (stuck) {
            mc.lam_rate = 0.0;
            resist = drive;
        }
        if (mc.phase == HookPhase::Sliding) {
            double v = mc.lam_rate - u_w;
            resist = fluid::sphere_drag_coeff(std::abs(v), r_h, p.env.rho_w, p.env.nu_w) * v;
        }
        mc.lam_rate += (drive - resist) / m_h * h;
        double step = mc.lam_rate * h;
        if (mc.phase == HookPhase::Sliding && step < 0.0 && cavity_blocks(mc, mc.eye + mc.t_in * step, delta_off))
            mc.lam_rate = step = 0.0;
        V3 pt_prev = mc.eye + delta_off;
        mc.eye += mc.t_in * step;
        V3 pt = mc.eye + delta_off;
        f_sink -= uvec * t_mag;
        f_bend += uvec * t_mag - tin_w * drive;
        mc.peak_tension = std::max(mc.peak_tension, t_mag);

        if (mc.phase == HookPhase::Sliding) {
            Contact kind = Contact::None;
            V3 c, n_t;
            double radial = std::hypot(pt.y, pt.z);
            if (thr.enabled && pt_prev.x < -x_t && -x_t <= pt.x) {
                c = pt_prev + (pt - pt_prev) * ((-x_t - pt_prev.x) / (pt.x - pt_prev.x));
                if (ellipse_index(c, thr.slit_height, thr.slit_width) >= lip_threshold(thr.slit_height, thr.slit_width)) {
                    kind = Contact::Throat;
                    n_t = lip_normal(c, thr.slit_height, thr.slit_width, thr.edge_radius);
                }
            } else if (thr.enabled && pt.x < -x_t) {
                // 狭まりより奥（食道側）は壁の判定をしない
            } else if (pt.x < 0.0 && radial >= p.suction.cavity_radius && !mc.wall_slipped) {
                kind = Contact::Wall;
                c = pt;
                n_t = {0.0, pt.y / radial, pt.z / radial};
            } else if (pt_prev.x < 0.0 && 0.0 <= pt.x) {
                c = pt_prev + (pt - pt_prev) * (-pt_prev.x / (pt.x - pt_prev.x));
                if (ellipse_index(c, g, w) >= lip_threshold(g, w)) {
                    kind = Contact::Lip;
                    n_t = lip_normal(c, g, w, tp.lip_radius);
                } else {
                    res.outcome = MouthOutcome::Slipped;
                    mc.slip_reason = "through";
                }
            }
            if (mc.eye.x > 0.0 && pt.x > 0.0 && res.outcome == MouthOutcome::None && kind == Contact::None) {
                res.outcome = MouthOutcome::Slipped;
                mc.slip_reason = "through";
            }
            if (kind != Contact::None) {
                double cos_b = dot(d_p, n_t), beta = std::acos(clampd(cos_b, -1.0, 1.0)), c_p = dot(mc.t_in, d_p);
                if (c_p <= 0.0 || std::tan(beta) > hp.mu_point || cos_b <= 0.0) {
                    if (kind == Contact::Wall) {
                        mc.wall_slipped = true;
                    } else if (kind == Contact::Lip) {
                        res.outcome = MouthOutcome::Slipped;
                        mc.slip_reason = "lip_slide";
                    }
                } else {
                    mc.phase = HookPhase::Deform;
                    mc.contact = kind;
                    mc.contact_point = c;
                    mc.c_p = c_p;
                    mc.delta = mc.delta_rate = mc.f_v = mc.f_t = 0.0;
                }
            }
            if (res.outcome != MouthOutcome::None) break;
            continue;
        }

        // 接触中: 組織の変形・破断・切断
        mc.delta_rate = mc.c_p * mc.lam_rate;
        if (mc.phase == HookPhase::Deform) {
            mc.delta += mc.delta_rate * h;
            mc.f_v += (tp.k_dynamic * mc.delta_rate - mc.f_v / tp.tau_s) * h;
            mc.f_t = std::max(0.0, tp.k_static_1 * mc.delta + tp.k_static_2 * mc.delta * mc.delta + mc.f_v);
            if (mc.delta < 0.0) {
                mc.phase = HookPhase::Sliding;
                mc.f_t = 0.0;
            } else if (mc.f_t >= rupture_force(mc.delta_rate, tp.f_rupture_0, tp.f_rupture_inf, tp.v_sat)) {
                mc.phase = HookPhase::Cutting;
                mc.rupture_speed = mc.delta_rate;
                mc.z = 0.0;
            }
            if (mc.contact == Contact::Lip && ellipse_index(mc.contact_point, g, w) < lip_threshold(g, w)) {
                res.outcome = MouthOutcome::Slipped;  // 口が開いて、ハリ先が口裂の内側に入った
                mc.slip_reason = "opened";
                break;
            }
        } else {
            mc.z = std::max(0.0, mc.z + mc.delta_rate * h);
            mc.f_t = tp.cutting_force + tp.friction_per_depth * mc.z;
            if (mc.z >= hp.seat_depth) {
                mc.phase = HookPhase::Seated;
                res.outcome = MouthOutcome::Hooked;
                break;
            }
            if (t_mag < tp.cutting_force) {
                mc.low_tension_time += h;
                if (mc.low_tension_time >= tp.shallow_timeout) {
                    res.outcome = MouthOutcome::Shallow;
                    break;
                }
            } else {
                mc.low_tension_time = 0.0;
            }
        }
        f_tissue += fr.dir(d_p) * (stuck ? drive / mc.c_p : mc.f_t);
    }

    const double n_done = std::min(i, n_sub - 1) + 1;
    tether.tension = t_mag;
    tether.peak_tension = std::max(tether.peak_tension, t_mag);
    const FishPlane& pl = fish.plane;
    res.sinker_force = f_sink / n_done;
    res.fish_forces.push_back({fr.mouth2, pl.to_plane(f_bend / n_done)});
    if (mc.phase == HookPhase::Deform || mc.phase == HookPhase::Cutting || mc.phase == HookPhase::Seated)
        res.fish_forces.push_back({pl.unpoint(fr.world(mc.contact_point)), pl.to_plane(f_tissue / n_done)});
    res.eye3 = fr.world(mc.eye);
    res.eye_velocity3 = fr.v_mouth + tin_w * mc.lam_rate;
    res.eye = pl.unpoint(res.eye3);
    return res;
}

}  // namespace theawase
