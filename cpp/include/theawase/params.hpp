// パラメータの読み込み（JSON）。項目と既定値は params_gen.hpp（元は src/theawase/core/params.py）。
// 値だけ（U_max: 1.0）でも {value, unit, status, ...} でもよい。未知の項目・単位違い・0 以下の値はエラーにする。
#pragma once
#include <string>

#include "game_gen.hpp"
#include "params_gen.hpp"

namespace theawase {

/// base に JSON を重ねて返す。読めなければ std::runtime_error（項目名つきの日本語）
CoreParams load_params_json(const std::string& text, const CoreParams& base = CoreParams());

/// 体長 length の魚 1 尾ぶんの値（params.py の for_length）
CoreParams for_length(const CoreParams& base, double length);

/// 操作の設定（params/game.yaml と同じ項目。物理ではない）
struct GameConfig {
    InputConfig input;
    SessionConfig session;
};
GameConfig load_game_json(const std::string& text, const GameConfig& base = GameConfig());

}  // namespace theawase
