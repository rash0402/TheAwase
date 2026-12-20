"""仕掛けの静的設計（ウキのバランス＝オモリ量の決定）。

へら釣りでは「エサを付けない状態でトップが何目盛り出るか」でオモリを調整する。
ウキ直立・道糸たるみ・ハリスとオモリが真下に垂れた静止状態の力のつり合い
    ρ V_sub(e) = m_float + Σ m_h (1 − ρ/ρ_h) + m_s (1 − ρ/ρ_lead)
からオモリ質量 m_s を求める（e: トップ露出長）。
"""

from __future__ import annotations

from theawase.core.float_body import FloatBody
from theawase.core.params import EnvParams, HookParams, LineParams


def submerged_volume_upright(fb: FloatBody, exposure_length: float) -> float:
    """直立時、トップが exposure_length だけ水面上に出ているときの水没体積。"""
    s_wl = fb.total_length - exposure_length
    frac = ((s_wl - fb.s0) / fb.ds).clip(0.0, 1.0)
    return float((fb.vol * frac).sum())


def sinker_mass_for_exposure(
    fb: FloatBody, exposure_length: float, hook: HookParams, n_hooks: int, line: LineParams, env: EnvParams,
    line_load: float = 0.0,
) -> float:
    """エサ無しでトップが exposure_length 出るオモリの質量。line_load [N] は道糸がウキ足を下へ引く力。"""
    rho = env.rho_w
    v_sub = submerged_volume_upright(fb, exposure_length)
    hook_apparent = n_hooks * hook.mass * (1.0 - rho / hook.density)
    m = (rho * v_sub - fb.mass - hook_apparent - line_load / env.g) / (1.0 - rho / line.sinker_density)
    if m <= 0.0:
        raise ValueError("指定のトップ露出ではオモリ不要（ウキの浮力が不足）です")
    return m


def equilibrium_exposure(fb: FloatBody, hanging_apparent_mass: float, env: EnvParams) -> float:
    """ウキ下に見かけ質量 hanging_apparent_mass [kg] が吊られたときの直立平衡トップ露出長。"""
    target = (fb.mass + hanging_apparent_mass) / env.rho_w
    lo, hi = 0.0, fb.top_length
    if submerged_volume_upright(fb, 0.0) < target:
        return 0.0  # トップ全没
    if submerged_volume_upright(fb, hi) > target:
        return hi
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        if submerged_volume_upright(fb, mid) > target:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)
