// 口内のエサ・ハリとフッキング判定。段階・式・出典は src/theawase/core/hooking.py。
// 判定は物理量だけで行い、魚の内部タイマーは参照しない。
#pragma once
#include <vector>

#include "fish.hpp"
#include "line.hpp"

namespace theawase {

enum class MouthOutcome { None, Hooked, Slipped, Shallow, Expelled };

struct MouthStepResult {
    MouthOutcome outcome = MouthOutcome::None;
    V3 sinker_force;                   // オモリに働くハリス張力（時間平均）
    std::vector<ExtForce> fish_forces;  // 魚の面の 2D
    V2 eye;                            // ハリの目（魚の面）
    V3 eye3, eye_velocity3;
};

/// 口座標の背側 e2 と 2D 法線の符号の関係（右向き +1, 左向き −1）
inline double mouth_facing(const Fish& f) { return f.body.axis().x >= 0.0 ? 1.0 : -1.0; }
/// 接触部位: upper / lower / corner / wall / throat
const char* contact_site(const MouthContents& mc, double gape, double width);
inline double rupture_force(double v, double f0, double finf, double vs) { return finf + (f0 - finf) * std::exp(-std::max(v, 0.0) / vs); }

class MouthModel {
  public:
    MouthModel() = default;
    explicit MouthModel(const CoreParams& p) : p_(p) {}

    MouthContents capture(BaitHook* bait, double s2, Rng& rng) const;
    MouthStepResult step(const Fish& fish, MouthContents& mc, Tether& tether, const V3& sinker_pos, const V3& sinker_vel, double dt) const {
        return mc.phase == HookPhase::Embedded ? step_embedded(fish, mc, tether, sinker_pos, sinker_vel, dt)
                                               : step_hook(fish, mc, tether, sinker_pos, sinker_vel, dt);
    }

  private:
    MouthStepResult step_embedded(const Fish&, MouthContents&, Tether&, const V3&, const V3&, double) const;
    MouthStepResult step_hook(const Fish&, MouthContents&, Tether&, const V3&, const V3&, double) const;
    void point_offset(const V3& t_in, double roll, V3& delta, V3& d_p) const;
    double lip_threshold(double gape, double width) const {
        double k = 1.0 - 0.5 * p_.hook.wire_diameter / std::min(gape, width);
        return 1.0 / (k * k);
    }
    double swallow_target(const BaitHook& b) const {
        if (p_.throat.enabled) return p_.suction.cavity_length + std::max(p_.throat.swallow_depth, 0.5 * b.size());
        return p_.suction.cavity_length - 0.5 * b.size();
    }
    bool cavity_blocks(const MouthContents& mc, const V3& eye, const V3& delta) const;
    CoreParams p_;
};

}  // namespace theawase
