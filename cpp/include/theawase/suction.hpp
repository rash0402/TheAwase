// 吸い込みの口の運動と流れ場。式と出典は src/theawase/core/fish/suction.py。
#pragma once
#include "params_gen.hpp"
#include "vec.hpp"

namespace theawase {

enum class SuctionPhase { Rest, Suction, Closing, Hold, Expel };

class Suction {
  public:
    Suction() = default;
    Suction(const SuctionParams& sp, const HoldParams& hp, const ExpelParams& ep)
        : sp_(sp), hp_(hp), ep_(ep), g_(sp.gape_rest), g_from_(sp.gape_rest), next_duration_(sp.duration), duration_(sp.duration) {}

    SuctionPhase phase = SuctionPhase::Rest;

    /// gape_scale < 0 なら開口も scale 倍にする
    bool strike(double scale, double gape_scale);
    bool expel();
    /// 吸い込みの始まりから口を閉じ終わるまで [s]。次の吸い込みから効く
    void set_intake_time(double seconds) { next_duration_ = seconds - sp_.close_time; }
    void set_holding(bool h) { holding_ = h; }
    void step(double dt);

    bool busy() const { return phase == SuctionPhase::Suction || phase == SuctionPhase::Closing || phase == SuctionPhase::Expel; }
    double gape() const { return g_; }
    double mouth_width() const { return sp_.mouth_width.value_or(sp_.gape_max); }
    double flow_speed() const { return u_; }
    double protrusion() const { return sp_.protrusion_max * clampd((g_ - sp_.gape_rest) / (sp_.gape_max - sp_.gape_rest), 0.0, 1.0); }
    double cavity_flow() const { return u_ * (kPi * g_ * mouth_width() / 4.0) / (kPi * sp_.cavity_radius * sp_.cavity_radius); }
    double reach() const { return sp_.xi_max * std::max(g_, 1e-4); }
    /// 口から見た点 rel（口軸に沿う a, 口軸からの距離 rho）での流速の (口軸, 動径) 成分
    V2 flow(double a, double rho) const;

  private:
    void to_closing() {
        phase = SuctionPhase::Closing;
        t_ = 0.0;
        g_from_ = g_;
        u_from_ = u_;
    }
    SuctionParams sp_;
    HoldParams hp_;
    ExpelParams ep_;
    double t_ = 0, g_ = 0, u_ = 0, g_from_ = 0, u_from_ = 0, scale_ = 1, gape_scale_ = 1, next_duration_ = 0, duration_ = 0;
    bool holding_ = false;
};

}  // namespace theawase
