"""物理コアの全パラメータ（SI 単位: m, kg, s, N, Pa、角度は rad）。

グループとキーの名前は数理モデル文書 `hooking_model.md` §10 / `hooking_params.json` と
一対一に対応させ、文書にない項目（ウキ形状・仕掛け寸法・行動層など）は同じグループの
拡張キーとして追加している。

ファイルからの読み込み（YAML / JSON のどちらも可）:

    params = load_params("params/default.yaml")

値は次のどちらの書き方でもよい。

    U_max: 1.0                                   # 値だけ
    U_max: {value: 1.0, unit: "m/s", status: placeholder, source: "..."}   # 文書JSONと同じ形

後者で unit を書いた場合は読み込み時に単位を検査する。書かなかった項目は既定値のまま。
未知のキーはタイプミスとみなしてエラーにする（先頭が "_" のキーは注記として無視）。
"""

from __future__ import annotations

import dataclasses
import json
import math
import types
import typing
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping


def P(default: Any = dataclasses.MISSING, unit: str = "-", *, factory: Any = dataclasses.MISSING, status: str = ""):
    """単位・区分つきのパラメータ定義。status は lit / derived / placeholder / standard / ext。"""
    md = {"unit": unit, "status": status}
    if factory is not dataclasses.MISSING:
        return field(default_factory=factory, metadata=md)
    return field(default=default, metadata=md)


# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class EnvParams:
    rho_w: float = P(998.0, "kg/m^3", status="standard")  # 20℃の淡水
    nu_w: float = P(1.0e-6, "m^2/s", status="standard")
    g: float = P(9.81, "m/s^2", status="standard")
    surface_tension: float = P(0.072, "N/m", status="standard")  # 拡張: ウキ喫水線
    # 水温。魚の活性（行動の速さ・頻度）だけに効かせる。吸引の運動学（t_g, U_max）は変えない:
    # 魚の捕食運動学は水温への依存が小さいという報告がある（Turingan & Sloan 2016, Q10≈1、コイ科ではない）
    water_temp: float = P(18.0, "degC", status="ext")


# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class FishParams:
    """魚体（文書 §4.1: 鉛直面内の剛体、中性浮力）。"""

    length: float = P(0.35, "m", status="placeholder")
    mass: float = P(0.8, "kg", status="placeholder")
    added_mass_coeff: float = P(0.2, "-", status="placeholder")
    frontal_area: float = P(0.004, "m^2", status="placeholder")
    drag_coeff: float = P(0.1, "-", status="placeholder")
    thrust_max: float = P(2.0, "N", status="placeholder")
    yaw_inertia: float = P(4.0e-3, "kg m^2", status="placeholder")
    # --- 拡張 ---
    yaw_damping: float = P(0.01, "N m s", status="placeholder")  # c_ψ（文書 §4.1 の式中、JSON 未定義）
    torque_max: float = P(0.05, "N m", status="placeholder")
    body_depth: float = P(0.12, "m", status="placeholder")  # 体高（魚体楕円・周囲流）
    body_width: float = P(0.04, "m", status="placeholder")  # 体幅（周囲流の等価球）
    mouth_offset: float = P(0.175, "m", status="placeholder")  # ℓ_m: 重心→口裂中心（突出なし）
    velocity_gain: float = P(8.0, "1/s", status="ext")  # 目標速度への追従ゲイン（行動層→推力）
    heading_kp: float = P(60.0, "1/s^2", status="ext")
    heading_kd: float = P(14.0, "1/s", status="ext")
    # 魚の数 = 寄りの密度の軸（活性とは別。釣り人は密度が上がるとツンが小さくなり、体が糸に触れるアタリが増えると言う。
    # 調査レポート「ヘラブナのアタリとウキ挙動」§3）
    count: int = P(1, "-", status="ext")
    home_spread: float = P(0.15, "m", status="placeholder")  # 2 尾目からの待機位置を散らす半径
    home_offset: tuple[float, float] = P((0.5, -0.15), "m", status="ext")  # 下バリのエサから見た待機位置
    # 魚の面の水平角 χ（竿の鉛直面からのずれ）の分布の半幅: χ ~ U[−yaw_spread, yaw_spread]（投ごとに 1 回）。
    # π/2 で、下の near_side_prob = 0.5 と合わせて全方位から寄る（寄る方位に偏りがないという仮定）。0 で竿の面の中だけ
    yaw_spread: float = P(1.5707963267948966, "rad", status="placeholder")
    # 待機位置をエサより竿の側（−x）に置く確率。0 で必ず沖側（魚が毎回沖から寄る従来の偏り）、0.5 で偏りなし
    near_side_prob: float = P(0.5, "-", status="placeholder")
    # 咥えた後に向きを変える量 Δχ ~ U[−turn_spread, turn_spread]（魚体の中心まわり）と、その速さの上限。
    # オモリの真下から離れた魚が向きを変えると、糸が口の横から来て口角に掛かりうる（Johannes 1981 の機序）。
    # 量と速さの実測はない。0 で向きを変えない
    turn_spread: float = P(0.7853981633974483, "rad", status="placeholder")
    turn_rate: float = P(1.0, "rad/s", status="placeholder")  # behavior.max_turn_rate（首振り制限）と同じ値
    # 狙うエサの方へ水平に向きを変える速さ = track_gain × 向きの誤差 + エサと自分の動きの見越し（上限 turn_rate。§7.28）
    track_gain: float = P(4.0, "1/s", status="placeholder")


# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class SuctionParams:
    """吸引摂餌（文書 §3）。"""

    gape_rest: float = P(0.005, "m", status="derived")
    gape_max: float = P(0.015, "m", status="derived")
    t_peak_gape: float = P(0.034, "s", status="derived")  # キンギョの値（Staab et al. 2012）。体格の補正なしで借用
    flow_peak_ratio: float = P(1.75, "-", status="lit")
    U_max: float = P(1.0, "m/s", status="placeholder")
    alpha_gape: float = P(2.0, "-", status="lit")
    alpha_flow: float = P(2.0, "-", status="lit")
    kappa: float = P(2.8, "-", status="derived")
    xi_max: float = P(2.0, "-", status="derived")
    angular_exponent: float = P(2.0, "-", status="placeholder")
    # 吸い込み開始から口を閉じ始めるまで。close_time と合わせて 0.20 s（ユーザーの選択。調査メモ §7.27）。
    # コイの取り込み相は 0.26 ± 0.04 s（Provini et al. 2022）で、それよりやや短い
    duration: float = P(0.17, "s", status="placeholder")
    cavity_length: float = P(0.03, "m", status="placeholder")
    cavity_radius: float = P(0.008, "m", status="placeholder")
    protrusion_max: float = P(0.006, "m", status="placeholder")
    # --- 拡張 ---
    # 流速のピークの後に続く流れ（U_max に対する比）。キンギョは高い流速が残りの間続くことが多い（Staab et al. 2012）。値は仮置き
    flow_sustain: float = P(0.7, "-", status="placeholder")
    mouth_width: float | None = P(None, "m", status="ext")  # W_m（None なら gape_max、文書 §3.2）
    close_time: float = P(0.03, "s", status="placeholder")  # 吸い込み終了→保持開口 G_h まで閉じる時間
    window_start: float = P(1.5, "-", status="ext")  # 窓関数 S(ξ) を下げ始める ξ（文書 §3.3 の例）
    cavity_wall_damping: float = P(0.05, "N s/m", status="placeholder")  # 閉口保持中に口腔壁・咽頭がエサを保持する粘性抵抗


