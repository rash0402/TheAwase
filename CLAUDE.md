# CLAUDE.md

このファイルは、Claude Code (claude.ai/code) がこのリポジトリで作業する際のガイダンスを提供します。

## プロジェクト概要

**TheAwase** は「アワセの瞬間」のみに特化した、物理駆動型ヘラブナ釣りシミュレータ。
v0.2.0 で旧 Pygame 版を破棄し、描画から分離した**物理コア**（`src/theawase/core/`）をゼロから作り直した。
ゲーム画面は `src/theawase/game/`（pygame-ce）。コアの `Snapshot` を読んで描画し、竿の仰角と左右の振り（マウス上下・左右、`App.rod_input`）を入力として渡す。
魚の絵は `assets/fish/` の切り抜き画像（`game/fishart.py` の `PhotoHeraArtist`、作り直しは `tools/cut_fish_sprites.py`）。
マウス → 竿角の対応（構え: 手が止まったところを基準にし、構えた後は置き直さない。一時停止）は `game/pointer.py`（描画非依存）。
iPhone を竿にする操作（C キー・`--phone`）は `game/phone.py`（姿勢 → 竿角、通信の揺らぎのならし。描画・通信に非依存）と `game/phone_server.py`（自己署名の HTTPS でページ `phone_page.html` を配り、POST で受け取る。iOS の Safari は自己署名では WebSocket を拒む）。Tailscale のアドレスの検出と中継は `game/tailscale.py`。
専用の iPhone アプリ（B キー・`--phone-app`、`ios/TheAwaseRod`、Swift）とは `game/phone_ble.py` が Bluetooth LE でつなぐ（iPhone が周辺機器、Mac が bleak で受ける。macOS に強制終了されてもゲームが落ちないよう別プロセス）。通信の形式は `ios/TheAwaseRod/Wire.swift` と `phone_ble.py` を揃える（`tests/test_phone_ble.py` が検査）。振動と画面で返すのは本人の動作（構え・合わせ）と合わせた後の結果だけで、アタリは知らせない（`App._phone_view`・`_phone_haptics`）。画面は `Screens.swift` に SwiftUI だけで書き、`ios/tools/render_screens.swift` で Mac 上で画像にできる。合わせた後の振り返り（ウキと水中、`game/replay.py` ↔ `Replay.swift`・`ReplayView.swift`）は結果が確定してからだけ送る。形式を変えたら `ios/tools/make_replay_sample.py` で見本を作り直す。合わせ・釣れたの振動の形は本人が実機で確認済みなので、変えるときは確かめる。
入力系を直すときは `test_hand_trajectories_down_sideways_and_up_together` と `test_phone_trajectories_down_sideways_and_up` を回す。
ゲーム側に正解タイミングの窓やゲージは持たない（結果は `classify_awase` で物理イベントから決める）。

- フッキング成否は物理量だけで決める（魚の内部タイマーや判定時間窓を書き込まない）。
- ウキへの伝達はハリス張力の経路だけ（直結係数を作らない）。
- 確率的な要素は行動層（吸い込みの時刻・保持時間・ハリのロール角など）に限り、乱数はシードから生成。

設計資料: 数理モデル文書 `hooking_model.md` v0.1（プロジェクト共有フォルダ `model/`）、
そのパラメータ `params/hooking_params_v0.1.json`。旧版資料は `docs/legacy/`（GDD・アタリ分類など）。採餌行動の調査と出典は `docs/research/hera_feeding.md`。

## ビルド・実行

```bash
pip install -e ".[dev]"
pytest                      # 全テスト（直列で約 20 分）
pytest -m "not slow"        # フルシステムのアワセ試行を除く
theawase                    # ゲーム起動
theawase-sim --seconds 30   # ヘッドレス実行
```

依存: `numpy>=1.24`, `pyyaml>=6.0`, `segno>=1.5`（iPhone 用の QR）, `bleak>=3.0`（macOS のみ、iPhone アプリとの Bluetooth）, `pygame-ce>=2.4`（`pygame` と同居させない）。
画面の確認はヘッドレスでできる: `SDL_VIDEODRIVER=dummy python -m theawase.game --demo --fixed-dt 0.0166667 --frames 600 --screenshot out.png --screenshot-at 300 550`。開発用: `pytest>=7.0`。Python `>=3.10`。

## アーキテクチャ

- `world.World` が全要素を保持し、`step()` で 1 刻み（既定 1 ms）進める。全要素の力を先に計算し、
  半陰的オイラー法で同時に積分する。最も硬い糸の ω·dt が閾値を超えると自動でサブステップ分割。
- 道糸（竿先〜ウキ足）は `mainline.SinkingLine`: 沈む多リンク（見かけ重量・付加質量・Re 依存の Morison 抗力）を後退オイラーで積分。
  既定の構えは穂先を水深約 10 cm に入れる。`line.main_line_model: straight` で従来の一直線の片側ばねに戻せる。
