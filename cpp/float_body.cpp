#include "theawase/float_body.hpp"

#include <stdexcept>

namespace theawase {

FloatBody::FloatBody(const FloatParams& p, const EnvParams& env) : p_(p), env_(env) {
    double s = 0.0, r2_prev = 0.0, ms = 0.0;
    bool has_top = false;
    std::vector<double> dens;
    for (const auto& seg : p.segments) {
        int n = std::max(1, int(std::ceil(seg.length / p.slice_length - 1e-9)));
        double ds = seg.length / n;
        if (seg.name == p.top_segment) {
            top_start = s;
            has_top = true;
        }
        for (int j = 0; j < n; ++j) {
            Slice c;
            c.s0 = s + j * ds;
            c.s1 = c.s0 + ds;
            c.ds = c.s1 - c.s0;
            c.r = seg.r_bottom + (seg.r_top - seg.r_bottom) * ((0.5 * (c.s0 + c.s1) - s) / seg.length);
            double r2 = c.r * c.r;
            c.vol = kPi * r2 * c.ds;
            c.end_area = kPi * std::abs(r2 - r2_prev);
            c.added = p.added_mass_coeff_normal * env.rho_w * kPi * r2 * c.ds;
            r2_prev = r2;
            sl_.push_back(c);
            dens.push_back(seg.density);
            mass += seg.density * c.vol;
            ms += seg.density * c.vol * (0.5 * (c.s0 + c.s1));
        }
        s += seg.length;
    }
    if (!has_top) throw std::runtime_error("float.top_segment: " + p.top_segment + " がウキの部位にありません");
    total_length = s;
    top_length = total_length - top_start;
    end_area_top_ = kPi * r2_prev;
    s_com = ms / mass;
    for (size_t i = 0; i < sl_.size(); ++i) {
        double a = 0.5 * (sl_[i].s0 + sl_[i].s1) - s_com;
        inertia += dens[i] * sl_[i].vol * (a * a + sl_[i].ds * sl_[i].ds / 12.0);
    }
}

void FloatBody::place_upright(double tip_y, double x) {
    e = {0.0, 1.0, 0.0};
    w = vel = V3{};
    pos = {x, tip_y - (total_length - s_com), 0.0};
}

double FloatBody::waterline_s() const {
    if (std::abs(e.y) < 1e-9) return std::nan("");
    return s_com - pos.y / e.y;
}

double FloatBody::exposure_length() const {
    double s = waterline_s();
    return std::isfinite(s) ? clampd(total_length - s, 0.0, top_length) : 0.0;
}

FloatBody::Accel FloatBody::compute(const PointForce* forces, int n, double dt) {
    const double rho = env_.rho_w, nu = env_.nu_w;
    V3 force{0.0, -mass * env_.g, 0.0}, torque;
    const V3 wxe = cross(w, e);
    const V3 v_n0 = vel - e * dot(vel, e), wxe_n = wxe - e * dot(wxe, e);
    const double va0 = dot(vel, e), wa = dot(wxe, e);

    double l_sub = 0.0, sub_vol = 0.0, am = 0.0, am_arm = 0.0, rot = 0.0, trans = 0.0;
    double f_last = 0.0, sc_last = 0.0;
    // 1 周目: 水没率と、摩擦係数に要る水没長
    const size_t count = sl_.size();
    thread_local std::vector<double> frac;
    frac.resize(count);
    for (size_t i = 0; i < count; ++i) {
        const Slice& c = sl_[i];
        double y0 = pos.y + (c.s0 - s_com) * e.y, y1 = pos.y + (c.s1 - s_com) * e.y;
        double lo = std::min(y0, y1), span = std::max(y0, y1) - lo;
        double f = span > 1e-12 ? clampd((0.0 - lo) / span, 0.0, 1.0) : (lo < 0.0 ? 1.0 : 0.0);
        frac[i] = f;
        l_sub += c.ds * f;
    }
    l_sub = std::max(l_sub, 1e-3);
    V3 drag, moment;  // moment = Σ (重心からの弧長) × 力。トルクは e × moment
    double buoyancy = 0.0;
    for (size_t i = 0; i < count; ++i) {
        const Slice& c = sl_[i];
        double f = frac[i];
        if (i + 1 == count) f_last = f;
        if (f <= 0.0) continue;
        double lever = (e.y >= 0.0 ? c.s0 + 0.5 * f * c.ds : c.s1 - 0.5 * f * c.ds) - s_com;
        if (i + 1 == count) sc_last = lever;
        double fb = rho * env_.g * c.vol * f;
        buoyancy += fb;
        sub_vol += c.vol * f;
        double af = c.added * f, arm = 0.5 * (c.s0 + c.s1) - s_com;
        am += af;
        am_arm += af * arm * arm;
        // 法線抗力（円柱の直交流）
        V3 vn = v_n0 + wxe_n * lever;
        double sp = norm(vn);
        double k = 0.5 * rho * fluid::cylinder_cd(sp * 2.0 * c.r / nu) * (2.0 * c.r * c.ds * f) * sp;
        rot += k * lever * lever;
        trans += k;
        // 軸方向: 摩擦 + 肩の形状抗力 + 線形の側面減衰
        double va = va0 + wa * lever, ava = std::abs(va);
        double wet = 2.0 * kPi * c.r * c.ds * f;
        double fa = -0.5 * rho * fluid::flat_plate_cf(ava * l_sub / nu) * wet * ava * va;
        if (f > 0.5) fa += -0.5 * rho * p_.end_drag_coeff * c.end_area * ava * va;
        fa += -p_.side_damping_per_area * wet * va;
        V3 fv = e * fa - vn * k;
        drag += fv;
        moment += V3{fv.x, fv.y + fb, fv.z} * lever;
    }
    force.y += buoyancy;
    force += drag;
    torque += cross(e, moment);
    if (f_last >= 1.0) {  // トップの先端まで沈んだとき
        double va = va0 + wa * sc_last;
        force += e * (-0.5 * rho * p_.end_drag_coeff * end_area_top_ * std::abs(va) * va);
    }

    // 喫水線の表面張力と接触線摩擦
    double s_wl = waterline_s(), cap = 0.0;
    V3 r_wl;
    if (std::isfinite(s_wl) && 0.0 < s_wl && s_wl < total_length) {
        size_t i = 0;
        while (i + 1 < count && sl_[i].s1 < s_wl) ++i;
        double perim = 2.0 * kPi * sl_[i].r;
        V3 f{0.0, -env_.surface_tension * perim * std::cos(p_.contact_angle), 0.0};
        f += e * (-p_.contact_line_friction * perim * dot(point_velocity(s_wl), e));
        force += f;
        r_wl = e * (s_wl - s_com);
        torque += cross(r_wl, f);
        cap = env_.surface_tension * perim * p_.meniscus_hysteresis;
    }
    for (int i = 0; i < n; ++i) {
        force += forces[i].f;
        torque += cross(e * (forces[i].s - s_com), forces[i].f);
    }
    double m_n = mass + am, m_a = mass + p_.added_mass_ratio_axial * rho * sub_vol;
    if (cap > 0.0 && dt > 0.0) force += e * clampd(-(dot(force, e) + m_a * dot(vel, e) / dt), -cap, cap);
    double i_eff = inertia + am_arm, fa = dot(force, e);
    m_axial_ = m_a;
    m_normal_ = m_n;
    i_eff_ = i_eff;
    rot_damp_ = rot / i_eff;
    trans_damp_ = trans / m_n;
    return {e * (fa / m_a) + (force - e * fa) / m_n, (torque - e * dot(torque, e)) / i_eff};
}

void FloatBody::integrate(const V3& acc, const V3& alpha, double dt) {
    // 軸に垂直な並進と回転の抗力は陰的に（細いウキは慣性が小さく、陽的だと発散する）
    V3 v_ax = e * dot(vel, e), v_n = vel - v_ax, a_ax = e * dot(acc, e), a_n = acc - a_ax;
    v_n = (v_n + (a_n + v_n * trans_damp_) * dt) / (1.0 + trans_damp_ * dt);
    vel = v_ax + a_ax * dt + v_n;
    pos += vel * dt;
    V3 q = (w + (alpha + w * rot_damp_) * dt) / (1.0 + rot_damp_ * dt);
    w = q - e * dot(q, e);
    double rate = norm(w), ang = rate * dt;
    if (ang > 0.0) {
        V3 k = w / rate;
        V3 r = e * std::cos(ang) + cross(k, e) * std::sin(ang) + k * (dot(k, e) * (1.0 - std::cos(ang)));
        e = r / norm(r);
    }
}

double FloatBody::submerged_volume_upright(double exposure) const {
    double s_wl = total_length - exposure, v = 0.0;
    for (const auto& c : sl_) v += c.vol * clampd((s_wl - c.s0) / c.ds, 0.0, 1.0);
    return v;
}

double FloatBody::sinker_mass_for_exposure(double exposure, const HookParams& hook, int n_hooks, const LineParams& line,
                                           double line_load) const {
    double rho = env_.rho_w;
    double m = (rho * submerged_volume_upright(exposure) - mass - n_hooks * hook.mass * (1.0 - rho / hook.density) -
                line_load / env_.g) / (1.0 - rho / line.sinker_density);
    if (m <= 0.0) throw std::runtime_error("float.exposure_marks_unbaited: 指定のトップ露出ではウキの浮力が不足です");
    return m;
}

double FloatBody::equilibrium_exposure(double hanging) const {
    double target = (mass + hanging) / env_.rho_w, lo = 0.0, hi = top_length;
    if (submerged_volume_upright(0.0) < target) return 0.0;
    if (submerged_volume_upright(hi) > target) return hi;
    for (int i = 0; i < 60; ++i) {
        double mid = 0.5 * (lo + hi);
        (submerged_volume_upright(mid) > target ? lo : hi) = mid;
    }
    return 0.5 * (lo + hi);
}

}  // namespace theawase