@dataclass(frozen=True)
class HoldParams:
    """保持と吐き出し判断（文書 §4.2）。"""

    gape_hold: float = P(0.004, "m", status="derived")
    T_hold_median: float = P(0.5, "s", status="placeholder")
    T_hold_logsigma: float = P(0.5, "-", status="placeholder")
    tension_detect: float = P(0.02, "N", status="placeholder")
    reaction_latency: float = P(0.10, "s", status="placeholder")
    lambda_0: float = P(0.0, "1/s", status="placeholder")
    beta_T: float = P(50.0, "1/(N s)", status="placeholder")


@dataclass(frozen=True)
class ExpelParams:
    U_exp: float = P(0.5, "m/s", status="placeholder")
    duration: float = P(0.05, "s", status="placeholder")


@dataclass(frozen=True)
class SizeParams:
    """魚ごとの大きさ。World(lengths=...) で 1 尾ずつ体長を与えたときに使う（調査メモ §7.34）。

    `fish`・`suction` などの値は体長 fish.length の魚のもの（基準）とし、ほかの体長へは for_length が相似で直す。
    """

    # 体長の分布: 対数正規を [length_min, length_max] に切る。中央値は例会の釣果（1 枚平均 0.27〜1.2 kg、多くは 0.4〜0.7 kg）を、
    # 基準の体重（0.35 m で 0.8 kg）の体長の 3 乗で直した桁。1 つの釣り場の中でのばらつきの資料はなく、幅は仮置き
    length_median: float = P(0.30, "m", status="empirical")
    length_logsigma: float = P(0.15, "-", status="placeholder")
    length_min: float = P(0.20, "m", status="placeholder")
    length_max: float = P(0.45, "m", status="placeholder")
    # 吸い込みの流速のピーク ∝ 体長^0.78 ± 0.18（ブルーギル。Holzman et al. 2008, J. Exp. Biol. 211:2658）
    flow_exponent: float = P(0.78, "-", status="lit")
    # 口の開きのピークまでの時間 ∝ 体長^0.31 ± 0.07（オオクチバス。Wainwright & Richard 1995 が引く Richard & Wainwright 1995）
    gape_time_exponent: float = P(0.31, "-", status="lit")


# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class BaitParams:
    diameter: float = P(0.008, "m", status="placeholder")
    density: float = P(1020.0, "kg/m^3", status="placeholder")  # なじみ幅が約3目盛りになる値。グルテンは軽くなじみが浅い（marukyu、経験則）
    drag_coeff: float = P(0.47, "-", status="standard")  # 参考値（実装は Re 依存の Clift–Gauvin 式）
    added_mass_coeff: float = P(0.5, "-", status="lit")
    dissolve_rate: float = P(0.01, "1/s", status="placeholder")  # 体積の減衰率 k_m
    # --- 拡張 ---
    use_re_dependent_drag: bool = P(True, "-", status="ext")  # False なら drag_coeff 一定
    dissolve_flow_ref: float = P(0.05, "m/s", status="placeholder")  # 相対流速による溶解促進の基準速度
    min_diameter: float = P(0.0015, "m", status="placeholder")  # これ未満でエサ落ち
    hook_hold_force: float = P(0.05, "N", status="placeholder")  # ハリがエサから抜ける張力
    on_upper: bool = P(True, "-", status="ext")
    on_lower: bool = P(True, "-", status="ext")


@dataclass(frozen=True)
class HookParams:
    mass: float = P(3.0e-5, "kg", status="placeholder")
    shank_length: float = P(0.008, "m", status="placeholder")
    gap: float = P(0.004, "m", status="placeholder")
    wire_diameter: float = P(0.0005, "m", status="placeholder")
    point_angle: float = P(0.0, "rad", status="placeholder")
    seat_depth: float = P(0.002, "m", status="placeholder")
    barbless: bool = P(True, "-", status="placeholder")
    # 文書 v0.1 は 0.3。0.3 では最適タイミングでも口掛かり率が約 2 割のため 0.5 に変更（2026-12-19、要同定）
    mu_point: float = P(0.5, "-", status="placeholder")
    # --- 拡張 ---
    point_length: float = P(0.002, "m", status="placeholder")  # ℓ_pt（文書 §5.1 の式中、JSON 未定義）
    density: float = P(7850.0, "kg/m^3", status="standard")


@dataclass(frozen=True)
class TissueParams:
    """口唇組織の穿刺（文書 §7、Mahvash & Dupont 2010 の形を借用）。"""

    f_rupture_0: float = P(0.8, "N", status="placeholder")
    f_rupture_inf: float = P(0.4, "N", status="placeholder")
    # 飽和速度。論文の v_s は「動的な力が最大の 90% に達する速度 5δ_r/τ_s」（式 34–35、ブタ心臓と注射針で 35 と 70 mm/s）で、
    # ここでは同じ桁の値を破断力の e 折れ速度として借りている（論文の定義そのものではない）
    v_sat: float = P(0.05, "m/s", status="derived")
    tau_s: float = P(0.5, "s", status="derived")  # 以下 k_dynamic まで、同論文のブタ心臓の値（口唇の実測ではない）
    k_static_1: float = P(26.0, "N/m", status="derived")
    k_static_2: float = P(1.0e4, "N/m^2", status="derived")
    k_dynamic: float = P(46.0, "N/m", status="derived")
    cutting_force: float = P(0.2, "N", status="placeholder")
    friction_per_depth: float = P(50.0, "N/m", status="placeholder")
    # --- 拡張 ---
    shallow_timeout: float = P(0.1, "s", status="placeholder")  # τ_out（文書 §7.6）
    lip_radius: float = P(0.002, "m", status="placeholder")  # 口唇の縁の曲率半径（接触点の法線を決める）


# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class LineParams:
    E: float = P(2.5e9, "Pa", status="placeholder")
    main_diameter: float = P(1.65e-4, "m", status="placeholder")
    tippet_diameter: float = P(1.17e-4, "m", status="placeholder")
    tippet_length: float = P(0.45, "m", status="inherited")  # 下バリス
    tippet_break: float = P(6.0, "N", status="placeholder")
    damping_ratio: float = P(0.05, "-", status="placeholder")
    normal_drag_coeff: float = P(1.2, "-", status="standard")
    sinker_mass: float | None = P(None, "kg", status="placeholder")  # None ならトップ露出から自動計算
    # --- 拡張 ---
    tippet_upper_length: float = P(0.35, "m", status="ext")  # 上バリス（2本バリ）
    main_break: float = P(19.6, "N", status="placeholder")
    air_length: float = P(2.60, "m", status="ext")  # 竿先〜ウキ足の直線距離の基準（初期配置: 直線距離 = initial_slack_ratio × これ）
    float_to_sinker: float = P(0.80, "m", status="ext")  # ウキ足〜オモリ（≒タナ）
    initial_slack_ratio: float = P(0.97, "-", status="ext")  # 初期配置: 竿先〜トップ距離 / 自然長
    # --- 沈む道糸（多リンク、core/mainline.py） ---
    main_line_model: str = P("sinking", "-", status="ext")  # straight=一直線の片側ばね（従来）, sinking=沈む多リンク
    main_density: float = P(1140.0, "kg/m^3", status="standard")  # ナイロン
    main_links: int = P(16, "-", status="ext")  # 竿先〜ウキ足の区間数
    main_tangent_drag_coeff: float = P(0.02, "-", status="placeholder")  # 軸方向の摩擦抗力係数
    # 法線抗力係数 C_D = a·Re^b（Re は糸径基準、1〜1e4 に制限）。山邉・熊本・西原（精密工学会誌 71(11), 2005）の同定式、
    # 山邉ら（同 72(7):895–902, 2006）式 (13) に引用。a=0 なら normal_drag_coeff（一定）を使う
    main_cd_coeff: float = P(4.4123, "-", status="lit")
    main_cd_exponent: float = P(-0.2027, "-", status="lit")
    # 低 Re の下限: C_D = max(上の式, White の円柱近似 1 + 10 Re^(-2/3))。山邉らの式は Re ≈ 20 以上（アワセの速さ）で同定され、
    # 沈む糸の Re ≈ 1 では C_D を約 1/3 に見積もる（Lamb 1911 の理論・Tritton 1959 の実測は C_D ≈ 11〜14）。False で従来どおり
    main_cd_white_floor: bool = P(True, "-", status="lit")
    # ウキ下の道糸・ハリスの法線抗力にも上の Re 依存の C_D を使う（False で normal_drag_coeff 一定。低 Re で約 1/10 に過小）
    tether_cd_re: bool = P(True, "-", status="lit")
    main_added_mass_coeff: float = P(1.0, "-", status="standard")  # 円柱の法線方向の付加質量係数
    main_sink_depth: float = P(0.20, "m", status="placeholder")  # 初期配置で沈めた道糸の最深部の水深（道糸を沈める）
    main_sink_span: float = P(0.5, "-", status="placeholder")  # 最深部の位置（ウキ足から竿先までの水平距離に対する比）
    main_entry_span: float = P(0.15, "-", status="placeholder")  # 水面に出る点の位置（竿先からの水平距離の比）
    # 糸（ハリス・ウキ〜オモリ・沈む道糸）の抗力を、魚の流れ（体の双極子流＋吸い込み流）に対する相対速度で求める。
    # False なら静水（2026-12-21 以前の挙動）。調査レポート「ヘラブナのアタリとウキ挙動」§2.3
    tether_water_flow: bool = P(True, "-", status="ext")
    sinker_density: float = P(11340.0, "kg/m^3", status="standard")
    sinker_drag_shape_factor: float = P(1.5, "-", status="placeholder")
    sinker_added_mass_coeff: float = P(0.5, "-", status="standard")


@dataclass(frozen=True)
class RodParams:
    length: float = P(3.6, "m", status="placeholder")
    tip_mass_eq: float = P(0.02, "kg", status="placeholder")
    f1: float = P(3.0, "Hz", status="placeholder")
    zeta: float = P(0.05, "-", status="placeholder")
    # --- 拡張 ---
    prbm_gamma: float = P(0.85, "-", status="lit")  # 擬似剛体モデルの特性半径係数（Howell 2001）
    pivot: tuple[float, float] = P((0.0, 0.5), "m", status="ext")  # 竿掛けの位置
    angle: float = P(-0.167, "rad", status="empirical")  # 初期仰角。穂先が水深約 10 cm に入る（穂先は 10 cm 以上沈める、両うどんのヘラブナ釣り 2022）
    # 穂先の水中部分の抵抗（法線方向の Morison 抗力。C_D は道糸と同じ Re の式 line.main_cd_*）。0 で無効
    tip_diameter: float = P(1.0e-3, "m", status="placeholder")  # 穂先付近の竿の外径（へら竿の穂先 約 0.8〜1.2 mm と仮定）
    water_drag_points: int = P(8, "-", status="ext")  # 水中部分を分ける積分点の数


@dataclass(frozen=True)
class FloatSegment:
    """ウキの部位（下端から順）。半径は下端→上端で線形（円錐台）。"""

    name: str = P("part", "-")
    length: float = P(0.01, "m")
    r_bottom: float = P(0.001, "m")
    r_top: float = P(0.001, "m")
    density: float = P(500.0, "kg/m^3")


def _default_float_segments() -> tuple[FloatSegment, ...]:
    # 典型的なへらウキ（パイプトップ・羽根ボディ・カーボン足）。径は市販品の公称値に合わせた
    # （細いムクトップ 外径 元 0.8 mm→先 0.6 mm・長さ 15 cm、ボディ径 約 6.2 mm、足径 約 1.0 mm）
    return (
        FloatSegment("foot", 0.060, 0.0005, 0.0005, 1600.0),
        FloatSegment("body_lower", 0.030, 0.0008, 0.0031, 200.0),
        FloatSegment("body_mid", 0.030, 0.0031, 0.0031, 200.0),
        FloatSegment("body_upper", 0.030, 0.0031, 0.0004, 200.0),
        FloatSegment("top", 0.150, 0.0004, 0.0003, 900.0),
    )


