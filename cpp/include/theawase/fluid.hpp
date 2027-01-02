// 抗力係数の経験式（出典は src/theawase/core/fluid.py）。
#pragma once
#include "vec.hpp"

namespace theawase::fluid {

inline double sphere_cd(double re) {
    re = std::max(re, 1.0e-3);
    return 24.0 / re * (1.0 + 0.15 * std::pow(re, 0.687)) + 0.42 / (1.0 + 42500.0 * std::pow(re, -1.16));
}
inline double cylinder_cd(double re) { return 1.0 + 10.0 * std::pow(std::max(re, 1.0e-3), -2.0 / 3.0); }
inline double line_cd(double re, double a, double b, bool white_floor) {
    double cd = a * std::pow(re, b);
    return white_floor ? std::max(cd, cylinder_cd(re)) : cd;
}
inline double flat_plate_cf(double re_l) { return 1.328 / std::sqrt(std::max(re_l, 1.0)); }

/// 相対速度の球に働く抗力の、速度に掛かる係数（力 = −係数 × v_rel）
inline double sphere_drag_coeff(double speed, double radius, double rho, double nu, double shape = 1.0) {
    if (speed < 1e-12 || radius <= 0.0) return 0.0;
    double cd = sphere_cd(speed * 2.0 * radius / nu) * shape;
    return 0.5 * rho * cd * (kPi * radius * radius) * speed;
}
inline double sphere_radius(double volume) { return std::cbrt(3.0 * std::max(volume, 0.0) / (4.0 * kPi)); }

}  // namespace theawase::fluid
