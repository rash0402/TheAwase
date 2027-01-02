#include "theawase/groundbait.hpp"

namespace theawase {

void Groundbait::release(double volume, V2 at, double radius) {
    pending_ += volume;
    while (pending_ >= p_.parcel_volume) {
        pending_ -= p_.parcel_volume;
        Parcel* q = nullptr;
        for (auto& c : parcels_)
            if (!c.alive) { q = &c; break; }
        if (!q) return;
        double ang = rng_.uniform(0.0, 2.0 * kPi);
        q->pos = at + V2{std::cos(ang), std::sin(ang)} * radius;
        double d = p_.diameter_median * std::exp(p_.diameter_log_sigma * rng_.normal());
        d = clampd(d, p_.diameter_min, p_.diameter_max);
        double rg = (p_.density / env_.rho_w - 1.0) * env_.g;  // Ferguson & Church (2004)
        q->fall_speed = rg <= 0.0 ? 0.0 : rg * d * d / (p_.fc_c1 * env_.nu_w + std::sqrt(0.75 * p_.fc_c2 * rg * d * d * d));
        q->soluble = 1.0;
        q->origin_y = at.y;
        q->alive = true;
    }
}

void Groundbait::step(double dt, const std::vector<std::unique_ptr<Fish>>& fish, const std::function<V2(V2)>& water) {
    acc_t_ += dt;
    if (acc_t_ < p_.update_interval) return;
    const double h = acc_t_, spread = std::sqrt(2.0 * p_.eddy_diffusivity * h), melt = std::exp(-p_.dissolve_rate * h);
    acc_t_ = 0.0;
    for (auto& c : parcels_) {
        if (!c.alive) continue;
        V2 vel{0.0, -c.fall_speed};
        bool near = false;
        for (const auto& f : fish) near |= hyp(c.pos - f->body.pos) < p_.flow_radius;
        if (near) vel += water(c.pos);
        if (p_.eddy_diffusivity > 0.0) {
            double nx = rng_.normal(), ny = rng_.normal();
            c.pos += V2{nx, ny} * spread;
        }
        c.pos += vel * h;
        c.soluble *= melt;
        bool dead = c.soluble < p_.remaining_min || c.pos.y < c.origin_y - p_.max_fall;
        for (const auto& f : fish)
            if (f->suction.busy() && hyp(c.pos - f->body.mouth()) < 0.5 * std::max(f->suction.gape(), 1e-4)) dead = true;
        if (dead) c.alive = false;
    }
}

double Groundbait::scent_at(V2 pt, const ScentParams& s) const {
    double sum = 0.0;
    for (const auto& c : parcels_) {
        if (!c.alive) continue;
        double q = p_.dissolve_rate * c.soluble * p_.parcel_volume * p_.density * p_.soluble_fraction;
        double r = std::max(hyp(c.pos - pt), 1e-3);
        sum += q / (4.0 * kPi * s.diffusivity * r) * std::exp(-r / s.decay_length);
    }
    return sum;
}

std::optional<V2> Groundbait::nearest_to(V2 pt, double radius, V2 prefer) const {
    std::optional<V2> best;
    double key = 0.0;
    for (const auto& c : parcels_) {
        if (!c.alive || !(hyp(c.pos - pt) < radius)) continue;
        double k = hyp(c.pos - prefer);
        if (!best || k < key) {
            best = c.pos;
            key = k;
        }
    }
    return best;
}

}  // namespace theawase