@dataclass(frozen=True)
class FloatParams:
    segments: tuple[FloatSegment, ...] = P(unit="-", factory=_default_float_segments, status="placeholder")
    top_segment: str = P("top", "-")
    mark_spacing: float = P(0.010, "m", status="placeholder")
    slice_length: float = P(0.004, "m", status="ext")
    exposure_marks_unbaited: float = P(10.0, "-", status="ext")  # エサ無しのトップ露出 → オモリ自動計算。エサ落ち目盛りは「トップの付け根から 3 分の 1 くらい上」（マルキユー、経験則）
    added_mass_coeff_normal: float = P(1.0, "-", status="standard")  # 円柱
    # 軸方向の付加質量 / 排水質量。細長比約 15 の回転楕円体で 0.01〜0.02（Lamb の表、要原典確認）。
    # 2026-12-21 に 0.05 → 0.015（調査レポート「ヘラブナのアタリとウキ挙動」§5-9）
    added_mass_ratio_axial: float = P(0.015, "-", status="derived")
    end_drag_coeff: float = P(0.3, "-", status="placeholder")
    # 軸方向の線形減衰 / 濡れ面積。山邉・熊本・西原（2007, スポーツ産業学研究 17(2):1–12）の c = 0.029 N·s/m（浸水面積 0.0123 m²）から
    side_damping_per_area: float = P(2.35, "N s/m^3", status="derived")
    contact_angle: float = P(1.5708, "rad", status="placeholder")  # π/2 で表面張力の鉛直成分ゼロ
    # 動く接触線の粘性摩擦（周長あたり）。Guo et al. 2013（PRL 111, 026101）の ξ ≈ 0.8πdη から 0.8η。
    # 2026-12-21 以前は 0.5（実測の約 600 倍で、ウキ単体の減衰の大半を占めていた）
    contact_line_friction: float = P(0.0008, "Pa s", status="derived")
    # 接触角ヒステリシス Δcosθ = cosθ_r − cosθ_a。喫水線の静止摩擦 F_h = γ·πd·Δcosθ（メニスカスの不感帯）。
    # 塗装したトップで 0.05〜0.2 の幅を想定（実測なし）。0 で無効。
    # 0.05 でも不感帯は約 0.2 目盛りで、魚の流れによる 0.4 mm 前後の揺れがすべて隠れる。実物の自由減衰試験で
    # 確かめるまで既定は 0（調査レポート §5-8 の注意）
    meniscus_hysteresis: float = P(0.0, "-", status="placeholder")
    # 道糸の竿側がウキに掛かる位置（下端からの弧長）。へらウキは足をウキゴムで道糸に留めるので、
    # 竿からの張力は上側のウキゴム（足の上端付近）に掛かり、オモリ側は下端に掛かる
    main_line_attach: float = P(0.055, "m", status="ext")


# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class BehaviorParams:
    """行動層（文書 §4.2 の出力以外の振る舞い: 接近・品定め・事後動作）。"""

    hunger: float = P(0.6, "-", status="ext")
    caution: float = P(0.4, "-", status="ext")
    scent_threshold: float = P(2.0e-4, "kg/m^3", status="placeholder")
    reapproach_distance: float = P(0.06, "m", status="placeholder")  # 品定め中に狙いがこれ以上離れたら寄り直す
    approach_speed: float = P(0.08, "m/s", status="placeholder")
    inspect_distance: float = P(0.035, "m", status="placeholder")
    inspect_time_mean: float = P(1.5, "s", status="placeholder")
    inspect_sway_amplitude: float = P(0.008, "m", status="placeholder")
    inspect_sway_period: float = P(1.6, "s", status="placeholder")
    strike_distance: float = P(0.008, "m", status="placeholder")  # 吸い込みを始める口〜エサ中心距離
    strike_speed: float = P(0.05, "m/s", status="placeholder")
    # 取り込み後の事後動作 m ∈ (stay, rise, dive, back) の基準確率 p0(m)（文書 v0.2 §4.4 の softmax）
    hold_motion_prior: tuple[float, float, float, float] = P((0.55, 0.2, 0.15, 0.1), "-", status="placeholder")
    motion_k_activity: float = P(2.0, "-", status="placeholder")  # k_a: 活性が高いほど rise/dive が増える（符号のみ経験則）
    motion_k_bottom: float = P(1.0, "-", status="placeholder")  # k_b: 底釣りでは食い上げ（rise）が増える（符号のみ経験則）
    activity_mean: float = P(0.5, "-", status="placeholder")  # ā: 活性の基準値
    bottom_fishing: bool = P(False, "-", status="ext")  # I_b: 底釣りなら true（現在の仕掛けは宙釣り）
    hold_back_speed: float = P(0.03, "m/s", status="placeholder")  # 事後動作 back（咥えて後ずさり）の速さ
    hold_down_speed: float = P(0.03, "m/s", status="placeholder")
    hold_up_speed: float = P(0.04, "m/s", status="placeholder")
    hold_dive_speed: float = P(0.15, "m/s", status="placeholder")
    retreat_speed: float = P(0.10, "m/s", status="placeholder")
    retreat_time: float = P(0.5, "s", status="placeholder")
    cooldown_time: float = P(2.0, "s", status="placeholder")
    # 姿勢: ヘラブナは水平に近い姿勢を保ち、エサに寄る・吸い込むときもゆるやかに頭を下げる程度。
    # 2D 鉛直面では向き（左右）を変えると体が縦を通ってしまうので、向きは保ち、仰角（ピッチ）だけを制限する
    max_pitch_cruise: float = P(0.25, "rad", status="placeholder")  # 回遊・離脱時のピッチ上限（約 14°）
    max_pitch_feed: float = P(0.5, "rad", status="placeholder")  # 接近・品定め・吸い込み・保持時のピッチ上限（約 29°）
    max_pitch_flee: float = P(0.7, "rad", status="placeholder")  # 掛かって潜るときのピッチ上限（約 40°）
    # 食い上げ: エサを咥えて持ち上げた後、反転して頭を下げて引き込む（消し込み）。実釣ではこの引き込みでの合わせが掛かりやすい
    kuiage_rise_time: float = P(0.35, "s", status="placeholder")  # 食い上げ（上昇）の継続時間の平均（指数分布、文書 v0.2 §4.4）
    p_rise_then_dive: float = P(0.5, "-", status="placeholder")  # 上昇の後に潜行（引き込み）へ移る確率 p_rd（文書 v0.2 §4.4）
    # 吐き出しがうまくいかないとき（ハリが口唇に掛かっている等）は首を振って外す
    spit_timeout: float = P(0.5, "s", status="placeholder")
    # --- 2026-12-19 調査で追加（docs/research/hera_feeding.md） ---
    # 水温と活性: 活性 a = clip(hunger · Q10^((T − T_ref)/10), 0, 1)。T < T_min では寄らない
    activity_q10: float = P(2.0, "-", status="placeholder")  # 行動の速さ・頻度の温度係数（代謝の一般的な値を仮置き）
    activity_temp_ref: float = P(20.0, "degC", status="placeholder")
    feeding_temp_min: float = P(4.0, "degC", status="empirical")  # エサを食べる限界水温（マルキユー基礎知識 01、経験則）
    # サワリ: 品定め中に、エサの周りに漂うバラケ・溶けた粒子を小さく吸う（ポアソン過程、文書 v0.2 §4.4 の ν_bara）。
    # ヘラブナは鰓耙 106〜120 本の濾過食者で、コイ科は浮遊粒子を低強度の吸い込みの繰り返しで摂る（Sibbing 1984 の gulping）
    nibble_rate: float = P(1.2, "1/s", status="placeholder")  # ν_bara（活性 a を掛ける）
    nibble_intensity: float = P(0.5, "-", status="placeholder")  # 小吸引の強さ（U_max と開口の増分に掛ける比）
    nibble_reach: float = P(0.010, "m", status="placeholder")  # 小吸引で狙う粒子の、エサ中心からの距離
    # 飲み込み: 保持中にハザード λ_sw·a で起き、エサとハリを口腔の奥へ運ぶ（文書 v0.2 §4.4）
    swallow_rate: float = P(0.4, "1/s", status="placeholder")
    # 潜行（消し込み）を選んだ魚は深く食い込んでいる: 保持時間の上限を dive_hold_factor 倍にし、飲み込みのハザードを
    # dive_swallow_factor 倍にする。釣り人の「消し込みは即アワセ（ハリを飲まれる前に）」に合わせた遷移で、
    # 掛かり率は書き込まない（ユーザー判断 2026-12-21、調査メモ §7.20）。学術的な裏づけはない。1.0 で従来どおり
    dive_hold_factor: float = P(2.5, "-", status="empirical")
    dive_swallow_factor: float = P(4.0, "-", status="empirical")
    # 潜行で沈み続ける時間の平均（指数分布）。過ぎたら保持したままその場に移る（食い上げの kuiage_rise_time と同じ形）。
    # 終わりがないと、飲み込みと重なったときに 10 s・1 m 以上も潜り続けていた。実測はない
    dive_time: float = P(1.0, "s", status="placeholder")
    # 咥えた後の動き（上昇・潜行・後退）の速さを 0 から立ち上げる時間。いきなり目標の速さを指令すると、ハリスの
    # 衝撃張力（速さ × √(ばね定数 × オモリの質量) ≒ 50 mN）がエサの保持力 bait.hook_hold_force に届き、潜った魚の大半が自分でハリを抜いていた。実測はない
    motion_ramp_time: float = P(0.25, "s", status="placeholder")
    # 飲み込んだ魚はエサを食べている: その時点で保持時間の上限を swallow_hold_factor 倍に延ばす（吐き出しの決定は
    # 張力のハザードか延びた上限で起きる）。延ばさないと約 0.5 s 後に吐いて喉の狭まりが開き、エサが口腔へ戻っていた。
    # 「飲まれたら喉の奥に掛かる」に合わせた遷移で、学術的な裏づけはない。1.0 で従来どおり
    swallow_hold_factor: float = P(3.0, "-", status="empirical")
    # 吐き出しの後の再吸い込み: 同じエサを繰り返し咥えては吐く（味の評価の繰り返し）。確率に活性 a を掛ける
    regrasp_prob: float = P(0.6, "-", status="placeholder")
    # ウワズリ: 空振り・すっぽ抜け・エサが目の前で跳ねたときに警戒し、泳層が浮く（文書 v0.2 §4.3 の Δc_miss, Δy_uw）
    # 警戒と泳層の浮きを持ち越すのは、竿を動かしてから angler_blame_time 以内の出来事だけ。魚が自分で外したときは短く離れるだけ
    angler_blame_time: float = P(1.0, "s", status="placeholder")
    miss_caution_gain: float = P(0.15, "-", status="placeholder")
    miss_rise: float = P(0.05, "m", status="placeholder")
    spook_speed: float = P(0.3, "m/s", status="placeholder")  # 魚の口から spook_radius 以内でエサがこれより速く動くと驚く
    spook_radius: float = P(0.15, "m", status="placeholder")
    mood_recovery: float = P(0.3, "-", status="placeholder")  # 1 投ごとに警戒・浮きが元へ戻る割合
    # 回頭（ピッチ）の速さの上限。逃走以外の全状態で体軸角の指令をこの速さで動かす（0 で無制限）
    max_turn_rate: float = P(1.0, "rad/s", status="placeholder")
    # 誘い（竿でウキを 1〜2 目盛り沈めて戻す）: 品定め中にエサが lure_speed_min〜spook_speed で動くと、
    # 確率 lure_response·a で品定めを切り上げ、lure_delay 後に吸い込む（誘いの一拍後のチクッ: マルキユー基本テクニック 15）
    lure_speed_min: float = P(0.01, "m/s", status="placeholder")
    lure_response: float = P(0.7, "-", status="placeholder")
    lure_delay: float = P(0.4, "s", status="empirical")
    # --- 2026-12-20 追加: 刻み・ムズッ（docs/research/hera_feeding.md §7.13） ---
    # ムズッ: 活性が低いと、確率 muzu_prob·(1 − a) で弱く吸い込む（口は大きく開け、流速だけ muzu_scale 倍）。
    # エサが口の奥へ速く運ばれないので、ハリスがオモリを鋭く引かず、ウキは押さえるように小さく沈む
    # （経験則: 決めアタリの「ムズッ」は半目盛り〜1目盛り、寒い時期・底釣りで多い）。
    # 0.55 以下ではハリスの張力に負けてエサが口から抜ける（2026-12-20 の試行）
    muzu_prob: float = P(1.0, "-", status="placeholder")
    muzu_scale: float = P(0.65, "-", status="placeholder")
    # 刻み: 取り込み後に「その場」を選んだとき、確率 kizami_prob で咥えたまま頭を小刻みに沈める
    # （周期 1/kizami_rate のうち kizami_duty の間だけ kizami_speed で沈む）。保持は kizami_hold_factor 倍に延びる。
    # ハリスが張ったまま魚が段々に沈むので、ウキが小刻みに沈む（経験則「刻み・もぐもぐ・押さえ込み」）。
    # 周期はコイの口内処理での流れの反転周期 0.58 ± 0.12 s（Provini et al. 2022）から 1/0.58 ≈ 1.7 Hz とした。
    # 口内処理の周期で頭も動くというのは仮定。頭の動きの大きさ・刻みの起きる確率は仮置き
    kizami_prob: float = P(0.4, "-", status="placeholder")
    kizami_rate: float = P(1.7, "1/s", status="derived")
    kizami_duty: float = P(0.4, "-", status="placeholder")
    kizami_speed: float = P(0.05, "m/s", status="placeholder")
    kizami_hold_factor: float = P(3.0, "-", status="placeholder")


@dataclass(frozen=True)
class ScentParams:
    diffusivity: float = P(2.0e-4, "m^2/s", status="placeholder")
    decay_length: float = P(0.6, "m", status="placeholder")


