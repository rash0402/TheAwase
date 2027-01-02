// 張力だけを伝える糸（Tether）と、沈む多リンクの道糸（SinkingLine）。
// 式と出典は src/theawase/core/line.py, mainline.py。
#pragma once
#include <vector>

#include "fluid.hpp"
#include "params_gen.hpp"

namespace theawase {

struct Tether {
    double rest_length = 0, stiffness = 0, damping = 0, breaking_load = 0, diameter = 0;
    bool broken = false;
    double tension = 0, peak_tension = 0;

    static Tether make(double E, double diameter, double rest, double zeta, double mu, double breaking) {
        Tether t;
        t.rest_length = rest;
        t.stiffness = E * kPi * (0.5 * diameter) * (0.5 * diameter) / rest;
        t.damping = 2.0 * zeta * std::sqrt(t.stiffness * mu);
        t.breaking_load = breaking;
        t.diameter = diameter;
        return t;
    }
    double tension_from(double d, double rate) const {
        double ext = d - rest_length;
        if (broken || ext <= 0.0) return 0.0;
        return std::max(0.0, stiffness * ext + damping * rate);
    }
    /// 端 a に働く力（b へ向かう向き）
    V3 force_on_a(const V3& pa, const V3& va, const V3& pb, const V3& vb) {
        tension = 0.0;
        if (broken) return {};
        V3 r = pb - pa;
        double d = norm(r);
        if (d - rest_length <= 0.0 || d < 1e-12) return {};
        V3 u = r / d;
        double t = stiffness * (d - rest_length) + damping * dot(vb - va, u);
        if (t <= 0.0) return {};
        tension = t;
        peak_tension = std::max(peak_tension, t);
        return u * t;
    }
    bool check_break() {
        if (broken || !(tension > breaking_load)) return false;
        broken = true;
        tension = 0.0;
        return true;
    }
};

class SinkingLine {
  public:
    SinkingLine() = default;
    /// path: ウキ足 → … → 竿先の折れ線。自然長はその長さにする
    SinkingLine(const LineParams& L, const EnvParams& env, const std::vector<V3>& path);

    double stiffness = 0, breaking_load = 0;
    double tension = 0, tip_tension = 0, peak_tension = 0;
    bool broken = false;
    std::vector<V3> x, v;  // 内部の質点（ウキ足 → 竿先）

    struct Ends {
        V3 float_force, tip_force;
    };
    Ends prepare(const V3& pa, const V3& va, const V3& pb, const V3& vb, double h);
    /// flow: 質点ごとの水の速度（nullptr なら静水）
    void integrate(double h, const V3* flow);
    bool check_break() {
        if (broken || !(std::max(tension, tip_tension) > breaking_load)) return false;
        broken = true;
        tension = tip_tension = 0.0;
        return true;
    }

  private:
    int n_ = 0;  // 区間の数
    double l0_ = 0, area_ = 0, diameter_ = 0, rho_line_ = 0, rho_w_ = 0, g_ = 0, nu_ = 0, cd_n_ = 0, cd_a_ = 0, cd_b_ = 0,
           cf_t_ = 0, ca_ = 0, m_line_ = 0, c_link_ = 0;
    bool white_ = true, ready_ = false;
    std::vector<V3> P_, V_, u_, rhs_;
    std::vector<double> ln_, ext_, T_;
    std::vector<M3> K_, G_, D_;
};

}  // namespace theawase
