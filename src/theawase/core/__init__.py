"""TheAwase 物理コア（描画非依存）。

描画・入力から完全に分離した、ヘッドレスで動く物理シミュレーション層。
約 1 kHz の固定刻みで積分し、描画側は `Simulator` からスナップショットを読むだけにする。

主な構成:
    params      全パラメータ（dataclass）と YAML/JSON ローダ
    rod         竿（擬似剛体モデル: 回転バネ・ダンパ付きヒンジ）
    line        張力のみのバネ・ダンパ（道糸・ハリスのたるみ）
    float_body  ウキ（スライス分割による浮力・姿勢・流体力の 2D 剛体）
    tackle      オモリ・ハリ・エサ（点質量、エサは溶解で体積減少）
    fluid       抗力係数の経験式など流体力学の小道具
    fish/       魚（剛体＋吸い込み流れ場＋行動決定層）
    hooking     フッキング判定モデル（差し替え可能）
    world       全要素を物理的因果順に結合して 1 ステップ進める
    simulator   描画フレームと物理刻みの分離（入力の補間を含む）
"""

from theawase.core.params import CoreParams, load_params
from theawase.core.simulator import HandInput, Simulator
from theawase.core.world import World

__all__ = ["CoreParams", "load_params", "HandInput", "Simulator", "World"]