@dataclass(frozen=True)
class GroundbaitParams:
    """バラケ（上バリの集魚エサ）の粒子系（core/groundbait.py）。"""

    enabled: bool = P(True, "-", status="ext")  # False で粒子なし（サワリの狙いはエサの手前の決め打ちに戻る）
    on_upper: bool = P(True, "-", status="ext")  # 上バリがバラケ、下バリが食わせ（セット釣り）
    upper_dissolve_factor: float = P(3.0, "-", status="placeholder")  # バラケのほどける速さ（bait.dissolve_rate に対する倍率）。待つだけなら径 8 mm が約 2 分半で落ちる（調査メモ §7.23）
    lower_dissolve_factor: float = P(0.2, "-", status="placeholder")  # 食わせ（グルテン・ウドン等）は持ちがよく、ほとんど溶けない［経験則］
    release_fraction: float = P(0.9, "-", status="placeholder")  # ほどけた体積のうち粒子になる割合（残りはその場で溶けて匂い）
    parcel_volume: float = P(1.5e-9, "m^3", status="ext")  # 代表粒子 1 個が表す体積（径 8 mm のエサの約 1/180）
    max_parcels: int = P(400, "-", status="ext")
    density: float = P(1100.0, "kg/m^3", status="placeholder")  # 水を含んだ麸・粉の粒子
    diameter_median: float = P(4.0e-4, "m", status="placeholder")  # 粒径の中央値（対数正規）
    diameter_log_sigma: float = P(0.6, "-", status="placeholder")
    diameter_min: float = P(1.0e-4, "m", status="placeholder")
    diameter_max: float = P(2.0e-3, "m", status="placeholder")
    fc_c1: float = P(18.0, "-", status="lit")  # Ferguson & Church (2004) の C1（Stokes）
    fc_c2: float = P(1.0, "-", status="lit")  # 同 C2（自然粒子。滑らかな球は 0.4）
    eddy_diffusivity: float = P(1.0e-5, "m^2/s", status="placeholder")  # 止水の池の乱れによる拡散
    dissolve_rate: float = P(0.05, "1/s", status="placeholder")  # 粒子の可溶分が匂いとして溶ける率 k_p
    soluble_fraction: float = P(0.7, "-", status="placeholder")  # 粒子の質量のうち溶けて匂いになる割合
    remaining_min: float = P(0.05, "-", status="ext")  # 可溶分がこれ未満で消す
    max_fall: float = P(1.0, "m", status="ext")  # 出たエサよりこれ以上沈んだら消す（底・タナの外）
    update_interval: float = P(0.005, "s", status="ext")  # 粒子をまとめて進める間隔
    flow_radius: float = P(0.15, "m", status="ext")  # 魚の流れを評価する、魚の中心からの距離
    nibble_search: float = P(0.03, "m", status="placeholder")  # サワリで狙う粒子を探す、狙いのエサからの距離


@dataclass(frozen=True)
class SimParams:
    dt_phys: float = P(1.0e-3, "s", status="placeholder")
    dt_strike: float = P(1.0e-4, "s", status="placeholder")
    # --- 拡張 ---
    max_omega_dt: float = P(1.0, "-", status="ext")  # 安定条件（最大固有角振動数×刻み）。超えると自動分割
    # 1 フレームで進める物理時間の上限。長くすると、計算が遅れたときに次のフレームがさらに重くなり数 fps まで落ちる
    max_frame_time: float = P(0.0333, "s", status="ext")
    max_acceleration: float = P(5.0e3, "m/s^2", status="ext")
    max_angular_acceleration: float = P(5.0e4, "rad/s^2", status="ext")
    seed: int = P(0, "-", status="ext")


@dataclass(frozen=True)
class WakeParams:
    """魚の後流（渦輪）と呼吸の流れ（core/wake.py）。調査レポート「ヘラブナのアタリとウキ挙動」§2.3, §2.5。"""

    enabled: bool = P(True, "-", status="ext")  # False で渦輪も呼吸の流れも出さない
    # 尾の振動数 f = St·U/(tail_amplitude_ratio·L)。St 0.2〜0.4（Taylor et al. 2003, Nature 425:707）、
    # 尾の振幅は体長の約 0.2（Bainbridge 1958, J. Exp. Biol. 35:109）
    strouhal: float = P(0.3, "-", status="lit")
    tail_amplitude_ratio: float = P(0.2, "-", status="lit")
    min_beat_frequency: float = P(0.5, "Hz", status="placeholder")  # 止まっていても胸びれで姿勢を保つ
    max_beat_frequency: float = P(4.0, "Hz", status="placeholder")
    ring_radius_ratio: float = P(0.3, "-", status="placeholder")  # 渦輪の半径 / 体高
    core_ratio: float = P(0.2, "-", status="placeholder")  # 渦核の半径 / 渦輪の半径（Kelvin の公式の a/R）
    # インパルスの減衰の時定数。キンギョの後流は 30 s 以上構造を保つ（Hanke et al. 2000）が、流速の減り方の実測はない
    decay_time: float = P(5.0, "s", status="placeholder")
    drop_fraction: float = P(0.02, "-", status="ext")  # |I| が放出時のこの割合を下回った渦輪は捨てる
    min_impulse: float = P(1.0e-6, "N s", status="ext")  # これより小さい運動量は渦輪にしない
    max_rings: int = P(60, "-", status="ext")
    # 呼吸: 1 回換気量（コイ 200〜300 g で約 2.25 ml, Kłyszejko et al. 2003。体重 0.8 kg に比例で拡大）と換気頻度
    # （19 ℃で 21.8 回/分, Moffitt & Crawshaw 1983）
    vent_volume: float = P(6.0e-6, "m^3", status="derived")
    vent_frequency: float = P(0.363, "Hz", status="lit")
    gill_offset_ratio: float = P(0.2, "-", status="placeholder")  # 口から鰓蓋までの距離 / 体長
    vent_core: float = P(0.005, "m", status="ext")  # 点の湧き出し・吸い込みの頭打ちの半径


@dataclass(frozen=True)
class ContactParams:
    """魚体と糸（ハリス・ウキ〜オモリ）の接触（2.5D、world.World._contact）。調査レポート §2.4, §5-7。"""

    enabled: bool = P(True, "-", status="ext")
    # 魚体を楕円体（半軸 = 体長/2・体高/2・体幅/2）とし、その何倍で接触とみなすか（ひれを含む外形の仮置き）
    hull_scale: float = P(1.0, "-", status="placeholder")
    # ζ ポイント（Sulaeman et al. 1999）: 吻端から体長のこの割合より前に触れると後退、後ろなら前進を続ける。位置は要原典確認
    zeta_point: float = P(0.35, "-", status="placeholder")
    # 前で触れたとき驚いて離れる確率（後ろで触れたときは反応しない）
    front_alarm_prob: float = P(0.5, "-", status="placeholder")
    # 吐いた・抜けた直後のその魚とそのハリスは接触にしない（ハリスは口から出ていく途中で、体の脇を回る経路ではない）
    release_grace: float = P(0.5, "s", status="ext")
    # 触れた点の外向きの法線が、竿の面の中で糸を押し出す向きにこの割合（余弦）も向いていなければ、横腹に触れたとみて体の脇を滑らせる
    side_normal_cos: float = P(0.2, "-", status="placeholder")
    # 魚どうしの体の接触: 外形の重なり 1 m あたりに押し返す力。体の中心に働かせ、向きは変えない。0 ですり抜ける
    fish_stiffness: float = P(30.0, "N/m", status="placeholder")


