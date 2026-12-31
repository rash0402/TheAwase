// 1 台の iPhone で竿を操る入力 → 竿の角度。端末の API に依存しない。
//
// MotionRod: 画面を見たまま持ち、上端を手前へ起こすと竿が立つ。
//   端末の姿勢（地面に固定した座標での、画面の右・上・手前の単位ベクトル X, Y, Z）を、構えた瞬間の姿勢 X0, Y0, Z0 と比べる。
//     立てた量 = atan2(Y·Z0, Y·Y0)、 左右の振り = asin(Y·X0)（上端が右へ倒れると正）
//   寝かせて持っても立てて持っても同じ動きになり、真上を越えても連続する。
//   竿にする版（phone.py）は仰角と方位で測るので、画面を見る持ち方（ほぼ垂直）では左右の向きが定まらなかった。
//   構えの決め方と遊びは phone.py と同じ: 0.3 秒止まったところで構え、構えた後は高さを置き直さない（下げて戻す動きを合わせにしない）。
//   左右だけは、竿が竿掛けにある間ゆっくり追従する（寝かせて持つと方位のずれが左右に出るため）。
// FingerRod: 画面に指を置いて構え、上へ払うと竿が立つ。指を離すと竿は竿掛けへ戻る。
#pragma once
#include <deque>
#include <optional>

#include "vec.hpp"

namespace theawase {

struct RodInput {
    double lift = 0, yaw = 0;  // 構えからの差 [rad]。lift < 0 は構えより下げた手
};

inline double dead_band(double d, double band) { return std::copysign(std::max(std::abs(d) - band, 0.0), d); }

class MotionRod {
  public:
    enum class Hint { None, HoldStill, LowerHand };
    static constexpr double kRestTime = 0.3;      // 手が止まったとみなす時間 [s]
    static constexpr double kRestRange = 0.035;   // その間の揺れの幅 [rad]
    static constexpr double kReturnBand = 0.12;   // 打ち返しの後、前の構えよりこの角度以上起きていればまだ構えない [rad]
    static constexpr double kYawTau = 2.0;        // 左右の基準が追従する時定数 [s]

    MotionRod() = default;
    MotionRod(double gain, double band) : gain_(gain), band_(band) {}

    bool armed() const { return armed_; }
    Hint hint() const { return armed_ ? Hint::None : hint_; }
    /// 構えを頼む。recalibrate なら前の構えの高さを忘れ、いまの持ち方で構え直す
    void request_arm(bool recalibrate);
    /// 毎フレーム呼ぶ
    void update(double dt, const V3& x, const V3& y, const V3& z);
    RodInput input() const;

  private:
    struct Row {
        double t;
        V3 y;
    };
    double lift_of(const V3& y) const { return std::atan2(dot(y, z0_), dot(y, y0_)); }

    double gain_ = 0.7, band_ = 0.04, t_ = 0, lift_ = 0, side_ = 0, side0_ = 0;
    bool armed_ = false, has_rest_ = false;
    Hint hint_ = Hint::HoldStill;
    V3 x0_, y0_, z0_;
    std::deque<Row> hist_;
};

class FingerRod {
  public:
    static constexpr double kLower = 1.2;  // 指を離したあと竿を下ろす速さ [rad/s]

    FingerRod() = default;
    FingerRod(double sensitivity, double band, double yaw_sensitivity, double yaw_band)
        : k_(sensitivity), band_(band), ky_(yaw_sensitivity), yband_(yaw_band) {}

    bool touching() const { return touching_; }
    /// 指の位置 [pt]（y は下向き正）。触れていなければ touching = false
    void update(double dt, bool touching, double x, double y);
    RodInput input() const { return in_; }
    void reset() {
        touching_ = false;
        in_ = {};
    }

  private:
    double k_ = 350, band_ = 14, ky_ = 350, yband_ = 14, x0_ = 0, y0_ = 0;
    bool touching_ = false;
    RodInput in_;
};

}  // namespace theawase
