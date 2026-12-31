// 画面。SwiftUI だけで書き、Bluetooth や端末の機能には触れない（ios/tools/render_screens.swift が Mac 上で画像にできるように）。
//
// 考え方: 遊んでいる間、目は Mac のウキにある。iPhone は見る画面ではなく、手に持つ竿。
//   - 下側は竿の握り。手のひらが触れ続ける場所なので、操作は何も置かない
//   - 操作は握りのすぐ上（親指が届く所）に置き、長押しだけを受け付ける
//   - アタリを待つ間は暗く静かにする。アタリは画面でも振動でも知らせない

import SwiftUI

enum RodPhase: UInt8 {
    case none = 0  // Mac からまだ何も届いていない
    case arming = 1  // 構える前
    case fishing = 2  // ウキを見ている
    case awase = 3  // 合わせた直後
    case result = 4
    case paused = 5
    case mouse = 6  // Mac 側がマウスの操作に戻っている
}

enum RodOutcome: UInt8 {
    case none = 0
    case hooked = 1
    case foul = 2
    case tippetBreak = 3
    case lineBreak = 4
    case shallow = 5
    case slipped = 6
    case miss = 7
    case selfHooked = 8
    case simError = 9
}

struct RodState: Equatable {
    enum Link: Equatable {
        case preparing
        case waiting  // Mac を待っている
        case lost  // 遊んでいる途中で切れた
        case connected
        case problem(String, openSettings: Bool)
    }

    var link = Link.preparing
    var phase = RodPhase.none
    var outcome = RodOutcome.none
    var hits = 0
    var strikes = 0
    var text = ""  // Mac からの説明。1 行目が見出しのこともある
    var elevation = 0.0  // 端末の仰角 [rad]。構える前だけ更新する
    var replay: Replay?  // 結果が出た後だけ届く
}

struct RodActions {
    var recast: () -> Void = {}
    var rearm: () -> Void = {}
    var tryHaptic: (Wire.Haptic) -> Void = { _ in }
    var openSettings: () -> Void = {}
}

enum Ink {
    static let deep = Color(red: 0.035, green: 0.075, blue: 0.070)
    static let water = Color(red: 0.075, green: 0.165, blue: 0.150)
    static let paper = Color(red: 0.93, green: 0.92, blue: 0.86)
    static let gold = Color(red: 0.94, green: 0.84, blue: 0.59)

    /// 文字の大きさ。iPhone では設定の文字サイズに従う。Mac で画面を画像にするときは iPhone の標準の大きさにする
    static func text(_ style: Font.TextStyle) -> Font {
        #if os(macOS)
        let sizes: [Font.TextStyle: CGFloat] = [.headline: 17, .callout: 16, .subheadline: 15, .footnote: 13, .caption: 12, .caption2: 11]
        return .system(size: sizes[style] ?? 17, weight: style == .headline ? .semibold : .regular)
        #else
        return .system(style)
        #endif
    }

    static func mincho(_ size: CGFloat) -> Font { .custom("HiraMinProN-W6", size: size) }
}

struct RodScreen: View {
    let state: RodState
    @Binding var hapticsOn: Bool
    var actions = RodActions()
    @State var reviewing = false
    var reviewAt: Double?  // 振り返りをこの時刻で止めて開く（画面の見本用）

    /// ウキを見ている間は、手元の明かりが目に入らないよう落とす
    private var quiet: Bool { state.link == .connected && state.phase == .fishing && state.text.isEmpty }

    var body: some View {
        Group {
            if reviewing, let replay = state.replay {
                review(replay)
            } else {
                rod
            }
        }
        .foregroundStyle(Ink.paper)
        .onChange(of: state.replay == nil) { _, gone in if gone { reviewing = false } }
    }

    /// 振り返りの間は手に持って見る画面。竿の絵は出さず、打ち返しだけを残す
    private func review(_ replay: Replay) -> some View {
        VStack(spacing: 14) {
            HStack(alignment: .firstTextBaseline) {
                Text(firstLine).font(Ink.mincho(24)).foregroundStyle(state.outcome == .hooked ? Ink.gold : Ink.paper)
                Spacer()
                Button { reviewing = false } label: {
                    Text("閉じる").frame(minWidth: 64, minHeight: 44, alignment: .trailing).contentShape(Rectangle())
                }
                .buttonStyle(.plain)
            }
            ReplayPlayer(replay: replay, stopAt: reviewAt)
            HoldPad(title: "長押しで打ち返す", seconds: 0.4, prominent: false, action: actions.recast)
        }
        .padding(.horizontal, 20)
        .padding(.vertical, 10)
        .background(Ink.deep)
    }