@dataclass(frozen=True)
class ThroatParams:
    """飲み込まれたエサの位置と喉の狭まり（hooking.GeometricPunctureMouth）。

    コイ科は顎に歯がなく、口腔 → 咽頭（口蓋器官）→ 咽頭歯と咀嚼パッドの間の狭いすき間 → 食道の順に並ぶ
    （Sibbing et al. 1986; Sibbing 1988, コイ）。飲み込まれたエサは口腔の奥（深さ L_c）の狭まりを越え、
    閉口保持中は狭まりより前へ戻れない。ハリスで引かれてハリがエサから抜けると、ハリ先は前（口の方）を向いて
    進むので、狭まりの縁（前を向いた組織）に当たれば喉に掛かる（口唇と同じ判定を狭まりの楕円で行う）。
    寸法はヘラブナの実測がなく、すべて仮置き。
    """

    enabled: bool = P(True, "-", status="ext")
    # 狭まり（咽頭歯と咀嚼パッドのすき間）の背腹方向の幅と左右の幅。閉口保持中の値
    slit_height: float = P(0.002, "m", status="placeholder")
    slit_width: float = P(0.008, "m", status="placeholder")
    # 縁の曲率半径（口唇の lip_radius に相当）
    edge_radius: float = P(0.001, "m", status="placeholder")
    # 飲み込んだときエサの中心が狭まりからどれだけ奥に入るか
    swallow_depth: float = P(0.006, "m", status="placeholder")
    # 飲み込みでエサを奥へ運ぶ速さ。一瞬で運ぶとハリスが一気に伸び（約 2 cm で 1 N 超）、張力の跳びでハリが抜けていた
    transport_speed: float = P(0.1, "m/s", status="placeholder")


@dataclass(frozen=True)
class CoreParams:
    env: EnvParams = field(default_factory=EnvParams)
    fish: FishParams = field(default_factory=FishParams)
    size: SizeParams = field(default_factory=SizeParams)
    suction: SuctionParams = field(default_factory=SuctionParams)
    hold: HoldParams = field(default_factory=HoldParams)
    expel: ExpelParams = field(default_factory=ExpelParams)
    bait: BaitParams = field(default_factory=BaitParams)
    hook: HookParams = field(default_factory=HookParams)
    tissue: TissueParams = field(default_factory=TissueParams)
    line: LineParams = field(default_factory=LineParams)
    rod: RodParams = field(default_factory=RodParams)
    float: FloatParams = field(default_factory=FloatParams)
    behavior: BehaviorParams = field(default_factory=BehaviorParams)
    scent: ScentParams = field(default_factory=ScentParams)
    groundbait: GroundbaitParams = field(default_factory=GroundbaitParams)
    wake: WakeParams = field(default_factory=WakeParams)
    contact: ContactParams = field(default_factory=ContactParams)
    throat: ThroatParams = field(default_factory=ThroatParams)
    sim: SimParams = field(default_factory=SimParams)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "CoreParams":
        return _build(cls, data, path="")

    def to_dict(self) -> dict[str, Any]:
        return _to_plain(self)

    def override(self, data: Mapping[str, Any]) -> "CoreParams":
        """現在値に data を重ねた新しいインスタンス（入れ子の部分上書き）。"""
        return _build(type(self), data, path="", base=self)

    def for_length(self, length: float) -> "CoreParams":
        """体長 length の魚 1 尾ぶんの値。寸法は相似（体長の 1 乗）、面積と推力は 2 乗、体重・呼吸の量は 3 乗に比例させる。

        口の開き・口腔の長さが体長にほぼ比例することは Holzman et al. 2008（ブルーギル）。ほかは相似の仮定［モデル］。
        口唇の組織の強さ、品定めなどの行動、吸い込みと保持の長さ（画面で変えられる値）は体長によらない。
        咥えている間の口のすき間 hold.gape_hold も変えない。同じ大きさのエサを唇で挟む間隔で、魚でなくエサで決まるとみる［モデル］。
        """
        f, s = self.fish, self.suction
        if length == f.length:
            return self
        k = length / f.length
        k2, k3 = k * k, k * k * k
        rep = dataclasses.replace
        return rep(
            self,
            fish=rep(f, length=length, mass=f.mass * k3, frontal_area=f.frontal_area * k2, thrust_max=f.thrust_max * k2,
                     yaw_inertia=f.yaw_inertia * k2 * k3, yaw_damping=f.yaw_damping * k2 * k3, torque_max=f.torque_max * k3,
                     body_depth=f.body_depth * k, body_width=f.body_width * k, mouth_offset=f.mouth_offset * k),
            suction=rep(s, gape_rest=s.gape_rest * k, gape_max=s.gape_max * k, cavity_length=s.cavity_length * k,
                        cavity_radius=s.cavity_radius * k, protrusion_max=s.protrusion_max * k,
                        mouth_width=None if s.mouth_width is None else s.mouth_width * k,
                        U_max=s.U_max * k**self.size.flow_exponent, t_peak_gape=s.t_peak_gape * k**self.size.gape_time_exponent),
            throat=rep(self.throat, slit_height=self.throat.slit_height * k, slit_width=self.throat.slit_width * k),
            wake=rep(self.wake, vent_volume=self.wake.vent_volume * k3),
        )


# ---------------------------------------------------------------------------
# ローダ
# ---------------------------------------------------------------------------
def load_params(*paths: str | Path) -> CoreParams:
    """YAML / JSON を順に重ねて読み込む（後のファイルが優先）。"""
    params = CoreParams()
    for path in paths:
        params = params.override(read_param_file(path))
    return params


def read_param_file(path: str | Path) -> Mapping[str, Any]:
    path = Path(path)
    text = path.read_text(encoding="utf-8")
    suffix = path.suffix.lower()
    if suffix in (".yaml", ".yml"):
        try:
            import yaml
        except ImportError as exc:  # pragma: no cover - 環境依存
            raise ImportError("YAML を読むには PyYAML が必要です: pip install pyyaml") from exc
        data = yaml.safe_load(text) or {}
    elif suffix == ".json":
        data = json.loads(text)
    else:
        raise ValueError(f"未対応の拡張子です: {path.suffix}（.yaml/.yml/.json）")
    if not isinstance(data, Mapping):
        raise ValueError("パラメータファイルの最上位はマッピングである必要があります")
    return data


