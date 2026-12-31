# TheAwase 竿（iPhone アプリ）

iPhone を竿にして、Mac の TheAwase を操作するアプリです。Bluetooth でつながるので、Wi-Fi もペアリングも要りません。
合わせた瞬間に短く、釣れたときに 1 秒ほど振動します。アタリの瞬間には振動しません（正解の合図になるため）。

必要なもの: iOS 17 以降の iPhone、Xcode を入れた Mac（Xcode 27 は macOS 26.6 以降）、Apple ID、USB ケーブル。

## 1. Mac にコードを用意する

ターミナルで実行します。作業フォルダは `TheAwase-iphone`（`TheAwase` の worktree）です。

```bash
cd ~/local/project_workspace/TheAwase-iphone
git status --short                 # 何か出たら、切り替える前に中身を確かめる
git fetch origin claude/project-thread-ly373i
git switch claude/project-thread-ly373i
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
9. アプリが開いたら、Bluetooth の利用を許可する。「合わせの振動を試す」「釣れた振動を試す」で振動を確かめる。

一度入れば、ケーブルを外してもホーム画面から開けます。

**無料の Apple ID では 7 日で開けなくなります。** iPhone をつないで ▶ を押し直せば、また 7 日使えます（[Apple の説明](https://developer.apple.com/support/compare-memberships)）。

## 3. 遊ぶ

```bash
cd ~/local/project_workspace/TheAwase-iphone
.venv/bin/theawase --phone-app     # 起動後に B キーでも切り替えられる
```

1. macOS が Bluetooth の利用を尋ねたら許可する。
2. iPhone でアプリを開く。数秒で自動でつながる。
3. iPhone の上端を竿先に見立てて画面へ向け、0.3 秒ほど止めると構えになる。素早く立てると合わせ。
4. 打ち返しは iPhone のボタンの長押しか、Mac の Space。

感度は `--phone-gain`、揺れの遊びと通信のならしは `params/game.yaml` の `phone_*` で変えられます。

## つながらない・振動しないとき

ゲームの待ち画面の一番上に、止まっている段階が出ます。

| 表示 | すること |
|---|---|
| iPhone のアプリを探しています | iPhone でアプリを画面に出す（裏に回すと止まる）。両方の Bluetooth を確かめる |
| Bluetooth の利用が許可されていません | Mac のシステム設定 → プライバシーとセキュリティ → Bluetooth で、ゲームを起動したアプリ（ターミナルなど）を入れ、B キーを 2 回押す |
| Bluetooth の処理が止まりました | 起動元のアプリが Bluetooth に対応していない可能性が高い。macOS 標準の「ターミナル」から起動し直す |
| Bluetooth 用の部品 bleak がありません | `.venv/bin/pip install -e .` を実行し、ゲームを起動し直す |

振動しないときは、iPhone の 設定 → アクセシビリティ → タッチ → バイブレーション が入っているかを確かめます。

## 片付け（マージの後）

Xcode で署名の設定をすると `project.pbxproj` に自分のチームの番号が書き込まれるので、`git status` に変更ありと出るのは正常です。
それ以外に残したい変更がないことを確かめてから消します。

```bash
cd ~/local/project_workspace/TheAwase-iphone && git status --short
cd ../TheAwase
git worktree remove --force ../TheAwase-iphone
git branch -d claude/project-thread-ly373i
```

## 作り

- `RodLink.swift`: CoreMotion の姿勢（100 Hz）を Bluetooth LE の通知で送る。端末の長辺の単位ベクトルを、鉛直を z とする座標で送るだけで、竿の角度への変換と構えの判定は Mac 側（`src/theawase/game/phone.py`）が行う。
- `Wire.swift`: 通信の形式。Mac 側の `src/theawase/game/phone_ble.py` と同じ値にする（`tests/test_phone_ble.py` が検査する）。
- `Haptics.swift`: 振動の形。合図はゲームが決め、アプリは鳴らすだけ。
