// 魚の鉛直面と竿の座標（3D）をつなぐ 2.5 次元の幾何。説明は src/theawase/core/plane.py。
#pragma once
#include "vec.hpp"

namespace theawase {

struct FishPlane {
    double yaw = 0.0, pivot_x = 0.0, x_ref = 0.0, origin_z = 0.0, yaw_rate = 0.0;

    FishPlane() { set_yaw(0.0); }
    FishPlane(double yaw_, double pivot, double z = 0.0) : pivot_x(pivot), x_ref(pivot), origin_z(z) { set_yaw(yaw_); }

    double offset(const V3& p) const { return -(p.x - pivot_x) * s_ + (p.z - origin_z) * c_; }
    double heading_error(V2 body, const V3& p) const {
        return std::remainder(std::atan2(offset(p), unpoint(p).x - body.x), kPi);
    }
    void turn(double new_yaw, double about_x, double rate) {
        V3 q = point({about_x, 0.0});
        pivot_x = q.x;
        x_ref = about_x;
        origin_z = q.z;
        set_yaw(new_yaw);
        yaw_rate = rate;
    }
    V3 point(V2 p) const {
        double dx = p.x - x_ref;
        return {pivot_x + dx * c_, p.y, origin_z + dx * s_};
    }
    V3 vec(V2 v) const { return {v.x * c_, v.y, v.x * s_}; }
    V3 turn_velocity(const V3& p, const V3& center) const {
        V3 r = p - center;
        return V3{-r.z, 0.0, r.x} * yaw_rate;
    }
    V2 to_plane(const V3& f) const { return {f.x * c_ + f.z * s_, f.y}; }
    V2 unpoint(const V3& p) const { return {x_ref + (p.x - pivot_x) * c_ + (p.z - origin_z) * s_, p.y}; }

  private:
    void set_yaw(double y) {
        yaw = y;
        c_ = std::cos(y);
        s_ = std::sin(y);
    }
    double c_ = 1.0, s_ = 0.0;
};

}  // namespace theawase
