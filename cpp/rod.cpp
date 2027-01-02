#include "theawase/rod.hpp"

namespace theawase {

Rod::Rod(const RodParams& p, const LineParams& L, const EnvParams& env)
    : p_(p), rho_w_(env.rho_w), nu_w_(env.nu_w), cd_a_(L.main_cd_coeff), cd_b_(L.main_cd_exponent),
      cd_const_(L.normal_drag_coeff), white_(L.main_cd_white_floor) {
    radius_ = p.prbm_gamma * p.length;
    root_ = (1.0 - p.prbm_gamma) * p.length;
    inertia_ = p.tip_mass_eq * radius_ * radius_;
    double wn = 2.0 * kPi * p.f1;
    k_ = inertia_ * wn * wn;
    c_ = 2.0 * p.zeta * inertia_ * wn;
    pivot = {p.pivot[0], p.pivot[1], 0.0};
    hand_angle = beta = p.angle;
}

V2 Rod::angular_acceleration(const V3& F) const {
    double q_b = radius_ * dot(F, d_de(beta, psi)), q_s = radius_ * dot(F, d_da(beta, psi));
    double c2 = std::max(std::cos(beta) * std::cos(beta), 1e-3);
    V2 w = water_torque();
    double tau_b = -k_ * (beta - hand_angle) - c_ * (beta_dot - hand_rate);
    double tau_s = c2 * (-k_ * (psi - hand_yaw) - c_ * (psi_dot - hand_yaw_rate));
    return {(tau_b + q_b + w.x) / inertia_, (tau_s + q_s + w.y) / (inertia_ * c2)};
}

V2 Rod::water_torque() const {
    double d = p_.tip_diameter;
    if (rho_w_ <= 0.0 || d <= 0.0) return {};
    V3 h = hinge(), e = dir(beta, psi);
    if (h.y + radius_ * e.y >= 0.0 || e.y == 0.0) return {};
    double s0 = h.y <= 0.0 ? 0.0 : std::min(radius_, -h.y / e.y);  // 水面を横切る位置
    if (s0 >= radius_) return {};
    int n = std::max(int(p_.water_drag_points), 1);
    double ds = (radius_ - s0) / n;
    V3 db = d_de(beta, psi), da = d_da(beta, psi), hv = hinge_velocity(), w = db * beta_dot + da * psi_dot;
    V2 q;
    for (int i = 0; i < n; ++i) {
        double s = s0 + (i + 0.5) * ds;
        V3 v = hv + w * s, vn = v - e * dot(v, e);
        double sp = norm(vn);
        double cd = cd_a_ > 0.0 ? fluid::line_cd(clampd(sp * d / nu_w_, 1.0, 1.0e4), cd_a_, cd_b_, white_) : cd_const_;
        V3 df = vn * (-0.5 * rho_w_ * (cd * d * sp * ds));
        q.x += s * dot(df, db);
        q.y += s * dot(df, da);
    }
    return q;
}

void Rod::integrate(V2 a, double dt) {
    V3 hv = hinge_velocity(), dv = hv - hinge_v_;
    hinge_v_ = hv;
    if (dv.x != 0.0 || dv.y != 0.0 || dv.z != 0.0) {  // ヒンジの加速による慣性力の力積
        double c2 = std::max(std::cos(beta) * std::cos(beta), 1e-3);
        double b = dot(dv, d_de(beta, psi)) / radius_, s = dot(dv, d_da(beta, psi)) / (radius_ * c2);
        beta_dot -= b;
        psi_dot -= s;
    }
    beta_dot += a.x * dt;
    beta += beta_dot * dt;
    psi_dot += a.y * dt;
    psi += psi_dot * dt;
}

}  // namespace theawase
