#include "theawase/handrod.hpp"

namespace theawase {

void MotionRod::request_arm(bool recalibrate) {
    if (recalibrate) has_rest_ = false;
    armed_ = false;
    hist_.clear();
    lift_ = side_ = side0_ = 0.0;
    hint_ = Hint::HoldStill;
}

void MotionRod::update(double dt, const V3& x, const V3& y, const V3& z) {
    t_ += dt;
    if (!armed_) {
        hint_ = has_rest_ && lift_of(y) > kReturnBand ? Hint::LowerHand : Hint::HoldStill;
        if (hint_ == Hint::LowerHand) {
            hist_.clear();
            return;
        }
        hist_.push_back({t_, y});
        while (hist_.size() > 1 && hist_[1].t <= t_ - kRestTime) hist_.pop_front();
        if (t_ - hist_.front().t < kRestTime - 1e-9) return;
        for (const auto& r : hist_)
            if (norm(r.y - y) > kRestRange) return;
        x0_ = x;
        y0_ = y;
        z0_ = z;
        armed_ = has_rest_ = true;
        lift_ = side_ = side0_ = 0.0;
        hist_.clear();
        return;
    }
    lift_ = lift_of(y);
    side_ = std::asin(clampd(dot(y, x0_), -1.0, 1.0));
    if (std::abs(lift_) <= band_) side0_ += (side_ - side0_) * std::min(dt / kYawTau, 1.0);
}

RodInput MotionRod::input() const {
    if (!armed_) return {};
    // 下げる側は遊びなしで負の値を返す（判定が、下げ始めた手を知るため）
    return {lift_ >= 0.0 ? dead_band(lift_, band_) * gain_ : lift_ * gain_, dead_band(side_ - side0_, band_) * gain_};
}

void FingerRod::update(double dt, bool touching, double x, double y) {
    if (touching && !touching_) {
        // 下ろしている途中の竿をつかんだら、その高さから続ける
        x0_ = x;
        y0_ = y + (in_.lift > 0.0 ? in_.lift * k_ + band_ : 0.0);
        in_.yaw = 0.0;
    }
    touching_ = touching;
    if (touching) {
        double d = y0_ - y;
        in_.lift = d >= 0.0 ? dead_band(d, band_) / k_ : d / k_;
        in_.yaw = ky_ > 0.0 ? dead_band(x - x0_, yband_) / ky_ : 0.0;
        return;
    }
    const double s = in_.lift > 0.0 ? std::max(in_.lift - kLower * dt, 0.0) / in_.lift : 0.0;
    in_.lift = in_.lift > 0.0 ? in_.lift * s : 0.0;
    in_.yaw *= s;
}

}  // namespace theawase
