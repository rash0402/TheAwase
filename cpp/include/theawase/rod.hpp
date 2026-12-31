// 竿: 擬似剛体モデル（3D）。式と出典は src/theawase/core/rod.py。
#pragma once
#include "fluid.hpp"
#include "params_gen.hpp"

namespace theawase {

class Rod {
  public:
    Rod() = default;
    Rod(const RodParams& p, const LineParams& L, const EnvParams& env);

    V3 pivot, pivot_vel;
    double hand_angle = 0, hand_rate = 0, hand_yaw = 0, hand_yaw_rate = 0;
    double beta = 0, beta_dot = 0, psi = 0, psi_dot = 0;

    void set_hand(const V3& pivot_, double angle, const V3& vel, double rate, double yaw, double yaw_rate) {
        pivot = pivot_;
        hand_angle = angle;
        pivot_vel = vel;
        hand_rate = rate;
        hand_yaw = yaw;
        hand_yaw_rate = yaw_rate;
    }
    V3 hinge() const { return pivot + dir(hand_angle, hand_yaw) * root_; }
    V3 hinge_velocity() const {
        return pivot_vel + (d_de(hand_angle, hand_yaw) * hand_rate + d_da(hand_angle, hand_yaw) * hand_yaw_rate) * root_;
    }
    V3 tip() const { return hinge() + dir(beta, psi) * radius_; }
    V3 tip_velocity() const { return hinge_velocity() + (d_de(beta, psi) * beta_dot + d_da(beta, psi) * psi_dot) * radius_; }
    double bend() const { return beta - hand_angle; }

    V2 angular_acceleration(const V3& tip_force) const;
    void integrate(V2 alpha, double dt);

  private:
    static V3 dir(double e, double a) { return {std::cos(e) * std::cos(a), std::sin(e), std::cos(e) * std::sin(a)}; }
    static V3 d_de(double e, double a) { return {-std::sin(e) * std::cos(a), std::cos(e), -std::sin(e) * std::sin(a)}; }
    static V3 d_da(double e, double a) { return {-std::cos(e) * std::sin(a), 0.0, std::cos(e) * std::cos(a)}; }
    V2 water_torque() const;

    RodParams p_;
    double rho_w_ = 0, nu_w_ = 1e-6, cd_a_ = 0, cd_b_ = 0, cd_const_ = 1.2;
    bool white_ = true;
    double radius_ = 0, root_ = 0, inertia_ = 0, k_ = 0, c_ = 0;
    V3 hinge_v_;
};

}  // namespace theawase
