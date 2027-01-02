# iPhone アプリ

- **TheAwase**（`TheAwase.xcodeproj`）: iPhone だけで遊ぶアプリ。[使い方](#iphone-だけで遊ぶアプリtheawase)
- **TheAwase 竿**（`TheAwaseRod.xcodeproj`）: iPhone を竿にして Mac で遊ぶアプリ。すぐ下から

# TheAwase 竿（iPhone アプリ）

iPhone を竿にして、Mac の TheAwase を操作するアプリです。Bluetooth でつながるので、Wi-Fi もペアリングも要りません。
合わせた瞬間と、その結果が手に返ります。アタリは振動でも画面でも知らせません（正解の合図になるため）。

必要なもの: iOS 17 以降の iPhone、Xcode を入れた Mac（Xcode 27 は macOS 26.6 以降）、Apple ID、USB ケーブル。

## 1. Mac にコードを用意する

ターミナルで実行します。

```bash
cd ~/local/project_workspace/TheAwase
git status --short                 # 何か出たら、切り替える前に中身を確かめる
git switch main && git pull --ff-only
python3 --version                  # 3.10 以上であること
[ -d .venv ] || python3 -m venv .venv
.venv/bin/pip install -e .
open ios/TheAwaseRod.xcodeproj     # Xcode で開く
```

## 2. iPhone に入れる（初回だけの準備を含む）

1. Xcode を初めて起動したとき、部品の選択が出たら **iOS** を選んで入れる。
2. メニュー **Xcode → Settings → Apple Accounts** で Apple ID にサインインする。
3. iPhone をケーブルで Mac につなぎ、iPhone に「このコンピュータを信頼しますか?」と出たら「信頼」を選ぶ。
4. Xcode の上部中央の実行先メニューから自分の iPhone を選ぶ。出てこなければ、同じメニューの **Manage Devices…** で iPhone を選び、**Pair** を押す。
5. iPhone の **設定 → プライバシーとセキュリティ → デベロッパモード** を入れて再起動し、再起動後の確認でも有効にする（この項目は手順 4 の後に現れる）。
6. Xcode の左の一覧で一番上の **TheAwaseRod**（青いアイコン）→ TARGETS の **TheAwaseRod** → **Signing & Capabilities** を開く。
   - **Set Up Signing** ボタンがあれば押す。なければ **Automatically manage signing** を入れる。
   - **Team** に自分の名前（無料なら「(Personal Team)」付き）を選ぶ。
   - Bundle Identifier が使えないと言われたら、末尾に好きな文字を足す（例 `com.github.rash0402.TheAwaseRod2`）。
7. 左上の実行ボタン（▶）を押す。キーチェーンのパスワードを聞かれたら、Mac のログインパスワードを入れて「常に許可」。
8. 「信頼されていないデベロッパ」と出て開けないときは、iPhone の **設定 → 一般 → VPNとデバイス管理** で自分の Apple ID を選んで信頼し、もう一度 ▶ を押す。
9. アプリが開いたら、Bluetooth の利用を許可する。「手応えを試す」のボタンで振動を確かめる。

一度入れば、ケーブルを外してもホーム画面から開けます。

**無料の Apple ID では 7 日で開けなくなります。** iPhone をつないで ▶ を押し直せば、また 7 日使えます（[Apple の説明](https://developer.apple.com/support/compare-memberships)）。

### 署名の設定を毎回やり直さないために（任意）

`ios/Config/Local.xcconfig` に自分のチーム番号を書くと、Xcode が `project.pbxproj` を書き換えずに済み、更新の取り込みで衝突しません。このファイルは git に入りません。

```
DEVELOPMENT_TEAM = XXXXXXXXXX
```

## 3. 遊ぶ

```bash
cd ~/local/project_workspace/TheAwase
.venv/bin/theawase --phone-app     # 起動後に B キーでも切り替えられる
```

1. macOS が Bluetooth の利用を尋ねたら許可する。
2. iPhone でアプリを開く。数秒で自動でつながる。
3. iPhone の上端を竿先に見立てて画面へ向け、0.3 秒ほど止めると構えになる。素早く立てると合わせ。
4. 打ち返しは iPhone のボタンの長押しか、Mac の Space。

画面の下側は竿の握りの絵で、触れても何も起きません。ここを手のひらで握ります。ボタンは握りのすぐ上にあり、長押しだけを受け付けます。
ウキを見ている間は画面を暗くします。

| 手応え | 振動 |
|---|---|
| 構えが決まった | 小さくコトッ |
| 合わせた | 短く鋭く 1 回 |
| 釣れた | 重みが乗り、3 回引く（1 秒ほど） |
| すっぽ抜け・浅掛かり | 乗りかけた重みがふっと消える |
| 糸切れ | 乾いた 2 連 |
| スレ・向こう合わせ | 鈍く間のびした 2 回 |
| 空振り | 何もなし（竿が軽いまま） |
| Mac との接続が切れた | iPhone の「警告」の振動 |

つながる前の画面で、それぞれを試せます。振動を切ることもできます。

### 合わせた後に見返す

結果が出ると「振り返る」が現れます。合わせの約 2.5 秒前から結果までの、ウキの動きと水中（エサ・魚）を同じ時刻で並べて再生します。
下の線はトップの目盛りの動きで、エサが口の中にあった間と合わせの瞬間に印が付きます。線を指でなぞると、その時刻を見られます。
水中の様子は、結果が決まるまで iPhone へ送りません。打ち返すと閉じます。マウスで合わせた投は対象外です。

感度は `--phone-gain`、揺れの遊びと通信のならしは `params/game.yaml` の `phone_*` で変えられます。

## つながらない・振動しないとき

ゲームの待ち画面の一番上に、止まっている段階が出ます。

| 表示 | すること |
|---|---|
| iPhone のアプリを探しています | iPhone でアプリを画面に出す（裏に回すと止まる）。両方の Bluetooth を確かめる |
| Bluetooth の利用が許可されていません | Mac のシステム設定 → プライバシーとセキュリティ → Bluetooth で、ゲームを起動したアプリ（ターミナルなど）を入れ、B キーを 2 回押す |
| iPhone のアプリの版が合いません | 手順 2 で、アプリを入れ直す |
| Bluetooth の処理が止まりました | 起動元のアプリが Bluetooth に対応していない可能性が高い。macOS 標準の「ターミナル」から起動し直す |
| Bluetooth 用の部品 bleak がありません | `.venv/bin/pip install -e .` を実行し、ゲームを起動し直す |

振動しないときは、iPhone の 設定 → アクセシビリティ → タッチ → バイブレーション が入っているかを確かめます。

## 作り

- `RodLink.swift`: CoreMotion の姿勢（100 Hz）を Bluetooth LE の通知で送る。端末の長辺の単位ベクトルを、鉛直を z とする座標で送るだけで、竿の角度への変換と構えの判定は Mac 側（`src/theawase/game/phone.py`）が行う。
- `Wire.swift`: 通信の形式。Mac 側の `src/theawase/game/phone_ble.py` と同じ値にする（`tests/test_phone_ble.py` が検査する）。
- `Haptics.swift`: 振動の形。合図はゲームが決め、アプリは鳴らすだけ。
- `Replay.swift` / `ReplayView.swift`: 振り返りのデータと画面。ウキと水中の絵は Bluetooth に依存しない。形式は `src/theawase/game/replay.py` と揃える。
- `Screens.swift`: 画面。SwiftUI だけで書いてあり、`ios/tools/render_screens.swift` で Mac 上で画像にできる。
- `ios/tools/make_icon.py`: アイコンを描く。

## 画面と振動の根拠

| 決めたこと | 根拠 | 種類 |
|---|---|---|
| 下側を握りにし、操作を置かない | 端末に操作を増やすと意図しない入力が増え、握りの外に置けば避けられる（[Le ほか, CHI 2018](https://www.medien.ifi.lmu.de/pubdb/publications/pub/le2018fingersrange/le2018fingersrange.pdf)）。へら竿は竿尻を手のひらに当てて包む（[へら師 N 氏](https://ameblo.jp/herabunashi-n/entry-12761427658.html)） | 文献、釣り人の経験則 |
| 握りは綿糸巻き、両端は籐 | 手の触れる所を滑りにくい綿糸、両端を籐にする作りが一般的（[へら竿の意匠](https://charmedbybamboorod.blogspot.com/2020/08/grip.html)） | 愛好家の解説 |
| 振動を強さでなくリズムで分ける | 振動の 3 要素のうち、リズムの識別率が最も高い（96.7%。[Brown ほか, 2006](https://core.ac.uk/download/1393792.pdf)。腕に付けた振動子での値で、iPhone での値ではない） | 文献 |
| 短い振動を、原因の動作にひもづける | [Apple の設計指針](https://developer.apple.com/design/human-interface-guidelines/playing-haptics) | 公式指針 |
| 空振りは何も返さない、すっぽ抜けは重みが消える、糸切れは乾いた 2 連 | 出典なし。竿に掛かる荷重の変化からの推測で、実釣の感覚との照合が要る | 推測 |

# iPhone だけで遊ぶアプリ（TheAwase）

Mac もインターネットも要りません。入れ方は竿アプリの手順 1・2 と同じで、開くファイルが `ios/TheAwase.xcodeproj` に、TARGETS が **TheAwase** に変わります。
竿アプリとは別のアプリとして並びます。無料の Apple ID では、こちらも 7 日で開けなくなります。

1. ウキの画面を見やすい角度で iPhone を持ち、0.3 秒ほど止めると構えになる。
2. 合わせは、画面を見たまま上端を手前へ素早く起こす。設定で「指で払う」（画面に指を置いて構え、上へ払う）に変えられる。
3. 結果が出たら、振り返るか、打ち返す。アタリは振動でも画面でも知らせない。水中が見えるのは結果の後の振り返りだけ。
4. 魚は投ごとに 1〜3 尾が、違う大きさで、いろいろな向きから寄ってくる。数の上限は設定の「寄ってくる数」（1〜5 尾）、大きさの分布は `physics.json` の `size` で変えられる。根拠と仮定は `docs/research/hera_feeding.md` §7.34。

## 数値を変える

「ファイル」アプリの **このiPhone内 → TheAwase** に `physics.json`（物理）か `game.json`（操作）を置くと、書いた項目だけが上書きされます。
項目と単位は同じ場所の `既定値/` を見てください。もとの値は `params/default.yaml` と `params/game.yaml` で、変えたら `python tools/gen_cpp_params.py` で作り直します。

## 作り

- `../cpp/`: 物理とゲーム進行の C++ 版。Python 版（`src/theawase/`）と同じ式・同じ順番で計算する。どちらかを変えたら、もう一方も直して `pytest tests/test_cpp_core.py` で見比べる。
- `TheAwase/Game.swift`: 画面の更新ごとに物理を進め、姿勢を読む。`Stage.swift`: ウキと水面の絵。`GameScreen.swift`: 画面と設定。
- 振動・振り返りの画面は `TheAwaseRod/` のファイルを共用する。
- 起動時に `--demo` を付けると自動で 1 投し、実時間比（`PERF`）と結果（`RESULT`）を標準出力に書く。

「上端を手前へ起こす」を既定にしたのは、画面を見続けたまま手首で動かせるという推測からで、文献や実機での比較による根拠はまだありません。
