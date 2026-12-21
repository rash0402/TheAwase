# ハリ先の力がウキに伝わる仕組み：棒ウキ・沈む道糸・オモリ・ハリスの流体力学と力学（2026-12-21 調査）

凡例：［学術］査読論文・標準的な工学資料、［経験則］釣り人の知識、［推定］本調査での導出。
既存の `docs/research/hera_feeding.md` §7.1–7.4・§7.12 と重複しないよう、そこにない数値・式を中心にまとめた。
ネットワークの制約：J-STAGE の精密工学会誌（jjspe）は調査時点で「メンテナンス中」で、山邉ら（2005, 2006）と熊本ら（2002）の PDF は開けなかった。スポーツ産業学研究の山邉ら（2007）は PDF 本文を読めた（下記の数値はすべて本文から取った）。DNV-RP-C205、Newman の教科書、Vella (2005) などは本文を開けていない。開けていない資料の値は「要原典確認」と書いた。

モデル側の参照値（`params/default.yaml`、2026-12-21 時点）：トップ半径 0.3–0.4 mm（直径 0.6–0.8 mm）、胴の最大半径 3.1 mm・胴の長さ 9 cm、足 6 cm、目盛り間隔 10 mm、道糸 0.165 mm、ハリス 0.117 mm、`added_mass_ratio_axial` 0.05、`end_drag_coeff` 0.3、`contact_line_friction` 0.5 Pa·s（どれも placeholder）。

---

## Q1. 細長い棒ウキの上下動（heave）：付加質量、抗力、減衰、固有周期、水線面積による静水圧剛性

### Takeaway
棒ウキの上下動は、2 次系 m·ẍ + c·ẋ + k·x = f(t) でよく近似できる。剛性 k = ρgπd²/4 は**水面を切るトップの直径 d だけ**で決まる。山邉ら（2007）はこの式で、多リンクの仕掛け全体のシミュレーションをほぼ再現した。軸方向の付加質量は小さく、軸方向の流体抵抗は側面の摩擦が主になる（線形減衰でほぼ足りる）。ヘラウキのトップ（直径 0.6–1.5 mm）では k は 3–17 mN/m になり、固有周期は数秒。減衰比は 0.2–0.7 程度で、応答は遅く、ゆっくり戻る。