- バラケ（上バリ）の粒子は `groundbait.Groundbait`: 沈降（Ferguson & Church 2004）＋魚の流れ＋乱れで動き、匂いの湧き出しになる。サワリは実在する粒子を吸う（`groundbait.enabled: false` で従来の仮定）。
- 魚の流れ（`World.water_velocity_many`）: 魚体の双極子流・後流の渦輪と呼吸（`core/wake.py`）は 3D で求めて竿の面へ、吸い込み流は口軸まわりに軸対称で、口軸からの距離を 3D で測る。
  ハリス・ウキ〜オモリ・道糸の抗力は水に対する相対速度で計算する。魚体がハリス・ウキ〜オモリを通ると体の脇を回る経路で張力を出す（`World._contact_detour`）。
- 魚の大きさ: `World(lengths=[...])` で 1 尾ずつ体長を変える。体長ごとの値は `CoreParams.for_length`（魚は `fish.params`、ワールド共通は `world.params`）。投ごとの尾数と体長は `GameSession._draw_fish`（Mac 版の既定は 1 尾・固定、iPhone 版は最大 3 尾）。
- 口内のハリと組織の接触は `hooking.GeometricPunctureMouth` が `dt_strike`（0.1 ms）で解く。飲み込まれたエサは口腔の奥の喉の狭まり（`params.throat`）の先にあり、ハリ先が狭まりの縁に当たれば喉掛かり（部位 `throat`）。
- `simulator.Simulator` は描画フレームと物理刻みを分離し、手元入力をフレーム間で線形補間する。
- 差し替え点: 行動層（`World(brain_factory=...)`）、口内・フッキング（`mouth_factory=...`）、吸い込み（`Fish(suction=...)`）。
- `snapshot()` は描画用の読み取り専用データ。描画側は物理状態を書き換えない。

### iPhone 完結アプリ（`ios/TheAwase`）

- 計算部分は `cpp/`（C++17、依存なし）。`core/` と `game/session.py`・`replay.py` の移植で、式・乱数を引く順番まで Python 版に合わせてある。
  **Python 版の物理や判定を変えたら、`cpp/` の同じ所も変える**。`tests/test_cpp_core.py` が、同じ種の合わせ・結果の文・振り返りを見比べる（C++ のコンパイラがなければ飛ばす）。
- 構造体とアプリの設定（`params_gen.hpp`・`game_gen.hpp`・`physics.json`・`game.json`）は `python tools/gen_cpp_params.py` で作る。直接書き換えない。
- `theawase_c.h` が Swift への窓口。魚とエサの様子は、結果が決まるまで渡さない。
- 振動・振り返りの画面・部品は、竿アプリ（`ios/TheAwaseRod`）のファイルをそのまま使う。

## コーディング規約

- **操作の設定**: マウス感度・アワセ検出・活性バーの初期値など物理でない値は `params/game.yaml`（`game/config.py`）。テストがコードの既定値との一致を検査する。未知の節・項目やありえない値は読み込み時に項目名つきのエラーにする（物理側は `params.py` の `_POSITIVE`）。
- **パラメータの集中管理**: 物理定数はすべて `core/params.py` の dataclass に置き、`params/default.yaml` を再生成して同期する
  （`save_params(CoreParams(), "params/default.yaml", header=...)`）。テスト `test_default_yaml_matches_code_defaults` が不一致を検出する。
- 新しいパラメータには単位と区分（lit / derived / empirical / placeholder / standard / inherited / ext）を `P(...)` で付ける。
- **座標系**: x 水平（釣り人から沖へ正）、y 鉛直上向き正、y=0 が水面、z 釣り人から見て右が正。竿（左右の振り hand_yaw）・道糸・ウキ・オモリ・エサは 3D。魚は竿の面を水平角 χ だけ回した自分の鉛直面を、バラケ粒子は x–y 面を動き、`core/plane.py` で 3D へ写す（2.5D）。Snapshot は従来の (x, y) 項目に加えて 3D の `*3` 項目と `rod_yaw` を持つ。左向きの魚も口座標の背側は上（`hooking.mouth_frame`）。
- **単位系**: SI（m, kg, s, N, Pa）、角度は rad。
- **安全ガード**: 加速度・角加速度の上限で発散を防ぎ、上限に当たった回数を `World.guard_trips` に記録する（0 が正常）。
- **言語**: コード（変数名・関数名）は英語、コメント・ドキュメント・ユーザー向け文字列は日本語。

## GUI/Visualization Debugging

- When fixing GUI/visualization issues, NEVER claim the fix is working until the user has confirmed with a screenshot.
- When asked to fix a visual or physical bug, always investigate BOTH the rendering layer AND the simulation/physics layer.
- When the user asks to fix a specific visual element, ask for clarification about what should REMAIN before making changes.

## General Rules

- Always use the correct directory name. Check existing directory names with `ls` before referencing paths.

## ワークフロールール

- 自明でないタスク（3ステップ以上、アーキテクチャ決定）ではプランモードに入ること。
- 問題発生時は停止して直ちに再計画。無理に進めない。
- 動作を証明せずにタスクを完了にしない（テスト実行、ログ確認）。
- バグ報告は自律的に調査・修正。
