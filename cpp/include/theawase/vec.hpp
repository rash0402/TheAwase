// 2D・3D のベクトルと 3×3 行列。
#pragma once
#include <algorithm>
#include <cmath>

namespace theawase {

constexpr double kPi = 3.14159265358979323846;

struct V2 {
    double x = 0, y = 0;
    V2 operator+(V2 o) const { return {x + o.x, y + o.y}; }
    V2 operator-(V2 o) const { return {x - o.x, y - o.y}; }
    V2 operator-() const { return {-x, -y}; }
    V2 operator*(double k) const { return {x * k, y * k}; }
    V2 operator/(double k) const { return {x / k, y / k}; }
    V2& operator+=(V2 o) { return *this = *this + o; }
    V2& operator-=(V2 o) { return *this = *this - o; }
    V2& operator*=(double k) { return *this = *this * k; }
};
inline V2 operator*(double k, V2 v) { return v * k; }
inline double dot(V2 a, V2 b) { return a.x * b.x + a.y * b.y; }
inline double norm(V2 a) { return std::sqrt(dot(a, a)); }
inline double hyp(V2 a) { return std::hypot(a.x, a.y); }

struct V3 {
    double x = 0, y = 0, z = 0;
    V3 operator+(const V3& o) const { return {x + o.x, y + o.y, z + o.z}; }
    V3 operator-(const V3& o) const { return {x - o.x, y - o.y, z - o.z}; }
    V3 operator-() const { return {-x, -y, -z}; }
    V3 operator*(double k) const { return {x * k, y * k, z * k}; }
    V3 operator/(double k) const { return {x / k, y / k, z / k}; }
    V3& operator+=(const V3& o) { return *this = *this + o; }
    V3& operator-=(const V3& o) { return *this = *this - o; }
    V3& operator*=(double k) { return *this = *this * k; }
    V2 xy() const { return {x, y}; }
};
inline V3 operator*(double k, const V3& v) { return v * k; }
inline double dot(const V3& a, const V3& b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
inline double norm(const V3& a) { return std::sqrt(dot(a, a)); }
inline V3 cross(const V3& a, const V3& b) {
    return {a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x};
}
inline V3 unit(const V3& v) {
    double n = norm(v);
    return n > 1e-15 ? v / n : v;
}
inline V3 rod3(V2 v) { return {v.x, v.y, 0.0}; }
inline bool finite(const V3& v) { return std::isfinite(v.x) && std::isfinite(v.y) && std::isfinite(v.z); }

struct M3 {
    double a[3][3] = {{0, 0, 0}, {0, 0, 0}, {0, 0, 0}};
    static M3 identity() { return diag(1.0); }
    static M3 diag(double d) {
        M3 m;
        m.a[0][0] = m.a[1][1] = m.a[2][2] = d;
        return m;
    }
    static M3 outer(const V3& u, const V3& v) {
        return {{{u.x * v.x, u.x * v.y, u.x * v.z}, {u.y * v.x, u.y * v.y, u.y * v.z}, {u.z * v.x, u.z * v.y, u.z * v.z}}};
    }
    M3 operator+(const M3& o) const { return zip(o, 1.0); }
    M3 operator-(const M3& o) const { return zip(o, -1.0); }
    M3 operator*(double k) const {
        M3 r;
        for (int i = 0; i < 3; ++i)
            for (int j = 0; j < 3; ++j) r.a[i][j] = a[i][j] * k;
        return r;
    }
    M3 operator*(const M3& o) const {
        M3 r;
        for (int i = 0; i < 3; ++i)
            for (int j = 0; j < 3; ++j) r.a[i][j] = a[i][0] * o.a[0][j] + a[i][1] * o.a[1][j] + a[i][2] * o.a[2][j];
        return r;
    }
    V3 operator*(const V3& v) const {
        return {a[0][0] * v.x + a[0][1] * v.y + a[0][2] * v.z, a[1][0] * v.x + a[1][1] * v.y + a[1][2] * v.z,
                a[2][0] * v.x + a[2][1] * v.y + a[2][2] * v.z};
    }
    M3 inverse() const {
        const auto& m = a;
        double c00 = m[1][1] * m[2][2] - m[1][2] * m[2][1], c01 = m[1][2] * m[2][0] - m[1][0] * m[2][2],
               c02 = m[1][0] * m[2][1] - m[1][1] * m[2][0];
        double d = 1.0 / (m[0][0] * c00 + m[0][1] * c01 + m[0][2] * c02);
        return {{{c00 * d, (m[0][2] * m[2][1] - m[0][1] * m[2][2]) * d, (m[0][1] * m[1][2] - m[0][2] * m[1][1]) * d},
                 {c01 * d, (m[0][0] * m[2][2] - m[0][2] * m[2][0]) * d, (m[0][2] * m[1][0] - m[0][0] * m[1][2]) * d},
                 {c02 * d, (m[0][1] * m[2][0] - m[0][0] * m[2][1]) * d, (m[0][0] * m[1][1] - m[0][1] * m[1][0]) * d}}};
    }

  private:
    M3 zip(const M3& o, double k) const {
        M3 r;
        for (int i = 0; i < 3; ++i)
            for (int j = 0; j < 3; ++j) r.a[i][j] = a[i][j] + k * o.a[i][j];
        return r;
    }
};

inline double clampd(double x, double lo, double hi) { return std::min(std::max(x, lo), hi); }

}  // namespace theawase
