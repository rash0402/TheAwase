// tests/test_cpp_core.py が Python 版と見比べるための出力。使い方は main の分岐を参照。
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <sstream>
#include <stdexcept>

#include "theawase/handrod.hpp"
#include "theawase/session.hpp"
#include "theawase_c.h"

using namespace theawase;

static std::string read(const char* path) {
    std::ifstream in(path);
    std::stringstream ss;
    ss << in.rdbuf();
    return ss.str();
}

static void rng() {
    for (auto seed : std::vector<std::vector<uint64_t>>{{0}, {12345}, {7, 0x7A77}, {8123456789012345678ULL}}) {
        Rng r(seed);
        double a = 0, b = 0, c = 0, p[4] = {0.1, 0.2, 0.3, 0.4};
        long k = 0;
        for (int i = 0; i < 20000; ++i) {
            a += r.normal();
            b += r.exponential(2.0);
            c += r.uniform(-1, 3);
        }
        for (int i = 0; i < 1000; ++i) k = (k * 3 + r.choice(p, 4)) % 1000003;
        unsigned long long m = r.integer63();
        double l = r.lognormal(0.1, 0.5);
        std::printf("%.17g %.17g %.17g %ld %llu %.17g\n", a, b, c, k, m, l);
    }
}

static void row(const World& w) {
    std::printf("S %.17g", w.t);
    for (const V3& q : {w.float_body.pos, w.sinker.pos, w.baits[0].pos, w.baits[1].pos}) std::printf(" %.17g %.17g %.17g", q.x, q.y, q.z);
    const Fish& f = *w.fish[0];
    std::printf(" %.17g %.17g %.17g %.17g\n", f.body.pos.x, f.body.pos.y, f.body.psi(), f.plane.yaw);
}

/// scenarios.bite_ready_world → 吸い込みから wait 秒後に、dur 秒で lift・yaw だけ竿を動かす
static void bite(CoreParams p, char** a) {
    p.sim.seed = std::atoi(a[0]);
    const double wait = std::atof(a[1]), lift = std::atof(a[2]), dur = std::atof(a[3]), yaw = std::atof(a[4]);
    World w(p);
    Fish& f = *w.fish[0];
    f.brain.force_state(HeraState::Cruise);
    f.brain.cooldown = 1e9;
    w.run(1.0);
    const V3 bait = w.baits[1].pos;
    const double psi = 10.0 * kPi / 180.0;
    f.body.set_psi(psi);
    f.body.vel = {};
    f.body.omega = 0.0;
    f.plane = FishPlane(f.plane.yaw, bait.x, bait.z);
    f.body.pos = f.plane.unpoint(bait) - V2{std::cos(psi), std::sin(psi)} * (p.behavior.inspect_distance + p.fish.mouth_offset);
    f.home = f.body.pos;
    f.brain.cooldown = 0.0;
    f.brain.force_state(HeraState::Strike);
    f.brain.strike_started = false;
    row(w);
    for (int i = 0; i < 3000 && !f.held; ++i) w.step();
    row(w);
    w.run(wait);
    row(w);
    const double dt = p.sim.dt_phys, a0 = w.rod.hand_angle, y0 = w.rod.hand_yaw;
    const V3 piv = w.rod.pivot;
    const int n = std::max(1, int(std::lround(dur / dt)));
    double pa = a0, py = y0;
    for (int k = 1; k <= n + 600; ++k) {
        double s = std::min(double(k) / n, 1.0), an = a0 + lift * s, yn = y0 + yaw * s;
        w.set_hand(piv, an, {}, (an - pa) / dt, yn, (yn - py) / dt);
        w.step();
        pa = an;
        py = yn;
    }
    for (const auto& e : w.events) std::printf("E %.6f %s\n", e.t, event_name(e.kind));
    std::printf("R %s\n", w.result.empty() ? "None" : w.result.c_str());
}

/// GameSession を 60 コマ/s で進め、投ごとに wait 秒で合わせる。結果の文と振り返りを出す
/// a[3] > 0 なら、1 投に最大 a[3] 尾、大きさも変える
static void session(const CoreParams& p, char** a) {
    SessionConfig c;
    if (std::atoi(a[3]) > 0) {
        c.fish_count_max = std::atoi(a[3]);
        c.fish_size_varies = true;
    }
    GameSession s(p, c, std::atoi(a[0]));
    const double wait = std::atof(a[1]);
    for (int r = 0; r < std::atoi(a[2]); ++r) {
        const double lift = 0.2 + 0.1 * (r % 4), yaw = (r % 3 - 1) * 0.15, dur = 0.1 + 0.03 * (r % 3);
        for (int n = 1; s.phase() != Phase::Result && n < 4000; ++n) {
            double k = clampd((n / 60.0 - wait) / dur, 0.0, 1.0);
            s.update(1 / 60.0, s.rest_angle() + lift * k, yaw * k);
        }
        const RoundResult& q = *s.result();
        std::printf("%s|%s|%s|%.6f", q.kind.c_str(), q.title.c_str(), q.subtitle.c_str(), q.t_start);
        for (const auto& d : q.details) std::printf("|%s", d.c_str());
        std::printf("|");
        for (uint8_t x : s.replay()) std::printf("%02x", x);
        std::printf("\n");
        s.recast();
    }
}

