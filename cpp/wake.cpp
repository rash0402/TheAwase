#include "theawase/wake.hpp"

namespace theawase {

void WakeField::accumulate(Fish& f, V2 thrust, double h) {
    if (!p_.enabled) return;
    const FishParams& fp = f.params->fish;
    f.wake_j -= thrust * h;
    f.wake_t += h;
    double amp = p_.tail_amplitude_ratio * fp.length;
    double freq = clampd(p_.strouhal * hyp(f.body.vel) / std::max(amp, 1e-6), p_.min_beat_frequency, p_.max_beat_frequency);
    if (f.wake_t < 0.5 / freq) return;
    V2 j = f.wake_j;
    f.wake_j = {};
    f.wake_t = 0.0;
    double mag = hyp(j);
    if (mag < p_.min_impulse) return;
    V2 tail = f.body.pos - f.body.axis() * (0.5 * fp.length);
    rings_.push_back({f.plane.point(tail), f.plane.vec(j), p_.ring_radius_ratio * fp.body_depth, mag});
    if (rings_.size() > size_t(p_.max_rings)) rings_.erase(rings_.begin());
}

void WakeField::step(double h) {
    double decay = std::exp(-h / p_.decay_time), log_term = std::log(8.0 / p_.core_ratio) - 0.25;
    size_t keep = 0;
    for (size_t i = 0; i < rings_.size(); ++i) {
        Ring r = rings_[i];
        r.impulse *= decay;
        double mag = norm(r.impulse);
        if (mag < p_.drop_fraction * r.i0) continue;
        double gamma = mag / (rho_ * kPi * r.radius * r.radius);
        double u_self = gamma / (4.0 * kPi * r.radius) * log_term;  // Kelvin の公式
        r.center += r.impulse * (u_self * h / mag);
        rings_[keep++] = r;
    }
    rings_.resize(keep);
}

V3 WakeField::ring_velocity(const V3& pt) const {
    V3 u;
    for (const Ring& k : rings_) {
        V3 r = pt - k.center;
        double r2 = dot(r, r), s2 = r2 + k.radius * k.radius, inv3 = 1.0 / (s2 * std::sqrt(s2)), inv5 = inv3 / s2;
        u += k.impulse * (2.0 * inv3 - 3.0 * r2 * inv5) + r * (3.0 * dot(r, k.impulse) * inv5);
    }
    return u / (4.0 * kPi * rho_);
}

WakeField::Breath WakeField::breath(const Fish& f, double t) const {
    Breath b;
    if (!p_.enabled || p_.vent_volume <= 0.0 || p_.vent_frequency <= 0.0 || f.suction.flow_speed() != 0.0) return b;
    long sum = 0;
    for (size_t k = 0; k < f.name.size(); ++k) sum += long(f.name[k]) * long(k + 1);
    double phase = double(sum % 97) / 97.0;
    b.q = f.params->wake.vent_volume * p_.vent_frequency * (1.0 - std::cos(2.0 * kPi * p_.vent_frequency * (t + phase / p_.vent_frequency)));
    b.mouth = f.mouth3();
    b.gill = f.plane.point(f.body.mouth() - f.body.axis() * (p_.gill_offset_ratio * f.params->fish.length));
    return b;
}

V3 WakeField::breath_velocity(const V3& pt, const Breath& b) const {
    auto source = [&](const V3& src, double q) {
        V3 r = pt - src;
        double d = std::max(norm(r), p_.vent_core);
        return r * (q / (4.0 * kPi) / (d * d * d));
    };
    return source(b.mouth, -b.q) + source(b.gill, b.q);
}

}  // namespace theawase
