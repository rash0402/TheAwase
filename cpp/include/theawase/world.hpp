// ワールド: 竿・道糸・ウキ・オモリ・ハリス・エサ・魚の連成。力の経路と積分の説明は src/theawase/core/world.py。
#pragma once
#include <memory>
#include <string>
#include <vector>

#include "float_body.hpp"
#include "groundbait.hpp"
#include "hooking.hpp"
#include "params.hpp"
#include "rod.hpp"
#include "wake.hpp"

namespace theawase {

struct FishMood {
    double caution_extra = 0, rise = 0;
    FishMood recovered(double fraction) const {
        double k = 1.0 - clampd(fraction, 0.0, 1.0);
        return {caution_extra * k, rise * k};
    }
};

enum class EventKind {
    Nibble, GentleTake, Swallowed, ExpelStart, Expelled, LineTouch, LineRelease, Hooked, Slipped, Shallow, Capture, LipBlock,
    Alarm, Startle, BaitDropped, LineBreak, TippetBreak, Foul
};
const char* event_name(EventKind k);

struct Event {
    double t = 0;
    EventKind kind = EventKind::Nibble;
    int fish = -1, bait = -1;  // 番号（なければ −1）。エサは 0 = 上バリ, 1 = 下バリ
    const char* reason = "";   // through / lip_slide / opened / pulled_out / shake / spooked …
    const char* site = "";     // 掛かった部位
    Contact contact = Contact::None;
    double peak_tension = 0;
    bool swallowed = false;
};

class World {
  public:
    explicit World(const CoreParams& params, FishMood mood = {}, bool with_fish = true, bool cast = false,
                   const std::vector<double>* lengths = nullptr);  // 魚 1 尾ずつの体長。なければ fish.count 尾
    World(const World&) = delete;
    World& operator=(const World&) = delete;

    CoreParams params;
    double t = 0;
    std::vector<Event> events;
    std::string result;  // hooked / foul / tippet_break / line_break（なければ空）
    long guard_trips = 0;
    Rod rod;
    FloatBody float_body;
    Sinker sinker;
    BaitHook baits[2];  // 0 = 上バリ, 1 = 下バリ
    SinkingLine main_line;
    Tether lower_line, harisu[2];
    std::vector<std::unique_ptr<Fish>> fish;
    Groundbait groundbait;
    double main_attach_s = 0;

    void set_hand(const V3& pivot, double angle, const V3& vel, double rate, double yaw, double yaw_rate) {
        rod.set_hand(pivot, angle, vel, rate, yaw, yaw_rate);
    }
    void step(double dt);
    void step() { step(params.sim.dt_phys); }
    void run(double seconds) {
        for (long i = std::lround(seconds / params.sim.dt_phys); i > 0; --i) step();
    }
    void set_activity(double a) {
        for (auto& f : fish) f->brain.activity_override = clampd(a, 0.0, 1.0);
    }
    void set_intake_time(double s) {
        for (auto& f : fish) f->suction.set_intake_time(s);
    }
    void set_hold_median(double s) {
        for (auto& f : fish) f->brain.hold_median_override = s;
    }
    FishMood mood_out() const;
    bool finite_state() const { return finite(float_body.pos) && finite(sinker.pos); }
    V3 water_velocity(const V3& pt) const;

  private:
    static constexpr int kSeg = 5;  // 糸の区間の流速の標本点の数
    static constexpr int kLower = 2;  // 糸の番号: 0, 1 = 上下のハリス, 2 = ウキ〜オモリ
    struct SegFlow {
        bool valid = false;
        V3 u[kSeg];
    };
    struct LineState {  // 糸と魚の組ごとの接触の状態
        bool beside = false, touching = false;
        double released_at = -1e9, touch_t0 = 0, max_push = 0;
    };
    struct Detour {
        V3 q, vq;
        int fish = -1;
        double lam = 0, xi = 0;
    };

    void substep(double h);
    int substeps(double dt) const;
    double scent_at(const V3& pt) const;
    M3 velocity_gradient(const V3& pt) const;
    BaitHook* choose_target(const Fish& f);
    void attached(const BaitHook& b, V2& at, V3& pos, V3& vel) const;
    void attach_to_fish(int bait, const Fish& f, V2 pt);
    void release(int fish_index, const V3& pos, const V3& vel, bool strip);
    void alarm(int fish_index, const char* reason);
    /// 糸の区間の水の抗力を両端の力に直す。key ≥ 0 なら標本済みの流速を使い、端 b の減衰係数を残す
    void morison(const Tether& tether, const V3& va, const V3& vb, const V3& pa, const V3& pb, int key, V3& fa, V3& fb);
    bool contact_detour(const V3& pa, const V3& pb, int key, Detour& best);
    void tether_force(Tether& tether, int key, const V3& pa, const V3& va, const V3& pb, const V3& vb, V3& fa, V3& fb);
    void fish_contact();
    void end_touch(int key, int fish_index);
    Event& emit(EventKind k, int f = -1, int b = -1);
    V3 guard(const V3& v, double limit);
    V2 guard(V2 v, double limit);
    double guard(double v, double limit);
    double body_limit(const PointBody& b, double pull) const {
        return std::max(params.sim.max_acceleration, (pull + b.drag_force) / b.effective_mass());
    }
    int index(const Fish* f) const;
    LineState& link(int key, int f) { return links_[size_t(key) * fish.size() + size_t(f)]; }

    WakeField wake_;
    std::vector<MouthModel> mouths_;  // 魚ごと
    FishMood mood_in_;
    Rng yaw_rng_, contact_rng_;
    double rod_moved_t_ = -1e18;
    std::vector<LineState> links_;
    std::vector<double> spook_until_;
    std::vector<double> s1_prev_;  // [魚 × 2 + エサ]。NaN は未記録
    std::vector<std::vector<ExtForce>> fish_ext_;
    std::vector<V3> line_flow_;
    V2 attach_[2];
    SegFlow seg_[3];
    PointBody::LineDamping line_damp_[3];
    bool has_damp_[3] = {false, false, false};
    bool contact_used_[3] = {false, false, false};
};

}  // namespace theawase