### Cited Findings
- ［学術］山邉・熊本・西原（2007）は、棒ウキの上下応答を 1 自由度 2 次系 `m ẍ + c ẋ + k x = f`（式 1）で解析した。m はウキ・錘・糸・ガン玉・ハリ・付加質量の合計で、付加質量はウキの表面積に比例させて増減する。c ẋ は摩擦抗力で、粘性減衰係数 c は「水没長 0.612 m のときの水没表面積で c = 0.029 N·s/m」を基準に、水没表面積に比例させて決めた（この基準値は同著者の 2005 年の抗力係数同定論文によるが、そちらは未取得）。k は浮力の変動分で、`k ≡ ρgπd²/4`（d はウキの水面での直径）とした。 — 山邉 晋也・熊本 博光・西原 修「魚の食いに対する棒浮きの上下ならびに回転応答に関する研究―仕掛け構成パラメータとの関係―」スポーツ産業学研究 17(2):1–12, 2007. doi:[10.5997/sposun.17.2_1](https://www.jstage.jst.go.jp/article/sposun1991/17/2/17_2_1/_article/-char/ja)
- ［学術］同論文の基準仕掛け：棒ウキは長さ 0.87 m・直径 6.42 mm・質量 11.1 g。錘 9.5 g でトップが水面から 0.258 m 出る。道糸はフロロカーボン 330 µm で長さ 5.0 m、ハリスは 235 µm で 3.6 m（密度 1780 kg/m³）。ガン玉 0.8 g ×2、ハリは直径 3.23 mm・0.2 g の球で、エサ付きで直径 7 mm・エサ 0.16 g。糸は 0.1 m のリンク 86 個に分けた。流速 0.2 m/s。食いは 0.0294 N（3 g 重）のステップで、5 s 続く。 — 同上
- ［学術］結果：ウキの質量を変えても、食い直後の最大沈み量は 0.13 m、定常の沈み量は 0.1 m で変わらず、**周期だけが変わる**。理由は、ウキの質量を変えると √m と c がほぼ同じ割合で変わり、減衰比 γ がほとんど変わらないため。ウキ内部に伝わる力（内力）はステップ状で、真下の食いなら約 3 s で 0.0294 N がそのまま伝わる。 — 同上
- ［学術］ウキの直径を 6.42 mm 前後でわずか 0.195 mm 変えただけで、最大沈み量に約 0.05 m、定常の沈み量に約 0.04 m の差が出た。直径が小さいほど、①定常の沈み量 f/k が大きい、②減衰比が大きく振動が早く収まる、③固有振動数はほぼ変わらない（k と m がともに変わるため）。 — 同上
- ［学術］スパー（円柱浮体）の工学では、水線面積を小さくし喫水を深くすると、上下動の固有周期が長くなり、上下動が減る。 — Nallayarasu & Senthil Kumar, "Experimental and Numerical Investigation on Hydrodynamic Response of Buoy Form Spar under Regular Waves"（[SciSpace](https://scispace.com/papers/experimental-and-numerical-investigation-on-hydrodynamic-cucay6zdjht6?utm_source=claude&utm_medium=tool)）
- ［学術］上下動の付加質量と減衰は、静水での自由減衰試験から同定する方法が標準的（垂直円柱・ヒーブプレートの例）。 — Ciba, E. (2021) "Heave motion of a vertical cylinder with heave plates", Polish Maritime Research（[PDF](https://yadda.icm.edu.pl/baztech/element/bwmeta1.element.baztech-523a4c43-6ba6-4ff8-9ab5-b77d817a3212/c/Ciba_PMRes_2021_1.pdf)、本文未読）。粘性による付加質量・減衰の補正を URANS と線形ポテンシャル理論で比べた例："Viscous effects on the added mass and damping forces during free heave decay of a floating cylinder with a hemispherical bottom", Eur. J. Mech. B/Fluids (2023)（[SciSpace](https://scispace.com/papers/viscous-effects-on-the-added-mass-and-damping-forces-during-1of6nfpw?utm_source=claude&utm_medium=tool)）
- ［学術・査読前］Kuchly ら：水面に浮かぶ小さな円柱（ポリエチレン、密度 0.95 g/cm³、R = 7.5–30 mm、h = 5–20 mm）の上下動の式は `(ρπhR² + M₂₂/2) δz̈ + ρ_w π R² g δz = 0`。付加質量 M₂₂ は楕円体近似で与えられ、上下動の付加質量はその半分。薄い円板の極限では `Ω → √(g/(r h + 4R/(3π)))`（r = ρ/ρ_w）。測った共振は 2–6 Hz、減衰係数は μ = 2–4 rad/s（ローレンツ型でフィット）。 — Kuchly, Reino, McKee, Perrard, Pucci, Eddi, "Resonance of an object floating within a surface wavefield", arXiv:[2501.04857v3](https://arxiv.org/html/2501.04857v3) (2025)
- ［学術］細長い円柱の軸方向の流れでは、境界層の厚さが円柱の半径を超えると、平板とは違う摩擦特性になる（太い軸対称境界層）。 — Glauert & Lighthill (1955) "The axisymmetric boundary layer on a long thin cylinder", Proc. R. Soc. A（[SciSpace](https://scispace.com/papers/the-axisymmetric-boundary-layer-on-a-long-thin-cylinder-53fj42b6wm?utm_source=claude&utm_medium=tool)）、Jordan (2014) J. Fluids Eng.（[SciSpace](https://scispace.com/papers/understanding-tow-tank-measurements-of-total-drag-for-long-4r32ohs4pm?utm_source=claude&utm_medium=tool)）。軸方向に動く円柱（L/D 4–100）の低 Re の抗力は、Youngren & Acrivos の計算値とよく合う — Ui, Hussey & Roger (1984) Phys. Fluids（[SciSpace](https://scispace.com/papers/stokes-drag-on-a-cylinder-in-axial-motion-9lj35xx613?utm_source=claude&utm_medium=tool)）
- ［学術］Newman によるスパーブイの運動の古典報告（J. N. Newman, "The motions of a spar buoy in regular waves", DTMB）は archive.org にある（[PDF](https://www.archive.org/download/motionsofsparbuo00newm/motionsofsparbuo00newm_bw.pdf)）が、本文は未取得。

### Inferences
- ［推定］**静水圧剛性と「1 目盛りの力」**。k = ρ g π d²/4（ρ = 1000 kg/m³、g = 9.81 m/s²）から：

| トップ径 d | k [mN/m] | 1 目盛り 10 mm あたりの力 | 同 グラム重換算 |
|---|---|---|---|
| 0.6 mm（モデル r = 0.3 mm） | 2.77 | 0.028 mN | 2.8 mg |
| 0.8 mm | 4.93 | 0.049 mN | 5.0 mg |
| 1.0 mm | 7.70 | 0.077 mN | 7.9 mg |
| 1.2 mm | 11.1 | 0.111 mN | 11.3 mg |
| 1.5 mm | 17.3 | 0.173 mN | 17.7 mg |

  パイプトップ（中空）でも、外径が水面を切る限り k は外径で決まる。中空かどうかは質量（慣性）と全浮力にしか効かない。
- ［推定］**付加質量**。細長い回転体が軸方向に動くときの付加質量係数は、細長比が大きいほど急に小さくなる。古典的な長楕円体の値（Lamb の表。要原典確認）は、L/D = 5 で約 0.06、L/D = 10 で約 0.02 程度。ヘラウキの胴（L/D ≈ 9 cm / 6.2 mm ≈ 15）なら 0.01–0.02 で、モデルの `added_mass_ratio_axial` 0.05 はやや大きめ。ただし m 全体では、オモリ・エサ・ハリスを含む仕掛けの質量が支配的なので、影響は小さい。横方向の付加質量係数は円柱で 1.0（モデルの `added_mass_coeff_normal` 1.0 と一致）。
- ［推定］**減衰の大きさ（ヘラウキに当てはめ）**。山邉らの基準値（水没表面積 π·6.42 mm·0.612 m = 0.0123 m² で c = 0.029 N·s/m、つまり c/A ≈ 2.35 N·s/m³）を、モデルのウキの水没表面積（胴 9 cm・平均半径 約 2.5 mm と足 6 cm・半径 0.5 mm で約 1.6×10⁻³ m²）に面積比例で当てはめると、c ≈ 3.8×10⁻³ N·s/m。別の見積もりとして、振動する平板の Stokes 層の摩擦 c/A ≈ ρ√(νω/2)（ω ≈ 1 rad/s で約 0.7 N·s/m³）から c ≈ 1.1×10⁻³ N·s/m。層流平板の Blasius 摩擦を U = 5 cm/s で線形化すると 0.7×10⁻³ N·s/m。細い円柱の補正（境界層が半径より厚い）で 2–3 倍になる。したがって**ウキ単体の c は 1–4×10⁻³ N·s/m**、これに道糸・ハリス・エサの抵抗が加わる。
- ［推定］**固有周期と減衰比（モデルの寸法）**。k = 2.8 mN/m、m（ウキ + オモリ + エサ + 付加質量）≈ 3 g、c ≈ 2–4×10⁻³ N·s/m とすると、ω₀ = √(k/m) ≈ 0.97 rad/s（T ≈ 6.5 s）、ζ = c/(2√(km)) ≈ 0.35–0.7。トップ径 1.2 mm なら ω₀ ≈ 1.9 rad/s（T ≈ 3.3 s）、ζ ≈ 0.2–0.35。山邉らの海釣りの棒ウキ（k = 0.317 N/m、m ≈ 22 g）では ω₀ ≈ 3.8 rad/s（T ≈ 1.65 s）、c だけから求めた ζ ≈ 0.17。同論文の 0.13 m/0.10 m（行き過ぎ 30%）は ζ ≈ 0.36 に相当し、糸による減衰が加わっていると読める。
- ［推定］**ツン（0.1–0.2 s）は固有周期よりずっと短い力のパルス**なので、応答は「インパルス × 1/(c か m)」の領域になる。見える沈み量は、静的な f/k より、パルスの力積と c の比 Δx ≈ ∫f dt / c で決まりやすい（ζ が 0.5 前後で m が小さいとき）。たとえば f = 0.1 mN を 0.15 s 加え、c = 3×10⁻³ N·s/m なら Δx ≈ 5 mm（半目盛り）。1–2 目盛り沈めるには 0.2–0.4 mN 程度が要る。これは c を決めればハリ側の力の大きさに直結する。
- ［推定］**二次（形状）抗力**。下端が鈍いと C_D ≈ 0.8–1.0、テーパーなら 0.1–0.3（モデルの `end_drag_coeff` 0.3 は妥当な範囲）。胴の端面（半径 3.1 mm）でも投影面積は 3×10⁻⁵ m² で、U = 5 cm/s なら 0.5ρC_D A U² ≈ 1×10⁻⁵ N（C_D = 0.3）。摩擦の線形項（約 1.5×10⁻⁴ N）より 1 桁小さい。**ヘラウキの上下動では線形（摩擦）減衰が主で、二次抗力は消し込みのような速い動き（> 20 cm/s）でだけ効く。**
- ［推定］波による強制振動の共振（Kuchly の 2–6 Hz）は、平たい小物体の値。細長いヘラウキは 0.15–0.5 Hz で、風波（1–3 Hz）より十分低い。ウキは波を「平均化」して見せるので、風の日の「ふらつき」は主に傾き（揺れ）と糸の引きずりで出る。

### Gaps
- 山邉ら（2005）「釣り仕掛けアニメーションのための抗力係数の同定と過渡的糸挙動の再現」精密工学会誌 71(11):1448–1453 は、c = 0.029 N·s/m と糸の抗力係数の出典。J-STAGE のメンテナンスで開けなかった。再取得の価値が高い。
- DNV-RP-C205 の付加質量の表、Newman の Marine Hydrodynamics、Lamb の長楕円体の付加質量の表は、本文を開けていない。上の付加質量係数は記憶による概算。
- ヘラウキの実物の自由減衰試験（固有周期・減衰比）の測定は見つからなかった。

---

## Q2. 沈む道糸とオモリが応答をどう変えるか（実効質量・減衰・遅れ）、糸の張力の伝播とたるみ、細い糸の接線・法線抗力係数

### Takeaway
山邉ら（2006, 2007）の多リンクモデルでは、ハリスに打ったガン玉（段シズ）が弱いアタリへの応答を小さくする。真下の食いでは、内力は約 3 s でステップ状にウキに伝わる。糸の抗力は、法線係数 C_n ≈ 1.2–1.7（高 Re）、接線係数 C_t ≈ 0.01–0.04（摩擦）が工学の標準値。ただしヘラの糸（0.09–0.17 mm、Re ≈ 1–10）は低 Re の領域で、C_n は数倍に増える。張力そのものは弾性波でほぼ瞬時に伝わる。応答の遅れを決めるのは、**たるみ（スラック）を流体抵抗の中で取り切る時間**である。

### Cited Findings
- ［学術］ガン玉（段シズ）を打たない仕掛けの方が、弱いアタリでウキの応答が大きい（多リンクモデル）。 — 山邉・熊本・西原（2006）「魚の食いに対する棒浮きの挙動解析―ガン玉の配置との関係―」精密工学会誌 72(7):895–902. doi:10.2493/jspe.72.895（既存ノート §7.1。今回は本文を再取得できず）
- ［学術］錘の質量は、ウキが傾いていなければ上下動にほとんど影響しない。釣り人がウキの下端を引いて傾けた場合、上下の変化量は錘が重いほど大きい。しかし錘を軽くしてウキを回転させた方が、アタリを判別しやすい。 — 山邉ら（2007）前掲 [J-STAGE](https://www.jstage.jst.go.jp/article/sposun1991/17/2/17_2_1/_article/-char/ja)
- ［学術］曳航ケーブルの抵抗は、独立性原理（斜めの円柱では、軸に直交する流れと軸方向の流れを独立に扱える）により、法線抵抗と接線抵抗に分けて扱う。 — Choo, Y.-I. & Casarella, M. J. (1971) "Hydrodynamic resistance of towed cables", Journal of Hydronautics 5(4)（[SciSpace](https://scispace.com/papers/hydrodynamic-resistance-of-towed-cables-2325xcyezx?utm_source=claude&utm_medium=tool)）
- ［学術］ポリプロピレン係留索の曳航水槽試験：接線抗力係数 0.036、法線抗力係数 約 1.66。 — Guo, Yu & Yu「Experimental Determination of Hydraulic Drags of Polypropylene Line」（[SciSpace](https://scispace.com/papers/experimental-determination-of-hydraulic-drags-of-dy96d6gc0xsr?utm_source=claude&utm_medium=tool)。年・誌名は SciSpace に記載なし）
- ［学術］裸のケーブルの曳航体の予測では、ケーブル抗力係数 1.5、接線力係数 0.02 で実験と最もよく合った。 — Gibbons & Walton (1966) DTMB report（[SciSpace](https://scispace.com/papers/evaluation-of-two-methods-for-predicting-towline-tensions-1jo9exhkpr?utm_source=claude&utm_medium=tool)）
- ［学術］法線抵抗と接線抵抗の係数は、張力の水平・垂直成分の測定から逆問題として同時に推定できる。 — Huang & Huang (1994) J. Ship Research（[SciSpace](https://scispace.com/papers/inverse-problem-in-determining-the-normal-and-tangential-4k9nj9pinl?utm_source=claude&utm_medium=tool)）
- ［学術］ストラミング（流れによる横振動）は接線抗力係数を最大 50% 増やし、張力の大きな変動を起こす。 — Welch & Tulin (1993) Int. J. Offshore Polar Eng.（[SciSpace](https://scispace.com/papers/an-experimental-investigation-of-the-mean-and-dynamic-4ytfnkdgtp?utm_source=claude&utm_medium=tool)）。滑らかな柔軟ケーブル（直径 0.057–0.140 in、Re 300–1300）でも、ストラミングで抗力が変わる — Dale (1967)（[SciSpace](https://scispace.com/papers/water-drag-effects-of-flow-induced-cable-vibrations-2vvem7r2oj?utm_source=claude&utm_medium=tool)）
- ［学術］低 Re（直径基準 0.23–2.6）の円柱の抗力測定は、Kaplun の理論（Re < 0.5）と Takami & Keller の数値解（Re = 1, 2）に合う。 — Huner & Hussey (1977) Phys. Fluids（[SciSpace](https://scispace.com/papers/cylinder-drag-at-low-reynolds-number-34id3e7xkc?utm_source=claude&utm_medium=tool)）
- ［学術］無限の流体中の細長い物体では、法線と接線の抵抗係数の比は最大 2 が極限。壁の近くでは 2 を超える。 — Katz, Blake & Paveri-Fontana (1975) J. Fluid Mech.（[SciSpace](https://scispace.com/papers/on-the-movement-of-slender-bodies-near-plane-boundaries-at-4j4u0acasf?utm_source=claude&utm_medium=tool)）
- ［学術］水中ケーブルを剛体円柱の鎖として扱い、各セグメントに法線・接線抗力、付加質量、浮力をかける有限セグメント法（UCIN-CABLE）。 — Kamman & Huston (1983)（[SciSpace](https://scispace.com/papers/user-s-manual-for-ucin-cable-iii-a-two-dimensional-finite-2wk80rynjb?utm_source=claude&utm_medium=tool)）。山邉らの多リンク（0.1 m × 86）はこの系統。

### Inferences
- ［推定］**ヘラの糸のレイノルズ数**。d = 0.117 mm、法線方向の相対速度 1–5 cm/s では Re = Ud/ν ≈ 1–6。高 Re の C_n ≈ 1.2 は使えない。White の経験式 C_D ≈ 1 + 10 Re^(−2/3)（要原典確認）では、Re = 1 で約 11、Re = 5 で約 4.4。モデルの `main_cd_coeff` 4.4123 × Re^(−0.2027) は Re = 1 で 4.4 になり、この経験式より低 Re 側で小さめ。ハリスに `normal_drag_coeff` 1.2 を固定で使っているなら、低 Re では過小になる。
- ［推定］**低 Re の細長体の抵抗（単位長さあたり）**。Cox の細長体理論（要原典確認）では ξ_t ≈ 2πμ/(ln(2L/d) − 0.5)、ξ_n ≈ 4πμ/(ln(2L/d) + 0.5)。ハリス（L = 0.5 m、d = 0.117 mm）なら ln(2L/d) ≈ 9.05 で、ξ_t ≈ 7.3×10⁻⁴ N·s/m²、ξ_n ≈ 1.3×10⁻³ N·s/m²。軸方向に引いたハリス 1 本の抵抗は 3.7×10⁻⁴ N·s/m で、ウキ単体の c（1–4×10⁻³）の 10–30%。**ハリスが張った状態で軸方向に引かれるとき、糸の抵抗は副次的**。横方向に掃くとき（たるみの取り込み）は約 2 倍。
- ［推定］**伝播の遅れ**。軸方向の弾性波の速さは √(E/ρ) ≈ √(2.5 GPa / 1140 kg/m³) ≈ 1500 m/s で、1 m でも 1 ms 未満。横波は √(T/μ′)。μ′ ≈ (ρ_line + C_a ρ_w)·πd²/4 ≈ 2.3×10⁻⁵ kg/m（d = 0.117 mm）、T ≈ 0.5–1 mN（ナジミ状態の糸にかかる、オモリとエサの水中重量）で、c ≈ 5–7 m/s。ハリス 0.5 m で約 0.1 s。ただし低 Re の抵抗が強いので、実際は波ではなく**拡散的な形の緩和**になる。緩和時間は τ ≈ ξ_n L²/(π² T) ≈ 1.3×10⁻³ × 0.25/(9.87 × 7×10⁻⁴) ≈ 0.05 s。
- ［推定］**たるみが最大の遅れの原因**。ハリスがたるんでいる（2 本バリの片方、エサの沈み遅れ、食い上げ後）と、張るまで力が伝わらない（モデルの不感帯付きバネと同じ考え方）。たるみ δ を取り切る時間は、たるみ量 / 魚が動かす速さ。吸い込みでエサが動くのは数 mm–1 cm で、たるみが 1 cm を超えると**吸い込みだけではウキに出ない**（空アタリ・カラツンの物理的な候補）。
- ［推定］**沈む道糸の効果**。竿先からウキまでの道糸が水中で垂れ下がる（カテナリー状）と、その水中重量の一部がウキの「糸の付け根」にかかり、トップの出を下げる静的な荷重になる。さらに道糸が横に動くと法線抵抗が減衰として加わる。道糸 0.165 mm、ナイロン（ρ ≈ 1140）の水中重量は約 3×10⁻⁵ N/m（3 mg/m）。水中に 1 m 垂れれば、1 目盛り（モデルで 2.8 mg）とほぼ同じ。**竿先の高さの変化や風で道糸の垂れが変わると、それだけで 1 目盛り前後の上下が出る**（誘いでウキが動く仕組みの候補。§7.5 の議論と関係）。
- ［推定］**オモリ（板オモリ）の役割**。オモリはウキの浮力とつり合わせる質量で、実効質量 m の大半を占める（ヘラ仕掛けではウキより重いことが多い）。山邉らの「ウキの質量は周期にだけ効く」結果から、**オモリの質量も主に周期（応答の速さ）に効き、沈み量にはほとんど効かない**。ガン玉を下（ハリス上）に分けると、そのガン玉より下の力はガン玉を持ち上げるのに使われ、ウキに届く力が減る（山邉ら 2006 の結果と整合）。

### Gaps
- モノフィラメント釣り糸（ナイロン・フロロ、0.08–0.2 mm）の接線・法線抗力係数を水中で直接測った論文は見つからなかった。工学の値は太いケーブル・ロープのもの。
- 山邉ら（2005）の抗力係数同定（精密工学会誌 71(11)）が唯一の釣り糸固有の候補だが、未取得。
- Choo & Casarella (1971) の本文の式（接線抵抗の Re 依存）は開けていない。

---

## Q3. 食い上げの物理：オモリ荷重の解除、ウキが上がる量と速さ、ウキの感度（検出できる最小の力、1 目盛りあたりの力）

### Takeaway
食い上げは「ハリ側の下向き荷重が魚に支えられて減る」ことで起きる。ウキが上がる量は Δz = ΔW/k で、ΔW の上限は、魚が持ち上げたもの（エサ・ハリ、ハリスがたるむまで）の水中重量。上がる速さは、パルス的な沈み（ツン）より遅い。目盛りあたりの力は Q1 の表のとおりで、ヘラのトップでは 3–18 mg 重/目盛りになる。食い上げそのもの、あるいはウキの感度を定量的に扱った学術研究は見つからなかった。

### Cited Findings
- ［学術］ウキの直径が小さいほど定常の沈み量 f/k が大きく、応答が速く、振動が早く収まる（ステップ応答の解析）。感度の物理的な根拠は k ∝ d²。 — 山邉ら（2007）前掲 [J-STAGE](https://www.jstage.jst.go.jp/article/sposun1991/17/2/17_2_1/_article/-char/ja)
- ［経験則］食い上げ・上げツンは「エサ落ちより上へ戻る。越えたらアワセ」。なじみ幅は 3〜4 目盛り。 — 既存ノート §7.2・§7.3（Thrilling Tsurilling、マルキユー hera/3）
- ［学術］山邉らの数値例：ステップ 0.0294 N（3 g 重）で、k = ρgπ(6.42 mm)²/4 = 0.317 N/m により定常 0.093 m（論文では約 0.1 m）。f/k が成り立つことを示す。 — 山邉ら（2007）前掲

### Inferences
- ［推定］**食い上げの上がる量**。ナジミ状態でハリス 2 本にかかる下向きの力は W = Σ(ρ_bait − ρ_w) g V_bait + ハリの水中重量。エサ径 8 mm（V = 2.68×10⁻⁷ m³）では、1 個あたり ρ_bait = 1020 で 5.3×10⁻⁵ N（5.4 mg 重）、1070 で 1.8×10⁻⁴ N（19 mg 重）。モデル（k = 2.8 mN/m）での食い上げの上限は、1 個で 1.9 cm（約 2 目盛り）、ρ = 1070 なら 6.6 cm（約 7 目盛り）。トップ径 1.2 mm（k = 11.1 mN/m）なら、ρ = 1020 で 0.5 目盛り、1070 で 1.7 目盛り。なじみ幅 3〜4 目盛り（経験則）は、2 個のエサの水中重量の合計が「3〜4 目盛り × 目盛りあたりの力」であることを意味する。**食い上げで上がる量はなじみ幅（エサの重さ）を超えられない**（ハリより上の糸・オモリを魚が持ち上げない限り）。糸は圧縮力を伝えないので、魚がエサを持って上へ泳いでも、それ以上ウキは押し上げられない。
- ［推定］大きな食い上げ（なじみ幅を超えて「エサ落ち目盛り」を越える）の物理的な候補：①魚がハリスに沿って上がり、ハリス・サルカン・オモリの一部を体や口で持ち上げる（オモリ荷重の解除。オモリの水中重量はウキの胴の浮力のほぼ全部なので、少し持ち上げるだけで大きく上がる）、②エサが溶けて軽くなる（ゆっくりの上昇、エサ落ち）、③2 本バリの両方の荷重が抜ける。
- ［推定］**上がる速さ**。荷重の解除は一般にステップ状（魚がエサを支えたまま）。ステップ応答の時定数は、ζ が 1 前後では約 1/ω₀ から c/k。モデルの値では c/k ≈ 3×10⁻³ / 2.8×10⁻³ ≈ 1 s で、1 目盛り上がるのに 0.3–0.5 s 程度。これは経験則の「食い上げはゆっくり持ち上がる」と矛盾しない（ただしその経験則の明示的な出典は今回確認していない）。ツンは力の大きさ 0.2–0.4 mN の 0.1–0.2 s のパルス（Q1）、食い上げは 0.05–0.2 mN の解除で、立ち上がりが遅い。
- ［推定］**検出できる最小の力**。目で確実に分かるのは半目盛り（5 mm）程度と仮定すると、静的な力では k × 5 mm で、0.6 mm トップ 0.014 mN（1.4 mg 重）、1.2 mm トップ 0.056 mN（5.7 mg 重）。ただし Q5 のメニスカスによるヒステリシス（不感帯）が、細いトップでこの値と同程度か、それ以上になりうる。

### Gaps
- ウキの感度（最小検出力・目盛りあたりの力）、食い上げの上昇量や速度を計測した学術研究は見つからなかった（J-STAGE・SciSpace とも）。
- 練りエサ（ダンゴ・グルテン）の水中での密度と、その時間変化の測定値は今回も見つからなかった。食い上げ量の推定はここに強く依存する。

---

## Q4. 実際のアタリでのウキの動きを計測した研究（高速度ビデオ・加速度計・糸のセンサ、魚種を問わず）

### Takeaway
査読つきの計測研究は見つからなかった。見つかったのは、加速度センサ・傾斜センサ・ジャイロを内蔵した「電子ウキ」の特許群と、数値シミュレーション（山邉ら）だけ。実際のアタリの波形は、学術的には未計測とみなすべきである。

### Cited Findings
- ［特許］3 軸加速度センサで魚信を検出し、光るウキ（韓国、2019）。 — Min Won Sik, "Illuminable fishing float device to display multi-level bite sensing"（[SciSpace](https://scispace.com/papers/illuminable-fishing-float-device-to-display-multi-level-bite-1e3xb32o2m?utm_source=claude&utm_medium=tool)）
- ［特許］入水センサと 1 軸以上の加速度センサで、ハリ周りの食いを検出するスマート電子ウキ。 — Lee Min Seong (2020)（[SciSpace](https://scispace.com/papers/smart-electronic-fishing-float-and-system-for-providing-1pcqivsc9u?utm_source=claude&utm_medium=tool)）
- ［特許］センサとカメラで、食いごとの振動パターンから魚種を推定するウキ。 — Ji Jeong Hwan (2017)（[SciSpace](https://scispace.com/papers/smart-fishing-float-4cje0prf81?utm_source=claude&utm_medium=tool)）。ジャイロ・加速度・地磁気の 3 軸センサ内蔵 — Hong & Kim (2015)（[SciSpace](https://scispace.com/papers/smart-electronic-float-e6f6f6m971?utm_source=claude&utm_medium=tool)）
- ［特許］糸の張力が変わるとウキが回転し、傾斜センサで検出する（糸をウキの上部・中部に結ぶ）。 — Kwon Tae Hwa (2020)（[SciSpace](https://scispace.com/papers/the-float-for-notifying-a-bite-3mpa5kx4rb?utm_source=claude&utm_medium=tool)）
- ［特許］カメラ画像のパターン認識でウキの挙動を判定する方法。 — Xia Yuxiang (2016)（[SciSpace](https://scispace.com/papers/method-for-judging-behavior-of-float-on-basis-of-pattern-1q15l3jmrx?utm_source=claude&utm_medium=tool)）
- ［学術・数値］アタリの数値シミュレーション（多リンク）。 — 山邉ら（2006, 2007）前掲
- 英国のコイ釣りの「バイトインジケーション」記事（Korda、Carpology など）は、ボビン・アラームの経験的な解説で、定量的な計測はない（例：[Korda](https://kordatackle.com/knowledge/the-complete-guide-to-bite-indication-for-carp-fishing)）。

### Inferences
- ［推定］ウキの加速度センサの特許が多い（中国・韓国）ので、市販品のログやメーカーの技術資料に実データがある可能性はある。ただし学術的な検証はされていない。
- ［推定］シミュレータの検証には、自前の計測（ウキのトップをスマートフォンの 240 fps で撮影し、目盛りを追跡）が最も現実的。自由減衰試験（ウキを指で 1–2 目盛り押して離す）で ω₀ と ζ が直接求まり、Q1 の c を確定できる。

### Gaps
- 魚種を問わず、実際のアタリでのウキ・糸の動きを高速度ビデオ・センサで測った査読論文は見つからなかった（SciSpace、WebSearch。PubMed・bioRxiv は今回のツール回数の制約で未検索）。
- コイ科の吸い込みの運動学（既存ノート §2.1）と、ハリス・ウキ側の応答を同時に測った研究はない。

---

## Q5. 細いトップ（直径 1–1.5 mm）での表面張力・メニスカスの効果：静止摩擦・不感帯は生じるか

### Takeaway
生じうる。しかも**トップが細いほど相対的に大きい**。水の毛管長 ℓ_c = √(γ/ρg) ≈ 2.7 mm に対し、トップの半径は 0.3–0.75 mm で、Bond 数 (r/ℓ_c)² ≈ 0.01–0.08 ≪ 1。水線では表面張力の力（∝ d）が浮力の剛性（∝ d²）に対して強い。接触角ヒステリシスによる付着（ピン止め）力 γπd·Δcos θ が不感帯を作る。不感帯の幅は Δz ≈ 4ℓ_c² Δcos θ / d で、0.6 mm トップでは Δcos θ = 0.05–0.2 で 2.4–9.8 mm（0.25–1 目盛り）。一方、動いている接触線の粘性的な摩擦（約 0.8πdη）は無視できるほど小さい。

### Cited Findings
- ［学術］液面を貫く細い繊維にかかる力は、接触線が表面の欠陥（粗さ・化学的な不均一）にピン止めされたり外れたりする stick-slip のためにゆらぐ。接触角ヒステリシス γ(cos θ_r − cos θ_a) は、そのゆらぎの大きさと関係づけられる。 — di Meglio & Quéré (1990) "Contact angle hysteresis: a first analysis of the noise of the creeping motion of the contact line", EPL（[SciSpace](https://scispace.com/papers/contact-angle-hysteresis-a-first-analysis-of-the-noise-of-3k2zm1jvh0?utm_source=claude&utm_medium=tool)）
- ［学術］垂直のガラス繊維が液面を貫くとき、ゆらいで滑る接触線の摩擦係数は ξ_c ≈ 0.8πdη で、接触角によらない普遍形。 — Guo et al. (2013) "Direct Measurement of Friction of a Fluctuating Contact Line", Phys. Rev. Lett.（[SciSpace](https://scispace.com/papers/direct-measurement-of-friction-of-a-fluctuating-contact-line-2hl2ox8zbz?utm_source=claude&utm_medium=tool)）
- ［学術］繊維上の接触線の毛管力ヒステリシスは、前進と後退で非対称で、速度に依存する。急に止めた接触線はゆっくり緩和する（力に助けられた障壁越えのモデル）。 — Guan et al. (2016) Phys. Rev. Lett.（[SciSpace](https://scispace.com/papers/asymmetric-and-speed-dependent-capillary-force-hysteresis-4ly272f1l0?utm_source=claude&utm_medium=tool)）
- ［学術］軟らかいコーティングをした繊維では、静止していた接触線が外れるときの力が「保持時間」と速度の対数で増える（オーバーシュート。いわば静止摩擦の時間依存）。 — Guan et al. (2020) Phys. Rev. Lett.（[SciSpace](https://scispace.com/papers/state-and-rate-dependent-contact-line-dynamics-over-an-aging-19ukjm7fli?utm_source=claude&utm_medium=tool)）
- ［学術］粗い繊維上の接触線は、ばねのように力を溜めてから急に解放する鋸歯状の stick-slip（なだれ）を示す。 — Guan et al. (2024) Phys. Rev. Lett.（[SciSpace](https://scispace.com/papers/avalanches-and-extreme-value-statistics-of-a-mesoscale-3v1uskr6d2?utm_source=claude&utm_medium=tool)）
- ［学術］溝のある棒を液面に出し入れすると、力と変位にループと不可逆な跳びが出る（界面の安定・不安定）。 — Boucher & Jones (1980) J. Chem. Soc. Faraday Trans.（[SciSpace](https://scispace.com/papers/capillary-phenomena-part-10-behaviour-of-grooved-rods-at-1anwlqkoc7?utm_source=claude&utm_medium=tool)）。**目盛りの塗装の段差は、この「溝」と同じ働きをしうる。**
- ［学術］浮く物体と毛管力の一般論。 — Vella, D. (2005)（[PDF](https://people.maths.ox.ac.uk/vella/Vella2005.pdf)、本文未読）、Wikipedia "Flotation of flexible objects"（[link](https://en.wikipedia.org/wiki/Flotation_of_flexible_objects)）

### Inferences
- ［推定］**数値**（γ = 0.072 N/m、ℓ_c = 2.71 mm）。濡れ周の力の最大値は γπd で、d = 0.6 mm で 0.136 mN、1.2 mm で 0.271 mN。これは 1 目盛りあたりの力（0.028 / 0.111 mN）の約 5 倍・2.4 倍にあたる。平衡位置での一定のメニスカス力は、ゼロ点（トップの出）をずらすだけ。問題になるのはヒステリシス分 F_h = γπd(cos θ_r − cos θ_a)。

| トップ径 | Δcos θ = 0.05 | 0.1 | 0.2 | 0.5 |
|---|---|---|---|---|
| 0.6 mm：不感帯 Δz | 2.4 mm | 4.9 mm | 9.8 mm | 24 mm |
| 1.2 mm：Δz | 1.2 mm | 2.4 mm | 4.9 mm | 12 mm |
| 1.5 mm：Δz | 1.0 mm | 2.0 mm | 3.9 mm | 9.8 mm |

  （Δz = F_h/k = 4ℓ_c² Δcos θ / d）。よく濡れて汚れのない親水面なら Δcos θ ≈ 0.05、塗装面なら 0.1–0.3、撥水面（ワックス・新品の塗料）なら 0.3–0.5 程度（典型的な値。ウキの塗料での測定はない）。
- ［推定］**実釣への含意**。①細いトップは k が小さく感度が高い一方、ピン止めによる不感帯が 1/d で増えるので、「細ければ細いほど敏感」には限界がある。②波・微振動が接触線のピン止めを外す（ディザ効果）ので、静水よりわずかに波がある方が小さなアタリが出る可能性がある。③アタリの最初の一瞬は、ピン止めが外れるまでウキが動かず、外れると跳ぶ（stick-slip）。「チク」「カツン」という鋭い見え方の一因かもしれない。④トップの「なじみ」（濡れ）が出ると Δcos θ が下がる。投入直後に動きが渋く感じられる、という経験則があるなら物理的に説明がつく（その経験則の出典は未確認）。
- ［推定］**接触線の粘性摩擦は無視できる**。Guo ら（2013）の ξ_c ≈ 0.8πdη は、d = 0.6 mm で 1.5×10⁻⁶ N·s/m。ウキの c（10⁻³）の約 1/1000。**モデルの `contact_line_friction` 0.5 Pa·s を ξ = 係数 × πd として使っているなら、c ≈ 9.4×10⁻⁴ N·s/m になり、Guo らの値の約 600 倍**。ヒステリシス（速度によらないクーロン摩擦的な付着力）を粘性項で代用している形になっている。物理的には、粘性項ではなく「力の閾値 F_h = γπdΔcos θ を持つ静止摩擦（不感帯）」として実装する方が忠実（実装の確認が必要）。
- ［推定］表面張力が全浮力に比べて効く範囲は水線だけ。胴や足は完全に水没しているので、メニスカスはない。

### Gaps
- 釣りウキの塗装トップの接触角・ヒステリシスを測ったデータは見つからなかった。
- 太さ 0.5–1.5 mm の棒（Bo ≪ 1 だが繊維よりは太い）でのヒステリシス力の、直接の測定例は確認していない（文献は µm の繊維が中心）。

---

## Q6. ウキに届く撹乱：水を通した魚の接近・ヒレの流れか、糸を通した力か

### Takeaway
定量的な見積もりでは、**糸を通した力が圧倒的に支配的**。魚の体やヒレが作る流れ（遠方では双極子・吸い込みの点湧き出しで、1/r²–1/r³ で減衰）が水面のウキに及ぼす力は、タナが数十 cm 以上離れていれば 10⁻⁷–10⁻⁸ N 程度。糸経由の 10⁻⁵–10⁻⁴ N より 3 桁小さい。例外は、魚が糸（ハリス・道糸）に体やヒレで直接触れる場合で、これは「糸を通した力」に含まれる。

### Cited Findings
- ［学術］ウキに現れるアタリは、魚の食いの力が糸を介して内力として伝わった結果である（多リンクの解析）。 — 山邉ら（2007）前掲 [J-STAGE](https://www.jstage.jst.go.jp/article/sposun1991/17/2/17_2_1/_article/-char/ja)
- ［経験則］サワリ（目盛りの小さな揺れ）は魚が寄った合図。 — 既存ノート §7.2（herabuna.jp、shinike.exblog）。仕組み（水流か糸ずれか）を検証した資料はない。

### Inferences
- ［推定］**吸い込み流**。吸い込みを点湧き出し（吸い込み）Q とみなすと、距離 r での流速は u = Q/(4πr²)。Q ≈ 10⁻⁵ m³/s（口径 約 1 cm、口での流速 約 0.1 m/s 程度。既存ノート §2.1 の範囲から概算）とすると、r = 0.3 m で u ≈ 9×10⁻⁶ m/s、r = 1 m で 8×10⁻⁷ m/s。これがウキ（c ≈ 3×10⁻³ N·s/m）に加える力は、F ≈ c·u ≈ 3×10⁻⁸ N 以下（目盛りに換算すると 0.01 mm 未満）。
- ［推定］**泳ぐ魚の体の流れ**。体長 20–40 cm、等価半径 a ≈ 3 cm、速さ U = 0.1 m/s のポテンシャル双極子では u ≈ U(a/r)³。r = 0.3 m で 1×10⁻⁴ m/s、r = 0.5 m で 2×10⁻⁵ m/s。最も近い r = 0.3 m でも F ≈ 3×10⁻⁷ N（0.1 mm 相当）。航跡の渦はもっと遠くまで届くが、強さは体の流れと同じ程度。カッツケ（浅ダナ、魚がウキの直下 10–20 cm）で、魚がウキの足・胴を直接かすめる場合だけ、水を通した影響が目に見える大きさになりうる。
- ［推定］**糸への直接の接触（糸ずれ・スレ）**。魚がハリスや道糸に体・ヒレで触れると、横から押された糸の張力の変化が、そのまま 10⁻⁵–10⁻⁴ N 規模でウキに届く。サワリの主な物理的な候補は、水流ではなく、①エサの周りでの小さな吸い込み・つつき（ハリ経由）と、②糸への接触、と考えるのが妥当。モデル（§7.4「サワリ = 小吸引」）の方向性と矛盾しない。
- ［推定］水面の波（魚の水面近くの泳ぎによるさざ波）は、ウキの固有周期が長い（Q1）ので、上下動としてはほとんど伝わらない。

### Gaps
- 魚が作る流れが浮子を動かすことを測定・検証した研究は見つからなかった。
- 「サワリ」の原因（水流・糸ずれ・小さな吸い込み）を区別した実験はない。

---

### 付記：未取得で再取得を勧める資料（J-STAGE のメンテナンス明けに）
1. 山邉・熊本・西原（2005）精密工学会誌 71(11):1448–1453「釣り仕掛けアニメーションのための抗力係数の同定と過渡的糸挙動の再現」：糸の抗力係数と c の出典。
2. 熊本・西原・平岡（2002）精密工学会誌 68(5):681–686「棒浮き釣りの力学解析とアニメーション」。
3. 山邉ら（2006）精密工学会誌 72(7):895–902：ガン玉の配置の数値。
