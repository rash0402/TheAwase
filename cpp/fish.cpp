#include "theawase/fish.hpp"

namespace theawase {

FishBody::FishBody(const FishParams& p, const EnvParams& env) : p_(p), rho_(env.rho_w), m_eff_(p.mass * (1.0 + p.added_mass_coeff)) {
    sphere_radius = std::cbrt(3.0 * (kPi / 6.0 * p.length * p.body_depth * p.body_width) / (4.0 * kPi));
}

FishBody::Accel FishBody::compute(V2 v_des, double psi_des, const std::vector<ExtForce>& ext) {
    V2 drag = vel * (-0.5 * rho_ * p_.drag_coeff * p_.frontal_area * hyp(vel));
    V2 thrust = (v_des - vel) * (m_eff_ * p_.velocity_gain) - drag;  // 目標速度への追従＋抵抗の打ち消し（飽和）
    double n = hyp(thrust);
    if (n > p_.thrust_max) thrust *= p_.thrust_max / n;
    double err = std::atan2(std::sin(psi_des - psi_), std::cos(psi_des - psi_));
    double tau_th = p_.yaw_inertia * (p_.heading_kp * err - p_.heading_kd * omega) + p_.yaw_damping * omega;
    tau_th = clampd(tau_th, -p_.torque_max, p_.torque_max);
    last_thrust = thrust;
    V2 force = thrust + drag;
    double tau = tau_th - p_.yaw_damping * omega;
    for (const auto& e : ext) {
        force += e.f;
        V2 r = e.at - pos;
        tau += r.x * e.f.y - r.y * e.f.x;
    }
    return {force / m_eff_, tau / p_.yaw_inertia};
}

}  // namespace theawase
