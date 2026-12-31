// オモリ・ハリ・エサ（水中の点質量）。式と出典は src/theawase/core/tackle.py。
#pragma once
#include "fluid.hpp"
#include "params_gen.hpp"

namespace theawase {

struct Fish;

struct PointBody {
    V3 pos, vel, water_velocity;
    double wet = 1.0;  // 水中にある割合
    double added_mass_coeff = 0.5, shape_factor = 1.0;
    std::optional<double> fixed_cd;
    double drag_force = 0.0;  // 直近の抗力の大きさ [N]

    virtual ~PointBody() = default;
    virtual double mass() const = 0;
    virtual double volume() const = 0;
    double drag_radius() const { return fluid::sphere_radius(volume()); }
    double effective_mass() const { return mass() + added_mass_coeff * env.rho_w * volume() * wet; }
    void update_wet() { wet = clampd(0.5 - pos.y / (2.0 * std::max(drag_radius(), 1e-4)), 0.0, 1.0); }
    void forget_flow() { has_prev_ = false; }

    struct LineDamping {
        double c = 0;  // 糸の抗力の減衰係数 [kg/s]
        V3 t;          // 糸の向き
    };
    /// 抗力（と、与えられれば糸の抗力・糸のばね）は線形化して陰的に扱う
    V3 acceleration(const V3& external, const V3& u, double dt, const M3* grad_u = nullptr, const LineDamping* line = nullptr,
                    double line_stiffness = 0.0);
    void integrate(const V3& acc, double dt) {
        vel += acc * dt;
        pos += vel * dt;
    }

    EnvParams env;

  protected:
    V3 u_prev_;
    bool has_prev_ = false;
};

struct Sinker : PointBody {
    Sinker() = default;
    Sinker(const LineParams& L, double m, const EnvParams& e) : m_(m), vol_(m / L.sinker_density) {
        env = e;
        added_mass_coeff = L.sinker_added_mass_coeff;
        shape_factor = L.sinker_drag_shape_factor;
    }
    double mass() const override { return m_; }
    double volume() const override { return vol_; }

  private:
    double m_ = 0, vol_ = 0;
};

enum class BaitState { Free, InMouth, Hooked, Foul, Detached };

struct BaitHook : PointBody {
    BaitHook() = default;
    BaitHook(const HookParams& h, const BaitParams& b, bool has, const EnvParams& e) : hook_p(h), bait_p(b) {
        env = e;
        bait_volume = has ? kPi * b.diameter * b.diameter * b.diameter / 6.0 : 0.0;
        added_mass_coeff = b.added_mass_coeff;
        if (!b.use_re_dependent_drag) fixed_cd = b.drag_coeff;
    }
    HookParams hook_p;
    BaitParams bait_p;
    double bait_volume = 0;
    BaitState state = BaitState::Free;
    Fish* holder = nullptr;
    double dissolve_rate = 0, dissolve_factor = 1, particle_fraction = 0;

    double hook_volume() const { return hook_p.mass / hook_p.density; }
    bool has_bait() const { return bait_volume > 0.0; }
    double mass() const override { return hook_p.mass + bait_p.density * bait_volume; }
    double volume() const override { return hook_volume() + bait_volume; }
    double bait_diameter() const { return std::cbrt(6.0 * bait_volume / kPi); }
    double bait_radius() const { return 0.5 * bait_diameter(); }
    double size() const { return has_bait() ? bait_diameter() : hook_p.wire_diameter; }
    void strip_bait() {
        bait_volume = 0.0;
        forget_flow();
    }
    /// 溶解を進める。エサ落ちした瞬間に true
    bool dissolve(double dt);
};

}  // namespace theawase
