#include "theawase/suction.hpp"

namespace theawase {
namespace {
double shape_phi(double tau, double alpha) { return tau <= 0.0 ? 0.0 : std::pow(tau * std::exp(1.0 - tau), alpha); }
double smoothstep(double x) {
    x = clampd(x, 0.0, 1.0);
    return x * x * (3.0 - 2.0 * x);
}
}  // namespace

bool Suction::strike(double scale, double gape_scale) {
    if (phase != SuctionPhase::Rest) return false;
    phase = SuctionPhase::Suction;
    t_ = 0.0;
    duration_ = next_duration_;
    scale_ = clampd(scale, 0.0, 1.0);
    gape_scale_ = gape_scale < 0.0 ? scale_ : clampd(gape_scale, 0.0, 1.0);
    return true;
}

bool Suction::expel() {
    if (phase == SuctionPhase::Expel || phase == SuctionPhase::Suction) return false;
    phase = SuctionPhase::Expel;
    t_ = 0.0;
    g_from_ = g_;
    return true;
}

void Suction::step(double dt) {
    t_ += dt;
    switch (phase) {
    case SuctionPhase::Suction: {
        g_ = sp_.gape_rest + gape_scale_ * (sp_.gape_max - sp_.gape_rest) * shape_phi(t_ / sp_.t_peak_gape, sp_.alpha_gape);
        double t_u = sp_.flow_peak_ratio * sp_.t_peak_gape, phi = shape_phi(t_ / t_u, sp_.alpha_flow);
        if (t_ > t_u) phi = sp_.flow_sustain + (1.0 - sp_.flow_sustain) * phi;
        u_ = scale_ * sp_.U_max * phi;
        if (t_ >= duration_) to_closing();
        break;
    }
    case SuctionPhase::Closing: {
        double x = std::min(t_ / sp_.close_time, 1.0), target = holding_ ? hp_.gape_hold : sp_.gape_rest;
        g_ = g_from_ + (target - g_from_) * x;
        u_ = u_from_ * (1.0 - x);
        if (x >= 1.0) {
            phase = holding_ ? SuctionPhase::Hold : SuctionPhase::Rest;
            t_ = 0.0;
        }
        break;
    }
    case SuctionPhase::Expel: {
        g_ = g_from_ + (sp_.gape_max - g_from_) * shape_phi(t_ / (ep_.duration / sp_.flow_peak_ratio), 2.0);
        u_ = -ep_.U_exp * shape_phi(t_ / ep_.duration, 2.0);
        if (t_ >= 3.0 * ep_.duration) {
            holding_ = false;
            to_closing();
        }
        break;
    }
    case SuctionPhase::Hold:
        g_ = hp_.gape_hold;
        u_ = 0.0;
        if (!holding_) to_closing();
        break;
    case SuctionPhase::Rest:
        g_ = sp_.gape_rest;
        u_ = 0.0;
        break;
    }
}

V2 Suction::flow(double a, double rho) const {
    if (u_ == 0.0) return {};
    double g = std::max(g_, 1e-4), r = std::hypot(a, rho), xi = r / g;
    if (xi >= sp_.xi_max) return {};
    double ra = r > 1e-12 ? a / r : 1.0, rr = r > 1e-12 ? rho / r : 0.0;
    double chi = std::pow((1.0 + ra) * 0.5, sp_.angular_exponent), r_reg = 0.25 * g;
    if (r < r_reg) {  // 口元では口軸の向きへ寄せる
        double w = r / r_reg;
        ra = w * ra + (1.0 - w);
        rr = w * rr;
        double n = std::hypot(ra, rr);
        ra /= n;
        rr /= n;
    }
    double s = xi > sp_.window_start ? 1.0 - smoothstep((xi - sp_.window_start) / (sp_.xi_max - sp_.window_start)) : 1.0;
    double mag = u_ * (std::exp(-sp_.kappa * xi) * s) * chi;
    return {-mag * ra, -mag * rr};
}

}  // namespace theawase
