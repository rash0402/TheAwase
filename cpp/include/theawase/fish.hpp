// 魚: 鉛直面内の剛体（body）・吸い込み・行動層。式と出典は src/theawase/core/fish/body.py。
#pragma once
#include <memory>
#include <string>
#include <vector>

#include "behavior.hpp"
#include "plane.hpp"
#include "suction.hpp"
#include "tackle.hpp"

namespace theawase {

struct ExtForce {
    V2 at, f;
};

class FishBody {
  public:
    FishBody() = default;
    FishBody(const FishParams& p, const EnvParams& env);

    V2 pos, vel, last_thrust;
    double omega = 0, protrusion = 0, sphere_radius = 0;

    double psi() const { return psi_; }
    void set_psi(double psi) {
        psi_ = std::atan2(std::sin(psi), std::cos(psi));
        axis_ = {std::cos(psi_), std::sin(psi_)};
    }
    V2 axis() const { return axis_; }
    V2 normal() const { return {-axis_.y, axis_.x}; }
    V2 mouth() const { return pos + axis_ * (p_.mouth_offset + protrusion); }
    V2 point_velocity(V2 pt) const {
        V2 r = pt - pos;
        return vel + V2{-r.y, r.x} * omega;
    }
    V2 to_mouth_frame(V2 pt) const {
        V2 r = pt - mouth();
        return {dot(r, axis_), dot(r, normal())};
    }
    bool contains(V2 pt) const {
        V2 r = pt - pos;
        double x = dot(r, axis_) / (0.5 * p_.length), y = dot(r, normal()) / (0.5 * p_.body_depth);
        return x * x + y * y < 1.0;
    }
    struct Accel {
        V2 linear;
        double angular;
    };
    Accel compute(V2 v_des, double psi_des, const std::vector<ExtForce>& ext);
    void integrate(V2 acc, double alpha, double dt) {
        vel += acc * dt;
        pos += vel * dt;
        omega += alpha * dt;
        set_psi(psi_ + omega * dt);
    }

  private:
    FishParams p_;
    double rho_ = 0, m_eff_ = 0, psi_ = 0;
    V2 axis_{1.0, 0.0};
};

enum class HookPhase { Embedded, Sliding, Deform, Cutting, Seated };
enum class Contact { None, Wall, Lip, Throat };

/// 口内のエサとハリの状態（口座標系: e1 前方, e2 背側, e3 左側）
struct MouthContents {
    BaitHook* bait = nullptr;
    double depth = 0, lateral = 0, roll = 0, side = 0, depth_rate = 0;
    HookPhase phase = HookPhase::Embedded;
    V3 eye, t_in{1.0, 0.0, 0.0};
    double lam_rate = 0;
    Contact contact = Contact::None;
    V3 contact_point;
    double c_p = 1, delta = 0, delta_rate = 0, f_v = 0, f_t = 0, z = 0, rupture_speed = 0, low_tension_time = 0;
    bool wall_slipped = false, has_u_prev = false, clamped_front = false, swallowed = false, in_throat = false, transporting = false;
    double u_in_prev = 0, peak_tension = 0;
    const char* slip_reason = "";
};

struct Fish {
    std::string name;
    std::shared_ptr<const CoreParams> params;  // この魚の体長に直した値（for_length）
    double bearing = 0;  // 寄ってくる方位（0 が沖、+ が釣り人から見て右）
    FishBody body;
    Suction suction;
    HeraBrain brain;
    Rng rng;
    BaitHook* held = nullptr;
    std::optional<MouthContents> mouth_state;
    bool hooked = false;
    V2 home;
    FishPlane plane;
    std::optional<double> yaw_target;
    FishCommand command;
    // 後流（wake.hpp）: まだ渦輪にしていない運動量と経過時間
    V2 wake_j;
    double wake_t = 0;

    V3 mouth3() const { return plane.point(body.mouth()); }
};

}  // namespace theawase
