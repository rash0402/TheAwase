#include "theawase/tackle.hpp"

namespace theawase {

V3 PointBody::acceleration(const V3& external, const V3& u, double dt, const M3* grad_u, const LineDamping* line, double line_k) {
    const double rho = env.rho_w, v_disp = volume() * wet;
    V3 total = external;
    if (has_prev_ && dt > 0.0) {
        V3 du = (u - u_prev_) / dt;
        if (grad_u) du += *grad_u * (u - vel);
        total += du * ((1.0 + added_mass_coeff) * rho * v_disp);  // 圧力勾配 + 付加質量の反作用
    }
    u_prev_ = u;
    has_prev_ = true;
    water_velocity = u;
    V3 v_rel = vel - u;
    double sp = norm(v_rel), r = drag_radius();
    double c = wet * (fixed_cd ? 0.5 * rho * *fixed_cd * kPi * r * r * sp
                               : fluid::sphere_drag_coeff(sp, r, rho, env.nu_w, shape_factor));
    if (sp <= 1e-12) c = 0.0;
    drag_force = c * sp;
    total -= v_rel * c;
    total.y -= (mass() - rho * v_disp) * env.g;
    double m = effective_mass(), m_n = m + dt * c;
    if (!line) return total / m_n;
    V3 along = line->t * dot(total, line->t);
    return along / (m_n + dt * dt * line_k) + (total - along) / (m_n + dt * line->c);
}

bool BaitHook::dissolve(double dt) {
    if (bait_volume <= 0.0) {
        dissolve_rate = 0.0;
        return false;
    }
    double rel = norm(vel - water_velocity);
    dissolve_rate = dissolve_factor * bait_p.dissolve_rate * bait_volume * (1.0 + rel / bait_p.dissolve_flow_ref);
    bait_volume -= dissolve_rate * dt;
    if (bait_volume <= 0.0 || bait_diameter() < bait_p.min_diameter) {
        bait_volume = 0.0;
        return true;
    }
    return false;
}

}  // namespace theawase
