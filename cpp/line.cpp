#include "theawase/line.hpp"

namespace theawase {
namespace {
double wetness(double y) { return clampd(0.5 - y / 0.002, 0.0, 1.0); }
constexpr double kRhoAir = 1.2;
}  // namespace

SinkingLine::SinkingLine(const LineParams& L, const EnvParams& env, const std::vector<V3>& path) {
    std::vector<double> s{0.0};
    for (size_t i = 1; i < path.size(); ++i) s.push_back(s.back() + norm(path[i] - path[i - 1]));
    double total = s.back();
    n_ = int(L.main_links);
    l0_ = total / n_;
    diameter_ = L.main_diameter;
    area_ = kPi * (0.5 * diameter_) * (0.5 * diameter_);
    stiffness = L.E * area_ / l0_;
    rho_line_ = L.main_density;
    rho_w_ = env.rho_w;
    g_ = env.g;
    nu_ = env.nu_w;
    cd_n_ = L.normal_drag_coeff;
    cd_a_ = L.main_cd_coeff;
    cd_b_ = L.main_cd_exponent;
    white_ = L.main_cd_white_floor;
    cf_t_ = L.main_tangent_drag_coeff;
    ca_ = L.main_added_mass_coeff;
    m_line_ = rho_line_ * area_ * l0_;
    c_link_ = 2.0 * L.damping_ratio * std::sqrt(stiffness * 0.5 * m_line_ * (1.0 + ca_));
    breaking_load = L.main_break;
    for (int i = 1; i < n_; ++i) {
        double t = total * i / n_;
        size_t k = 1;
        while (k + 1 < s.size() && s[k] <= t) ++k;
        double w = (t - s[k - 1]) / (s[k] - s[k - 1]);
        x.push_back(path[k - 1] + (path[k] - path[k - 1]) * w);
    }
    v.assign(x.size(), V3{});
    P_.resize(n_ + 1);
    V_.resize(n_ + 1);
    u_.resize(n_);
    ln_.resize(n_);
    ext_.resize(n_);
    T_.resize(n_);
    K_.resize(n_);
    G_.resize(n_);
    D_.resize(n_);
    rhs_.resize(n_);
}

SinkingLine::Ends SinkingLine::prepare(const V3& pa, const V3& va, const V3& pb, const V3& vb, double h) {
    ready_ = false;
    if (broken) {
        tension = tip_tension = 0.0;
        return {};
    }
    P_[0] = pa;
    V_[0] = va;
    for (int i = 1; i < n_; ++i) {
        P_[i] = x[i - 1];
        V_[i] = v[i - 1];
    }
    P_[n_] = pb;
    V_[n_] = vb;
    double rate0 = 0.0;
    for (int j = 0; j < n_; ++j) {
        V3 d = P_[j + 1] - P_[j];
        ln_[j] = std::max(norm(d), 1e-12);
        u_[j] = d / ln_[j];
        ext_[j] = ln_[j] - l0_;
        double rate = dot(V_[j + 1] - V_[j], u_[j]);
        if (j == 0) rate0 = rate;
        T_[j] = ext_[j] > 0.0 ? std::max(stiffness * ext_[j] + c_link_ * rate, 0.0) : 0.0;
    }
    // たるんだ糸が張った瞬間にウキが弾かれないよう、端の区間の張力を頭打ちにする（mainline.py の prepare）
    if (n_ > 1 && T_[0] > T_[1]) {
        double m0 = m_line_ + wetness(x[0].y) * ca_ * rho_w_ * area_ * l0_;
        T_[0] = std::min(T_[0], T_[1] + m0 * std::max(rate0, 0.0) / h);
    }
    tension = T_[0];
    tip_tension = T_[n_ - 1];
    peak_tension = std::max(peak_tension, std::max(tension, tip_tension));
    ready_ = true;
    return {u_[0] * T_[0], u_[n_ - 1] * -T_[n_ - 1]};
}

void SinkingLine::integrate(double h, const V3* flow) {
    if (!ready_) return;
    ready_ = false;
    int n = n_ - 1;
    if (n <= 0) return;
    const M3 I = M3::identity();
    for (int j = 0; j < n_; ++j) {  // 張っている区間の剛性・減衰
        if (ext_[j] > 0.0 && T_[j] > 0.0) {
            M3 uu = M3::outer(u_[j], u_[j]);
            K_[j] = uu * stiffness + (I - uu) * (T_[j] / ln_[j]);
            G_[j] = uu * (h * c_link_) + K_[j] * (h * h);
        } else {
            K_[j] = G_[j] = M3{};
        }
    }
    for (int i = 0; i < n; ++i) {
        double wet = wetness(x[i].y), rho_f = wet * rho_w_ + (1.0 - wet) * kRhoAir;
        double m = m_line_ + wet * ca_ * rho_w_ * area_ * l0_;
        V3 f{0.0, -(rho_line_ - wet * rho_w_) * area_ * l0_ * g_, 0.0};
        f += u_[i + 1] * T_[i + 1];
        f -= u_[i] * T_[i];
        V3 tan = P_[i + 2] - P_[i];
        tan = tan / std::max(norm(tan), 1e-12);
        V3 vr = flow ? v[i] - flow[i] * wet : v[i];
        double vpar = dot(vr, tan), sp = norm(vr - tan * vpar);
        double cd = cd_a_ > 0.0 ? fluid::line_cd(clampd(sp * diameter_ / nu_, 1.0, 1.0e4), cd_a_, cd_b_, white_) : cd_n_;
        double cn = 0.5 * rho_f * cd * diameter_ * l0_ * sp + 1e-9;
        double ct = 0.5 * rho_f * cf_t_ * kPi * diameter_ * l0_ * std::abs(vpar) + 1e-9;
        M3 tt = M3::outer(tan, tan), C = (I - tt) * cn + tt * ct;
        f -= C * vr;
        rhs_[i] = (f + K_[i + 1] * (V_[i + 2] - V_[i + 1]) * h - K_[i] * (V_[i + 1] - V_[i]) * h) * h;
        D_[i] = I * m + C * h + G_[i] + G_[i + 1];
    }
    // ブロック三重対角の行列を前進消去・後退代入で解く（対角は対称正定値）
    for (int i = 1; i < n; ++i) {
        M3 w = G_[i] * D_[i - 1].inverse();
        D_[i] = D_[i] - w * G_[i];
        rhs_[i] += w * rhs_[i - 1];
    }
    V3 dv = D_[n - 1].inverse() * rhs_[n - 1];
    for (int i = n - 1; i >= 0; --i) {
        if (i < n - 1) dv = D_[i].inverse() * (rhs_[i] + G_[i + 1] * dv);
        v[i] += dv;
        x[i] += v[i] * h;
    }
}

}  // namespace theawase
