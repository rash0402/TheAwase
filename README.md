# TheAwase

ヘラブナ釣りの「アワセの瞬間」だけに特化した、物理駆動の釣りシミュレータ。
ファイトや取り込みは扱わず、**竿を立てるタイミングと動かし方だけでフッキングの成否が決まる**。
成否は魚の内部タイマーではなく、口の中のハリの位置・口の開き・ハリ先に伝わった力と速度・組織の穿刺条件という物理量から決まる。

> v0.2.0 で旧版（Pygame 版）を捨て、描画から切り離した **物理コア** をゼロから作り直しました。
> その上に pygame-ce のゲーム画面（`src/theawase/game/`）を載せています。旧版の資料は `docs/legacy/` にあります。

## 遊び方（macOS）

Python 3.10 以上が必要です（python.org 版か Homebrew の `brew install python`）。

```bash
git clone https://github.com/rash0402/TheAwase.git && cd TheAwase
python3 -m venv .venv && source .venv/bin/activate   # fish なら: source .venv/bin/activate.fish
pip install -e .
theawase                       # 起動（python -m theawase.game でも可）
```

旧版で入れた `pygame` が同じ環境にあると `pygame-ce` と衝突します。その場合は先に `pip uninstall pygame` してください。

| 操作 | 内容 |
|---|---|
| マウスを上下 | 竿を立てる／寝かせる（画面の上へ動かすほど竿が立つ） |
| マウスを左右 | 竿を左右に振る（上下と同時なら斜め合わせ） |
| 素早く上へ（斜め上も可） | アワセ（横に振るだけではならない） |
| ← / → | 動かすバーを選ぶ（画面左の縦バー。左から魚の活性、吸い込みの時間、咥えている時間） |
| ↑ / ↓ | 選んだバーを上げる／下げる（起動時は活性） |
| Tab | 水中ビューの表示／非表示（隠すとウキだけで勝負する本番） |
| Space（または R） | 回収して打ち返し（毎回新しいエサが付く） |
| P | 一時停止／再開（別のウィンドウへ移ると自動で止まる） |
| B | iPhone の専用アプリ（Bluetooth、振動つき）とマウスを切り替え |
| C | iPhone のブラウザで操作する方式とマウスを切り替え |
| O | 全体図の表示／非表示（既定は非表示） |
| F | フルスクリーン |
| H | 操作説明の表示切り替え |
| Esc / Q | 終了 |

![ゲーム画面](docs/screenshots/game_hooked.png)

左がウキのトップ（プレイヤーの視点）、右が水中ビュー（魚・エサ・ハリス、口元の拡大図）です。竿から仕掛けまでの全体図は O キーで出せます（上の画像は全体図を出していた頃のものです）。
合わせたあと手が上がったまま Space で打ち返しても、手を手前へ戻して 0.3 秒ほど止めれば、そこが新しい構えになります。
正解のタイミングを示すゲージはありません。ナジミ・サワリ・アタリをウキで読んで合わせます。
合わせたあと、物理の結果（口掛かり・すっぽ抜け・空振り・ハリス切れなど）と、吸い込みから何秒後に合わせたかを表示します。
Space で回収すると、新しいエサを付けて次の投に移ります。

```bash
theawase --hide-underwater           # 本番モードで起動
theawase --params my.yaml            # 物理パラメータを重ねがけ
theawase --sensitivity 500           # マウス感度（竿 1 rad あたりの移動量 px、既定 350。大きいほど鈍い）
theawase --rest-band 20              # 竿掛けの遊び（この px までのマウスの揺れでは竿が動かない、既定 14）
theawase --seed 42                   # 魚の行動の乱数を固定
```

### iPhone を竿にする（専用アプリ、振動つき）

`theawase --phone-app`（またはゲーム中に B）で、専用の iPhone アプリと Bluetooth でつなぎます。合わせた瞬間と釣れたときに iPhone が振動します。
アプリの入れ方と遊び方は [ios/README.md](ios/README.md) にあります。

### iPhone を竿にする（ブラウザ）

アプリを入れずに、Safari でページを開いて iPhone の傾きで竿を操作する方式です。振動はありません。
main を更新した後に初めて使うときは、QR コード用の部品を入れるため `pip install -e .` をもう一度実行してください。

1. Mac で `theawase --phone` で起動する（またはゲーム中に C）。macOS が着信接続の許可を尋ねたら許可する。
2. iPhone を Mac と同じ Wi-Fi につなぎ、画面の QR をカメラで読む。
3. 「接続はプライベートではありません」の警告で「詳細を表示」→「このWebサイトを閲覧」を選ぶ（Mac が自分で作った証明書のため）。
4. 「はじめる」を押し、「動作と方向」へのアクセスを許可する。
5. iPhone の上端を竿先に見立てて画面へ向け、0.3 秒ほど止めると構えになる。素早く立てると合わせ、斜め上なら斜め合わせ。