    private var rod: some View {
        GeometryReader { g in
            VStack(spacing: 0) {
                Shaft().frame(height: g.size.height * 0.09)
                    .overlay(alignment: .leading) {
                        if showsTip {
                            Text("竿先を\nMac の画面へ").font(Ink.text(.footnote)).fixedSize().offset(x: 26)
                        }
                    }
                Spacer(minLength: 8)
                message
                Spacer(minLength: 8)
                controls
                    .padding(.horizontal, 24)
                    .padding(.bottom, 14)
                Shaft().frame(height: 22)
                Grip(caption: gripCaption)
                    .frame(width: min(g.size.width * 0.62, 280), height: g.size.height * 0.34)
            }
            .frame(width: g.size.width, height: g.size.height)
        }
        .opacity(quiet ? 0.6 : 1)
        .background(LinearGradient(colors: quiet ? [Ink.deep, Ink.deep] : [Ink.water, Ink.deep],
                                   startPoint: .top, endPoint: .bottom))
        .animation(.easeOut(duration: 0.25), value: quiet)
    }

    // MARK: 中央の文

    @ViewBuilder private var message: some View {
        switch state.link {
        case .preparing:
            Headline("支度中", note: "Bluetooth を準備しています")
        case .waiting:
            Headline("竿を継ぐ", note: "Mac のゲームで B キーを押すと\n自動でつながります")
        case .lost:
            Headline("切れました", note: "ゲームを終えたか、Mac から離れたようです。\n自動でつなぎ直します", color: Ink.gold)
        case .problem(let text, _):
            Headline("つなげません", note: text, color: Ink.gold)
        case .connected:
            connected
        }
    }

    @ViewBuilder private var connected: some View {
        switch state.phase {
        case .none:
            Headline("つながりました", note: "")
        case .arming:
            VStack(spacing: 18) {
                Headline("構える", note: state.text)
                TiltLine(elevation: state.elevation).frame(width: 190, height: 84)
            }
        case .fishing:
            Headline(state.text.isEmpty ? "待ち" : "エサ切れ", note: state.text)
        case .awase:
            Headline("合わせ", note: "")
        case .result:
            VStack(spacing: 20) {
                Headline(firstLine, note: rest, color: state.outcome == .hooked ? Ink.gold : Ink.paper)
                if state.strikes > 0 || state.hits > 0 {
                    Text("釣果 \(state.hits) 枚　合わせ \(state.strikes) 回")
                        .font(Ink.text(.footnote))
                        .foregroundStyle(Ink.paper.opacity(0.7))
                }
            }
        case .paused:
            Headline("休憩", note: "Mac の P キーで再開します")
        case .mouse:
            Headline("竿置き", note: "マウスで操作中です。\nMac の B キーで竿に戻ります")
        }
    }

    private var firstLine: String {
        state.text.split(separator: "\n", maxSplits: 1).first.map(String.init) ?? ""
    }

    private var rest: String {
        let parts = state.text.split(separator: "\n", maxSplits: 1)
        return parts.count > 1 ? String(parts[1]) : ""
    }

    /// 持つ向きが決まる前だけ、上端が竿先だと示す
    private var showsTip: Bool {
        state.link == .waiting || state.link == .connected && state.phase == .arming
    }

    private var gripCaption: String {
        switch state.link {
        case .waiting, .preparing: return "ここを握る"
        case .connected: return state.phase == .arming ? "ここを握る" : ""
        default: return ""
        }
    }

    // MARK: 操作

