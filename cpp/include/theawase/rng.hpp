// NumPy の default_rng（SeedSequence → PCG64）と同じ乱数列を出す乱数生成器。
// 同じ種で Python 版と同じ魚の行動になり、二つの版を 1 刻みずつ突き合わせられる。
#pragma once
#include <cmath>
#include <cstdint>
#include <vector>

#include "ziggurat_tables.hpp"

namespace theawase {

class Rng {
  public:
    Rng() : Rng(std::vector<uint64_t>{0}) {}
    explicit Rng(uint64_t seed) : Rng(std::vector<uint64_t>{seed}) {}
    /// default_rng([a, b, ...]) と同じ
    explicit Rng(const std::vector<uint64_t>& seeds) {
        std::vector<uint32_t> entropy;
        for (uint64_t s : seeds) {
            entropy.push_back(uint32_t(s));
            if (s >> 32) entropy.push_back(uint32_t(s >> 32));
        }
        uint32_t pool[4], hash = 0x43b0d7e5u;
        auto hashmix = [&hash](uint32_t v) {
            v ^= hash;
            hash *= 0x931e8875u;
            v *= hash;
            return v ^ (v >> 16);
        };
        auto mix = [](uint32_t x, uint32_t y) {
            uint32_t r = 0xca01f9ddu * x - 0x4973f715u * y;
            return r ^ (r >> 16);
        };
        for (size_t i = 0; i < 4; ++i) pool[i] = hashmix(i < entropy.size() ? entropy[i] : 0u);
        for (int s = 0; s < 4; ++s)
            for (int d = 0; d < 4; ++d)
                if (s != d) pool[d] = mix(pool[d], hashmix(pool[s]));
        for (size_t s = 4; s < entropy.size(); ++s)
            for (int d = 0; d < 4; ++d) pool[d] = mix(pool[d], hashmix(entropy[s]));
        uint32_t w[8], hb = 0x8b51f9ddu;
        for (int i = 0; i < 8; ++i) {
            uint32_t v = pool[i % 4] ^ hb;
            hb *= 0x58f38dedu;
            v *= hb;
            w[i] = v ^ (v >> 16);
        }
        auto u64 = [&w](int i) { return uint64_t(w[2 * i]) | uint64_t(w[2 * i + 1]) << 32; };
        u128 init = u128(u64(0)) << 64 | u64(1), seq = u128(u64(2)) << 64 | u64(3);
        inc_ = seq << 1 | 1;
        state_ = 0;
        step();
        state_ += init;
        step();
    }

    uint64_t next() {
        step();
        uint64_t hi = uint64_t(state_ >> 64), x = hi ^ uint64_t(state_);
        unsigned r = unsigned(hi >> 58);
        return x >> r | x << ((64 - r) & 63);
    }
    double random() { return double(next() >> 11) * (1.0 / 9007199254740992.0); }
    double uniform(double lo, double hi) { return lo + (hi - lo) * random(); }
    /// integers(2**63) と同じ
    uint64_t integer63() { return next() >> 1; }

    double normal() {
        constexpr double R = 3.6541528853610087963519472518, INV_R = 0.27366123732975827203338247596;
        for (;;) {
            uint64_t r = next();
            int i = int(r & 0xff);
            r >>= 8;
            bool neg = r & 1;
            uint64_t a = (r >> 1) & 0x000fffffffffffffULL;
            double x = double(a) * ziggurat::wi[i];
            if (neg) x = -x;
            if (a < ziggurat::ki[i]) return x;
            if (i == 0) {
                for (;;) {
                    double xx = -INV_R * std::log1p(-random()), yy = -std::log1p(-random());
                    if (yy + yy > xx * xx) return (a >> 8) & 1 ? -(R + xx) : R + xx;
                }
            }
            if ((ziggurat::fi[i - 1] - ziggurat::fi[i]) * random() + ziggurat::fi[i] < std::exp(-0.5 * x * x)) return x;
        }
    }
    double exponential(double scale) {
        for (;;) {
            uint64_t r = next() >> 3;
            int i = int(r & 0xff);
            r >>= 8;
            double x = double(r) * ziggurat::we[i];
            if (r < ziggurat::ke[i]) return scale * x;
            if (i == 0) return scale * (7.69711747013104972 - std::log1p(-random()));
            if ((ziggurat::fe[i - 1] - ziggurat::fe[i]) * random() + ziggurat::fe[i] < std::exp(-x)) return scale * x;
        }
    }
    double lognormal(double mean, double sigma) { return std::exp(mean + sigma * normal()); }
    /// choice(n, p=p) と同じ
    int choice(const double* p, int n) {
        double c[16], s = 0.0;
        for (int i = 0; i < n; ++i) c[i] = s += p[i];
        double u = random();
        int k = 0;
        while (k < n - 1 && c[k] / s <= u) ++k;
        return k;
    }

  private:
    __extension__ typedef unsigned __int128 u128;
    void step() { state_ = state_ * (u128(2549297995355413924ULL) << 64 | 4865540595714422341ULL) + inc_; }
    u128 state_ = 0, inc_ = 0;
};

}  // namespace theawase
