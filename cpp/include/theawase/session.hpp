// ゲーム進行（描画・端末に依存しない）: 1 投ごとのラウンド、合わせの検出、結果の判定、振り返りの記録。
// 説明は src/theawase/game/session.py と replay.py。正解タイミングの窓は持たない。
#pragma once
#include <cstdint>
#include <deque>
#include <memory>
#include <optional>
#include <string>
#include <vector>

#include "world.hpp"

namespace theawase {

/// 物理イベントから結果を分類する（tippet_break / hooked / foul / shallow / slipped / miss）
std::string classify_awase(const std::vector<Event>& events, double t_start, double t_eval);

/// 竿の角度の時系列から「合わせた」瞬間を検出する
class AwaseDetector {
  public:
    explicit AwaseDetector(const SessionConfig& c = {}) : cfg(c) {}
    SessionConfig cfg;
    std::optional<double> rest_angle;
    void reset() {
        hist_.clear();
        raw_.clear();
    }
    /// 検出したら、竿を動かし始めた時刻を返す。yaw は構えた向きからの差
    std::optional<double> feed(double t, double angle, double yaw);

  private:
    struct Row {
        double t, a, s;
    };
    std::deque<Row> hist_;
    std::deque<Row> raw_;
};

enum class Phase { Fishing, Awase, Result };

struct RoundResult {
    std::string kind, title, subtitle;
    std::vector<std::string> details;
    double t_start = 0, lift = 0, yaw = 0;
    bool struck = true;
};

/// 描画と振り返りに使う、ある瞬間の位置（読み取り専用の写し）
struct Snap {
    struct Bait {
        V2 pos, hook;  // 目の位置、描く位置（口の中で目が口の外へ出ていれば口先）
        double diameter = 0;
        BaitState state = BaitState::Free;
    };
    struct FishView {
        V3 mouth, pos;
        double gape = 0;
    };
    double t = 0, marks = 0;
    V3 top, bottom;
    V2 sinker;
    Bait baits[2];
    std::vector<FishView> fish;
};

class GameSession {
  public:
    GameSession(const CoreParams& p, const SessionConfig& c, int64_t seed);

    /// 1 フレーム進める。angle は竿の仰角、yaw は構えた向きからの左右の振り（右が正）
    void update(double frame_dt, double angle, double yaw);
    void recast();

    double set_activity(double a);
    double set_intake_time(double s);
    double set_hold_time(double s);
    double set_fish_count_max(double n) { return fish_count_max_ = clampd(std::nearbyint(n), 1.0, 5.0); }  // 次の投から効く
    double fish_count_max() const { return fish_count_max_; }
    double activity() const { return activity_; }
    double intake_time() const { return intake_; }
    double hold_time() const { return hold_; }

    const World& world() const { return *world_; }
    /// 口掛かりの結果が出た魚。なければ nullptr
    const Fish* caught() const { return landed() ? &*world_->fish[size_t(caught_)] : nullptr; }
    const Snap& snap() const { return snap_; }
    Phase phase() const { return phase_; }
    const std::optional<RoundResult>& result() const { return result_; }
    const std::optional<double>& awase_time() const { return awase_t_; }
    double rest_angle() const { return rest_angle_; }
    bool landed() const { return phase_ == Phase::Result && result_ && result_->kind == "hooked"; }
    int attempts() const { return attempts_; }
    int hits() const { return hits_; }
    int round_no() const { return round_; }
    double rod_lift() const { return hand_.angle - rest_angle_; }
    double rod_yaw() const { return yaw_; }
    /// 決まった結果の振り返り（replay.py と同じ形式）。まだなら空
    std::vector<uint8_t> replay() const;

  private:
    struct Hand {
        double angle = 0, yaw = 0;
    };
    struct HandRow {
        double t, a, y;
    };
    void new_round();
    bool draw_fish(int64_t seed);
    const Fish& nearest_fish() const;
    std::string fish_text(int i) const;
    void advance(double frame_dt, Hand end);
    Snap take_snap() const;
    std::optional<RoundResult> result_without_awase();
    RoundResult make_result(const std::string& kind, double t0, bool struck);
    void finish(RoundResult r);
    void motion(double t0, double& lift, double& yaw) const;
    void record();

    CoreParams base_;
    SessionConfig cfg_;
    int64_t seed_;
    int round_ = 0, attempts_ = 0, hits_ = 0;
    double activity_, intake_, hold_, intake_lo_, intake_hi_, hold_lo_, hold_hi_;
    double fish_count_max_ = 1;
    std::vector<double> lengths_;  // この投の魚の体長。空なら変えない設定
    int caught_ = 0;
    FishMood mood_;
    std::unique_ptr<World> world_;
    AwaseDetector detector_;
    Hand hand_;
    double acc_ = 0, rest_angle_ = 0, rest_yaw_ = 0, yaw_ = 0;
    Phase phase_ = Phase::Fishing;
    std::optional<double> awase_t_;
    std::optional<RoundResult> result_;
    bool failed_ = false;
    std::deque<HandRow> hand_log_;
    std::deque<std::pair<double, HeraState>> state_log_;
    Snap snap_;
    std::deque<Snap> rec_;
};

}  // namespace theawase