    @ViewBuilder private var controls: some View {
        switch state.link {
        case .waiting:
            FeelPanel(hapticsOn: $hapticsOn, play: actions.tryHaptic)
        case .problem(_, openSettings: true):
            Button(action: actions.openSettings) { PadLabel(title: "設定を開く", prominent: true) }
                .buttonStyle(.plain)
        case .connected where state.phase == .result:
            VStack(spacing: 10) {
                // 届くまでの間も場所を空けておき、打ち返しの位置を動かさない
                Button { reviewing = true } label: {
                    Text("振り返る")
                        .font(Ink.text(.headline))
                        .frame(maxWidth: .infinity, minHeight: 48)
                        .background(Ink.paper.opacity(0.12), in: RoundedRectangle(cornerRadius: 14))
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .opacity(state.replay == nil ? 0 : 1)
                .disabled(state.replay == nil)
                HoldPad(title: "長押しで打ち返す", seconds: 0.4, prominent: true, action: actions.recast)
            }
        case .connected where state.phase == .fishing:
            HStack(spacing: 12) {
                // 待っている間に触れても働かないよう、長めに押す
                HoldPad(title: "構え直す", seconds: 0.7, prominent: false, action: actions.rearm)
                HoldPad(title: "打ち返す", seconds: 0.7, prominent: !state.text.isEmpty, action: actions.recast)
            }
        default:
            EmptyView()
        }
    }
}

struct Headline: View {
    let title: String
    let note: String
    let color: Color

    init(_ title: String, note: String, color: Color = Ink.paper) {
        self.title = title
        self.note = note
        self.color = color
    }

    var body: some View {
        VStack(spacing: 12) {
            Text(title)
                .font(Ink.mincho(44))
                .minimumScaleFactor(0.5)
                .lineLimit(1)
                .foregroundStyle(color)
            if !note.isEmpty {
                Text(note)
                    .font(Ink.text(.callout))
                    .lineSpacing(4)
                    .multilineTextAlignment(.center)
                    .foregroundStyle(Ink.paper.opacity(0.85))
            }
        }
        .padding(.horizontal, 24)
        .accessibilityElement(children: .combine)
    }
}

/// 握りから画面の上へ抜ける竿。上端が竿先の側だと、文を読まなくても分かるように
struct Shaft: View {
    var body: some View {
        Rectangle()
            .fill(LinearGradient(colors: [Color(red: 0.36, green: 0.22, blue: 0.10), Color(red: 0.80, green: 0.58, blue: 0.30),
                                          Color(red: 0.42, green: 0.26, blue: 0.12)], startPoint: .leading, endPoint: .trailing))
            .frame(width: 13)
            .accessibilityHidden(true)
    }
}

/// 綿糸巻きの握り。両端は籐の飾り巻き。触れても何も起きない
struct Grip: View {
    let caption: String

    var body: some View {
        ZStack {
            Canvas { c, size in
                let shape = Path(roundedRect: CGRect(origin: .zero, size: size), cornerRadius: 34)
                c.clip(to: shape)
                c.fill(shape, with: .color(Color(red: 0.10, green: 0.15, blue: 0.22)))
                // 綿糸: 少し斜めに詰めて巻いた糸目
                for y in stride(from: -12.0, to: size.height + 12, by: 5) {
                    var thread = Path()
                    thread.move(to: CGPoint(x: 0, y: y + 7))
                    thread.addLine(to: CGPoint(x: size.width, y: y))
                    c.stroke(thread, with: .color(.white.opacity(0.10)), lineWidth: 1.6)
                }
                // 籐
                for top in [0.0, size.height - 30] {
                    c.fill(Path(CGRect(x: 0, y: top, width: size.width, height: 30)),
                           with: .color(Color(red: 0.62, green: 0.40, blue: 0.18)))
                    for k in 0...5 {
                        c.fill(Path(CGRect(x: 0, y: top + Double(k) * 6 - 0.6, width: size.width, height: 1.2)),
                               with: .color(.black.opacity(0.35)))
                    }
                }
                // 丸みの陰
                c.fill(shape, with: .linearGradient(
                    Gradient(colors: [.black.opacity(0.55), .white.opacity(0.10), .black.opacity(0.55)]),
                    startPoint: .zero, endPoint: CGPoint(x: size.width, y: 0)))
            }
            if !caption.isEmpty {
                Text(caption)
                    .font(Ink.text(.callout).weight(.medium))
                    .padding(.horizontal, 14)
                    .padding(.vertical, 7)
                    .background(Ink.deep.opacity(0.75), in: Capsule())
            }
        }
        .allowsHitTesting(false)
        .accessibilityHidden(caption.isEmpty)
    }
}

/// 構える前だけ出す、横から見た竿の傾き。水平に近いほど構えやすい
struct TiltLine: View {
    let elevation: Double

