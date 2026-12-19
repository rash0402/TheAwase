"""魚: 物理（剛体・流れ場）と行動決定層を分離して持つ。

    body.FishBody         質量・付加質量・流体抵抗をもつ 2D 剛体（文書 §4.1）
    suction.MullerSuction 口の開き G(t)・流速 U(t)・流れ場 u(x,t)（文書 §3、差し替え可能）
    behavior.HeraBrain    接近・品定め・吸い込み・保持・吐き出しを決める行動層（差し替え可能）
"""

from theawase.core.fish.behavior import FishBrain, FishCommand, FishObservation, HeraBrain, HeraState
from theawase.core.fish.body import Fish, FishBody
from theawase.core.fish.suction import MullerSuction, SuctionModel, SuctionPhase, shape_phi, spatial_profile

__all__ = [
    "Fish", "FishBody", "FishBrain", "FishCommand", "FishObservation", "HeraBrain", "HeraState",
    "MullerSuction", "SuctionModel", "SuctionPhase", "shape_phi", "spatial_profile",
]