打ち返しは iPhone のボタンの長押しか Mac の Space。手を構えの高さへ戻して止めると、次の構えになります。
姿勢を変えたときは「この高さで構え直す」を長押しします。接続が切れている間は時間が止まります。

- 感度: `theawase --phone --phone-gain 0.5`（iPhone を 1 rad 傾けたときに竿が立つ角度 [rad]、既定 0.7。小さいほど鈍い）。遊びと通信のならしは `params/game.yaml` の `phone_*`。
- つながらないとき: ゲームの待ち画面の一番上に、どこまで届いたかが出ます。
  - 「まだ何も届いていません」: Chrome など Safari 以外で開いたなら、iPhone の「設定」→「プライバシーとセキュリティ」→「ローカルネットワーク」でそのアプリを許可します。Mac の「システム設定」→「ネットワーク」→「ファイアウォール」が Python の着信を止めていないかも確かめます。大学や公衆の Wi-Fi は端末どうしの通信を止めていることがあるので、iPhone のインターネット共有に Mac をつなぐ方法も試してください。Mac に複数のネットワークや VPN があるときは、N キーで別のアドレスの QR に切り替えるか、`--phone-host` で指定します。
  - それ以外で止まるとき: 画面に出たアドレスを Safari に入力して開いてください（QR はいつものブラウザで開くため、Chrome を既定にしていると Chrome で開きます）。
- Tailscale: Mac と iPhone が同じ tailnet に接続中なら、自動で Tailscale のアドレスを QR に出します（端末どうしの通信を止めている Wi-Fi でも届きます）。証明書の警告もなくしたいときは `theawase --phone-tailscale` で起動します。Tailscale 管理画面の DNS で「Enable HTTPS」を済ませておく必要があり、この Mac の名前（`….ts.net`）が証明書の公開台帳に載ります。
- 証明書とアドレスの合言葉は `~/.theawase/phone/` に作ります。消せば作り直します。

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
src/theawase/game/
  session.py     ゲーム進行（1 投ごとのラウンド、アワセ検出、物理イベントからの結果判定）。描画非依存
  pointer.py     マウスの位置から竿の角度（構えの基準、一時停止と再開）。描画非依存
  phone.py       iPhone の姿勢から竿の角度（座標系、通信の揺らぎのならし、構え）。描画・通信に非依存
  phone_server.py  iPhone の Safari にページ（phone_page.html）を配り、姿勢を受け取る HTTPS サーバ
  phone_ble.py   専用の iPhone アプリ（ios/）との Bluetooth。別プロセスで受け、振動の合図を送る
  replay.py      合わせた後の振り返り（ウキと水中の記録）。結果が出てから iPhone へ送る
  tailscale.py   Tailscale のアドレスの検出と、正規の証明書での中継（tailscale serve）
  render.py      描画: ウキの視点・全体図・水中ビュー
  app.py         メインループと操作（エントリーポイント theawase）
  fonts.py       日本語フォントの検索（THEAWASE_FONT で指定も可）
params/
  default.yaml              既定パラメータ（1 行 1 項目、値・単位・出典区分）
  hooking_params_v0.1.json  数理モデル文書 v0.1 のパラメータ（そのまま読み込める）
```

力の伝達経路はハリスの張力だけで、旧版のような直結係数は持ちません。

```
手元(入力) → 竿 ─道糸─ ウキ ─道糸─ オモリ ─ハリス×2─ ハリ+エサ ← 吸い込み流・魚体まわりの流れ ← 魚
```

## 魚の画像

水中ビューと釣れた場面の魚は `assets/fish/` の切り抜き画像（作者が Gemini で生成した画像から作成）で描く。
姿勢は 3 枚（`hera_side` 通常・`hera_approach` 餌に寄る・`hera_suck` 口を開けて吸い込む）を行動状態と口の開きで重ねて切り替え、
体の後半を短冊に分けてしならせ、尾びれの幅の伸び縮みで尾の振りを見せる。右向きは左右反転。
`hera_top`（上面）・`hera_front`（正面）は今は未使用。画像が見つからないときは手続き生成の絵に戻る。

元画像から切り抜き直すとき: `pip install -e ".[assets]"` のあと
`python tools/cut_fish_sprites.py 元画像のフォルダ assets/fish`（views.png / approach.png / suck.png を置く）。

## 開発

```bash
pip install -e ".[dev]"
pytest                         # 全テスト（直列で約 20 分）。速いものだけなら: pytest -m "not slow"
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
