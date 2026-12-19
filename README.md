# TheAwase

ヘラブナ釣りの「アワセの瞬間」だけに特化した、物理駆動の釣りシミュレータ。
ファイトや取り込みは扱わず、**竿を立てるタイミングと動かし方だけでフッキングの成否が決まる**。
成否は魚の内部タイマーではなく、口の中のハリの位置・口の開き・ハリ先に伝わった力と速度・組織の穿刺条件という物理量から決まる。

> v0.2.0 は旧版（Pygame 版）を捨ててゼロから作り直した **物理コア**（描画なし・ヘッドレス）です。
> 描画とゲーム画面は次の段階で、このコアの上に載せます。旧版の資料は `docs/legacy/` にあります。

## 構成

```
src/theawase/core/
  params.py      全パラメータ（dataclass）と YAML / JSON ローダ（単位検査つき）
  rod.py         竿: 擬似剛体モデル（回転ばね・ダンパ付きヒンジ, Howell 2001）
  line.py        糸: 張力のみの Kelvin–Voigt 要素（たるみ＝不感帯）
  float_body.py  ウキ: スライス分割の浮力・抗力・付加質量をもつ 2D 剛体（姿勢は形状から自然に決まる）
  tackle.py      オモリ・ハリ＋エサ: 水中の点質量（Maxey–Riley 型、エサは溶解する）
  rig_design.py  エサ無しのトップ露出からオモリ量を決める静的設計
  fish/          魚: 剛体（body）・吸い込み流れ場（suction）・行動層（behavior）
  hooking.py     口内のエサとハリ、フッキング 4 段階（差し替え可能）
  world.py       全要素を物理的因果で結合し、1 kHz で積分
  simulator.py   描画フレームと物理刻みの分離（手元入力の補間）
  scenarios.py   検証用シナリオ（魚をエサの手前に置く等）
  cli.py         ヘッドレス実行（CSV 出力）
params/
  default.yaml              既定パラメータ（1 行 1 項目、値・単位・出典区分）
  hooking_params_v0.1.json  数理モデル文書 v0.1 のパラメータ（そのまま読み込める）
```

力の伝達経路はハリスの張力だけで、旧版のような直結係数は持ちません。

```
手元(入力) → 竿 ─道糸─ ウキ ─道糸─ オモリ ─ハリス×2─ ハリ+エサ ← 吸い込み流・魚体まわりの流れ ← 魚
```

## 実行

```bash
pip install -e ".[dev]"
pytest                         # 全テスト（約 1 分）。速いものだけなら: pytest -m "not slow"
theawase-sim --seconds 30 --out run.csv          # ヘッドレス実行
theawase-sim --params params/default.yaml my.yaml --seed 3
```

Python から:

```python
from theawase.core import Simulator, HandInput, load_params

sim = Simulator(params=load_params("params/default.yaml"))
snap = sim.advance(1 / 60, HandInput(pivot=(0.0, 1.0), angle=0.20))   # 描画 1 フレームぶん進める
print(snap.float_exposure_marks, snap.fish[0].state, sim.world.events)
```

## パラメータ

`params/default.yaml` のグループとキーは数理モデル文書（`hooking_model.md` §10 / `hooking_params.json`）と一対一です。
変えたい項目だけを書いたファイルを重ねられます。

```yaml
# my.yaml
suction:
  U_max: 1.2
hook:
  mu_point: {value: 0.5, unit: "-"}   # unit を書くと読み込み時に単位を検査
```

## 数理モデル

フッキングと摂餌は数理モデル文書 v0.1 に従います（吸い込みの形状関数 Muller et al. 1982 / Wainwright & Day 2007、
流速の空間減衰 Day et al. 2005、コイ科の時間比 Staab et al. 2012、穿刺の速度依存 Mahvash & Dupont 2010 など）。
テストは文書 §11 の検証項目 V1〜V7 を含みます。