/// 端末の姿勢 → 竿。base = 構えたときの画面の起き上がり [rad]、台本ごとに最後の (構え, 立てた量, 振り) を出す
static void hand() {
    for (double base : {0.2, 0.8, 1.3, 1.55}) {
        for (int script = 0; script < 4; ++script) {
            MotionRod rod(0.7, 0.04);
            double peak = 0, low = 0, side = 0;
            for (int i = 0; i < 240; ++i) {
                double t = i / 60.0, u = clampd((t - 1.0) / 0.15, 0.0, 1.0), tilt = base, roll = 0;
                if (script == 0) tilt += 0.45 * u;                                       // 手前へ起こす
                if (script == 1) tilt -= 0.3 * clampd(std::min(t - 1.0, 3.0 - t), 0.0, 1.0);  // 下げて、ゆっくり戻す
                if (script == 2) roll = 0.3 * u;                                         // 画面の面内で右へ倒す
                if (script == 3) { tilt += 0.45 * u; roll = 0.25 * u; }                  // 右斜め上
                V3 x{std::cos(roll), 0, 0}, y0{0, std::cos(tilt), std::sin(tilt)}, z{0, -std::sin(tilt), std::cos(tilt)};
                V3 y = V3{std::sin(roll), 0, 0} + y0 * std::cos(roll);
                x = cross(y, z);
                rod.update(1 / 60.0, x, y, z);
                RodInput in = rod.input();
                peak = std::max(peak, in.lift);
                low = std::min(low, in.lift);
                if (std::abs(in.yaw) > std::abs(side)) side = in.yaw;
            }
            std::printf("%.2f %d %d %.6f %.6f %.6f\n", base, script, int(rod.armed()), peak, low, side);
        }
    }
}

/// C の窓口を通して遊ぶ。結果が出る前に水中の様子（振り返り）が取れないことも確かめる
static int api(const char* physics, const char* game) {
    char err[256] = "";
    if (ta_create(physics, "{\"rod\": {\"lenght\": 1}}", game, nullptr, 0, err, sizeof err)) return 1;
    std::printf("%s\n", err);
    if (ta_create(physics, nullptr, game, "{\"input\": {\"phone_gain\": 0}}", 0, err, sizeof err)) return 2;
    std::printf("%s\n", err);
    TAGame* g = ta_create(physics, nullptr, game, nullptr, 0, err, sizeof err);
    if (!g) return 3;
    ta_use_motion(g, false);
    int events = 0;
    for (int i = 0; i < 900; ++i) {
        double y = i < 400 ? 600.0 : 600.0 - 30.0 * std::min(i - 400, 8);
        ta_touch(g, i > 10, 200.0, y);
        events |= ta_update(g, 1 / 60.0);
        if ((ta_view(g).phase == TA_RESULT) != (ta_replay(g, nullptr, 0) > 0)) return 4;
        if (ta_view(g).phase == TA_RESULT) break;
    }
    std::printf("%d %s\n", events, ta_result_kind(g));
    ta_recast(g);
    if (ta_replay(g, nullptr, 0) || std::strlen(ta_result_kind(g))) return 5;
    ta_destroy(g);
    return 0;
}

static void speed(CoreParams p, int count) {
    const std::vector<double> lengths(size_t(count), 0.3);
    World w(p, {}, true, true, &lengths);
    auto t0 = std::chrono::steady_clock::now();
    w.run(10.0);
    std::printf("%.1f\n", 10.0 / std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count());
}

/// 自然に寄ってくる魚を seconds 秒放っておいたときの、出来事の数
static void natural(CoreParams p, char** a) {
    for (int s = std::atoi(a[0]); s < std::atoi(a[1]); ++s) {
        p.sim.seed = s;
        World w(p, {}, true, true);
        w.run(std::atof(a[2]));
        for (const auto& e : w.events) std::printf("%d %s\n", s, event_name(e.kind));
    }
}

int main(int argc, char** argv) {
    const std::string mode = argc > 2 ? argv[2] : "";
    try {
        const std::string physics = read((std::string(argv[1]) + "/physics.json").c_str());
        const CoreParams p = load_params_json(physics);
        if (mode == "rng") rng();
        else if (mode == "bite") bite(p, argv + 3);
        else if (mode == "session") session(p, argv + 3);
        else if (mode == "hand") hand();
        else if (mode == "speed") speed(p, std::atoi(argv[3]));
        else if (mode == "natural") natural(p, argv + 3);
        else if (mode == "api") return api(physics.c_str(), read((std::string(argv[1]) + "/game.json").c_str()).c_str());
        else return 9;
    } catch (const std::exception& e) {
        std::fprintf(stderr, "%s\n", e.what());
        return 8;
    }
    return 0;
}
