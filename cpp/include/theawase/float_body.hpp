// ウキ: スライスで浮力・抗力・付加質量を積算する軸対称の 3D 剛体。式と出典は src/theawase/core/float_body.py。
// 末尾の 3 つの関数は仕掛けの静的設計（rig_design.py）。
#pragma once
#include <vector>

#include "fluid.hpp"
#include "params_gen.hpp"

namespace theawase {

class FloatBody {
  public:
    FloatBody() = default;
    FloatBody(const FloatParams& p, const EnvParams& env);

    V3 pos, vel, e{0.0, 1.0, 0.0}, w;
    double mass = 0, s_com = 0, inertia = 0, total_length = 0, top_start = 0, top_length = 0;

    V3 point(double s) const { return pos + e * (s - s_com); }
    V3 point_velocity(double s) const { return vel + cross(w, e * (s - s_com)); }
    double phi() const { return std::atan2(-e.x, e.y); }
    void place_upright(double tip_y, double x);
    double waterline_s() const;
    double exposure_length() const;
    double exposure_marks() const { return exposure_length() / p_.mark_spacing; }

    struct PointForce {
        double s;
        V3 f;
    };
    struct Accel {
        V3 linear, angular;
    };
    Accel compute(const PointForce* forces, int n, double dt);
    void integrate(const V3& acc, const V3& alpha, double dt);

    double axial_mass() const { return m_axial_ > 0 ? m_axial_ : mass; }
    double normal_mass() const { return m_normal_ > 0 ? m_normal_ : mass; }
    double effective_inertia() const { return i_eff_ > 0 ? i_eff_ : inertia; }

    double submerged_volume_upright(double exposure) const;
    double sinker_mass_for_exposure(double exposure, const HookParams& hook, int n_hooks, const LineParams& line, double line_load) const;
    double equilibrium_exposure(double hanging_apparent_mass) const;

  private:
    struct Slice {
        double s0, s1, ds, r, vol, end_area, added;
    };
    FloatParams p_;
    EnvParams env_;
    std::vector<Slice> sl_;
    double end_area_top_ = 0;
    double m_axial_ = 0, m_normal_ = 0, i_eff_ = 0, rot_damp_ = 0, trans_damp_ = 0;
};

}  // namespace theawase