    var body: some View {
        Canvas { c, size in
            let base = CGPoint(x: 16, y: size.height * 0.6)
            var level = Path()
            level.move(to: base)
            level.addLine(to: CGPoint(x: size.width, y: base.y))
            c.stroke(level, with: .color(Ink.paper.opacity(0.4)), style: StrokeStyle(lineWidth: 1, dash: [4, 5]))
            let n = size.width - 24
            var rod = Path()
            rod.move(to: base)
            rod.addLine(to: CGPoint(x: base.x + n * cos(elevation), y: base.y - n * sin(elevation)))
            c.stroke(rod, with: .color(Ink.gold), style: StrokeStyle(lineWidth: 4, lineCap: .round))
        }
        .accessibilityHidden(true)
    }
}

/// つながる前に、手応えの意味を手で覚えるための一覧
struct FeelPanel: View {
    @Binding var hapticsOn: Bool
    let play: (Wire.Haptic) -> Void

    private let kinds: [(String, Wire.Haptic)] = [
        ("構え", .armed), ("合わせ", .strike), ("釣れた", .catched),
        ("すっぽ抜け", .slip), ("糸切れ", .snap), ("スレ", .heavy),
    ]

    var body: some View {
        VStack(spacing: 10) {
            HStack {
                Text("手応えを試す").font(Ink.text(.footnote)).foregroundStyle(Ink.paper.opacity(0.75))
                Spacer()
                Button { hapticsOn.toggle() } label: {
                    Text(hapticsOn ? "振動 入" : "振動 切")
                        .font(Ink.text(.footnote).weight(.medium))
                        .foregroundStyle(hapticsOn ? Ink.gold : Ink.paper.opacity(0.75))
                        .frame(minWidth: 72, minHeight: 44, alignment: .trailing)
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
            }
            ForEach(0..<2, id: \.self) { row in
                HStack(spacing: 8) {
                    ForEach(kinds[(row * 3)..<(row * 3 + 3)], id: \.0) { name, kind in
                        Button { play(kind) } label: {
                            Text(name)
                                .font(Ink.text(.subheadline))
                                .frame(maxWidth: .infinity, minHeight: 44)
                                .background(Ink.paper.opacity(0.10), in: RoundedRectangle(cornerRadius: 10))
                        }
                        .buttonStyle(.plain)
                    }
                }
            }
            .opacity(hapticsOn ? 1 : 0.4)
            .disabled(!hapticsOn)
        }
    }
}

struct PadLabel: View {
    let title: String
    let prominent: Bool
    var progress: CGFloat = 0

    var body: some View {
        Text(title)
            .font(Ink.text(.headline))
            .foregroundStyle(prominent ? Ink.deep : Ink.paper)
            .frame(maxWidth: .infinity, minHeight: prominent ? 84 : 64)
            .background(alignment: .leading) {
                GeometryReader { g in
                    (prominent ? Color.white.opacity(0.45) : Ink.gold.opacity(0.4)).frame(width: g.size.width * progress)
                }
            }
            .background(prominent ? Ink.gold : Ink.paper.opacity(0.12))
            .clipShape(RoundedRectangle(cornerRadius: 18))
            .contentShape(Rectangle())
    }
}

/// 長押しだけを受け付ける。押し始めと、働いた瞬間を指に返すので、見なくても押せる
struct HoldPad: View {
    let title: String
    let seconds: Double
    let prominent: Bool
    let action: () -> Void
    @State private var pressing = false
    @State private var done = 0

    var body: some View {
        PadLabel(title: title, prominent: prominent, progress: pressing ? 1 : 0)
            .animation(pressing ? .linear(duration: seconds) : nil, value: pressing)
            .onLongPressGesture(minimumDuration: seconds, maximumDistance: 40, perform: {
                done += 1
                action()
            }, onPressingChanged: { pressing = $0 })
            .sensoryFeedback(.selection, trigger: pressing) { _, now in now }
            .sensoryFeedback(.impact(weight: .medium), trigger: done)
            .accessibilityElement()
            .accessibilityLabel(title)
            .accessibilityAddTraits(.isButton)
            .accessibilityAction { action() }
    }
}
