// バラケの粒子系。式と出典は src/theawase/core/groundbait.py。
#pragma once
#include <functional>
#include <memory>
#include <optional>
#include <vector>

#include "fish.hpp"

namespace theawase {

class Groundbait {
  public:
    struct Parcel {
        V2 pos;
        double fall_speed = 0, soluble = 0, origin_y = 0;
        bool alive = false;
    };
    Groundbait() = default;
    Groundbait(const GroundbaitParams& p, const EnvParams& env, Rng rng) : p_(p), env_(env), rng_(rng), parcels_(size_t(p.max_parcels)) {}

    void release(double volume, V2 at, double radius);
    void step(double dt, const std::vector<std::unique_ptr<Fish>>& fish, const std::function<V2(V2)>& water);
    /// 点 pt での匂いの湧き出しの和 Σ q/(4πD r)·exp(−r/ℓ)
    double scent_at(V2 pt, const ScentParams& s) const;
    std::optional<V2> nearest_to(V2 pt, double radius, V2 prefer) const;
    const std::vector<Parcel>& parcels() const { return parcels_; }

  private:
    GroundbaitParams p_;
    EnvParams env_;
    Rng rng_;
    std::vector<Parcel> parcels_;
    double pending_ = 0, acc_t_ = 0;
};

}  // namespace theawase
