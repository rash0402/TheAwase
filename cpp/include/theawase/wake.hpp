// 魚の後流（渦輪）と呼吸の流れ。式と出典は src/theawase/core/wake.py。
#pragma once
#include <vector>

#include "fish.hpp"

namespace theawase {

class WakeField {
  public:
    WakeField() = default;
    WakeField(const WakeParams& w, const FishParams& f, double rho) : p_(w), fp_(f), rho_(rho) {}

    void accumulate(Fish& f, V2 thrust, double h);
    void step(double h);
    V3 ring_velocity(const V3& pt) const;
    /// 点 pt に呼吸が誘起する速度。mouth3・gill3 は respiration_points の値
    struct Breath {
        double q = 0;
        V3 mouth, gill;
    };
    Breath breath(const Fish& f, double t) const;
    V3 breath_velocity(const V3& pt, const Breath& b) const;
    bool enabled() const { return p_.enabled; }

  private:
    struct Ring {
        V3 center, impulse;
        double radius, i0;
    };
    WakeParams p_;
    FishParams fp_;
    double rho_ = 1;
    std::vector<Ring> rings_;
};

}  // namespace theawase