def save_params(params: CoreParams, path: str | Path, with_units: bool = True, header: str = "") -> None:
    """全項目を書き出す。with_units=True なら {value, unit, status} 形式。

    YAML は 1 パラメータ 1 行のフロー形式で書き、人が編集しやすくする。
    """
    path = Path(path)
    if path.suffix.lower() in (".yaml", ".yml"):
        path.write_text(dump_yaml(params, with_units, header), encoding="utf-8")
    else:
        data = _to_annotated(params) if with_units else params.to_dict()
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def dump_yaml(params: CoreParams, with_units: bool = True, header: str = "") -> str:
    import yaml

    def flow(v: Any) -> str:
        return yaml.safe_dump(v, default_flow_style=True, allow_unicode=True, width=10_000, sort_keys=False).strip().removesuffix("...").strip()

    lines = [f"# {h}" if h else "#" for h in header.splitlines()] if header else []
    for g in dataclasses.fields(params):
        group = getattr(params, g.name)
        lines.append("")
        lines.append(f"{g.name}:")
        for f in dataclasses.fields(group):
            v = _to_plain(getattr(group, f.name))
            if f.name == "segments":
                lines.append(f"  {f.name}:")
                for seg in v:
                    lines.append(f"    - {flow(seg)}")
                continue
            if with_units:
                item = {"value": v, "unit": f.metadata.get("unit", "-")}
                if f.metadata.get("status"):
                    item["status"] = f.metadata["status"]
                lines.append(f"  {f.name}: {flow(item)}")
            else:
                lines.append(f"  {f.name}: {flow(v)}")
    return "\n".join(lines) + "\n"


# 0 以下では計算が成り立たない項目（0 除算・負の質量や長さ）。読み込み時に項目名つきで止める
_POSITIVE = frozenset(
    f"{group}.{name}" for group, names in {
        "env": "rho_w nu_w g",
        "fish": "length mass frontal_area yaw_inertia body_depth body_width mouth_offset count",
        "size": "length_median length_min length_max",
        "suction": "gape_rest gape_max t_peak_gape flow_peak_ratio duration cavity_length cavity_radius close_time mouth_width",
        "hold": "gape_hold T_hold_median",
        "expel": "duration",
        "bait": "diameter density dissolve_flow_ref",
        "hook": "mass density shank_length gap wire_diameter seat_depth",
        "tissue": "v_sat tau_s lip_radius",
        "line": "E main_diameter tippet_diameter tippet_length tippet_upper_length tippet_break main_break air_length "
                "float_to_sinker sinker_mass sinker_density main_density main_links",
        "rod": "length tip_mass_eq f1 prbm_gamma",
        "float": "mark_spacing",
        "scent": "diffusivity decay_length",
        "groundbait": "parcel_volume max_parcels density diameter_median update_interval",
        "sim": "dt_phys dt_strike max_omega_dt max_frame_time max_acceleration max_angular_acceleration",
    }.items() for name in names.split()
)
_ANNOT_KEYS = {"value", "unit", "symbol", "status", "source", "note"}


def _norm_unit(u: str) -> str:
    return "".join(ch for ch in str(u) if ch not in " ·*⋅").replace("**", "^")


def _build(cls: type, data: Any, path: str, base: Any = None) -> Any:
    if data is None:
        return base if base is not None else cls()
    if not isinstance(data, Mapping):
        raise TypeError(f"{path or '<root>'}: マッピングが必要です（{type(data).__name__}）")
    hints = typing.get_type_hints(cls)
    fields = {f.name: f for f in dataclasses.fields(cls)}
    keys = [k for k in data if not str(k).startswith("_")]
    unknown = set(keys) - set(fields)
    if unknown:
        raise KeyError(f"{path or '<root>'}: 未知のキー {sorted(unknown)}（候補: {sorted(fields)}）")
    kwargs = {}
    for k in keys:
        f = fields[k]
        sub = f"{path}.{k}".lstrip(".")
        raw = data[k]
        tp = hints[k]
        if dataclasses.is_dataclass(tp):
            kwargs[k] = _build(tp, raw, sub, base=getattr(base, k) if base is not None else None)
            continue
        if isinstance(raw, Mapping) and "value" in raw and set(raw) <= _ANNOT_KEYS:
            unit = raw.get("unit")
            expected = f.metadata.get("unit")
            if unit is not None and expected is not None and _norm_unit(unit) != _norm_unit(expected):
                raise ValueError(f"{sub}: 単位が違います（ファイル: {unit!r}, 期待: {expected!r}）")
            raw = raw["value"]
        kwargs[k] = _convert(tp, raw, sub)
        if sub in _POSITIVE and kwargs[k] is not None and kwargs[k] <= 0:
            raise ValueError(f"{sub}: 0 より大きい値が必要です（{kwargs[k]!r}）")
    if base is not None:
        return dataclasses.replace(base, **kwargs)
    return cls(**kwargs)


def _convert(tp: Any, value: Any, path: str) -> Any:
    origin = typing.get_origin(tp)
    args = typing.get_args(tp)
    if origin in (typing.Union, types.UnionType):
        if value is None and type(None) in args:
            return None
        inner = [a for a in args if a is not type(None)]
        return _convert(inner[0], value, path)
    if dataclasses.is_dataclass(tp):
        return _build(tp, value, path)
    if origin is tuple:
        if not isinstance(value, (list, tuple)):
            raise TypeError(f"{path}: リストが必要です")
        if len(args) == 2 and args[1] is Ellipsis:
            return tuple(_convert(args[0], v, f"{path}[{i}]") for i, v in enumerate(value))
        if len(args) != len(value):
            raise ValueError(f"{path}: 要素数 {len(args)} が必要です（{len(value)}）")
        return tuple(_convert(a, v, f"{path}[{i}]") for i, (a, v) in enumerate(zip(args, value)))
    if tp is float:
        if isinstance(value, str):  # PyYAML は 1e-3（小数点なし）を文字列として読む
            try:
                value = float(value)
            except ValueError:
                pass
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise TypeError(f"{path}: 数値が必要です（{value!r}）")
        if not math.isfinite(value):
            raise ValueError(f"{path}: 有限の数値が必要です（{value!r}）")
        return float(value)
    if tp is int:
        if isinstance(value, bool) or not isinstance(value, int):
            raise TypeError(f"{path}: 整数が必要です（{value!r}）")
        return value
    if tp is bool:
        if not isinstance(value, bool):
            raise TypeError(f"{path}: 真偽値が必要です（{value!r}）")
        return value
    if tp is str:
        return str(value)
    return value


def _to_plain(obj: Any) -> Any:
    if dataclasses.is_dataclass(obj):
        return {f.name: _to_plain(getattr(obj, f.name)) for f in dataclasses.fields(obj)}
    if isinstance(obj, tuple):
        return [_to_plain(v) for v in obj]
    return obj


def _to_annotated(obj: Any) -> Any:
    out = {}
    for f in dataclasses.fields(obj):
        v = getattr(obj, f.name)
        if dataclasses.is_dataclass(v):
            out[f.name] = _to_annotated(v)
        elif f.name == "segments":
            out[f.name] = _to_plain(v)
        else:
            out[f.name] = {"value": _to_plain(v), "unit": f.metadata.get("unit", "-"), "status": f.metadata.get("status", "")}
    return out
