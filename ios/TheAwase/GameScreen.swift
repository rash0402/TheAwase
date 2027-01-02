// 画面の組み立て。SwiftUI だけで書き、端末の機能や計算部分には触れない。
//
// 考え方: 待っている間はウキが主役。文字と操作は水面より下に、暗く小さく置く。
//   - 傾ける操作では画面に触れる必要がないので、働くボタンは長押しだけ（握り直しで誤って働かないように）
//   - 結果は水面の下に出し、ウキと魚を隠さない

import SwiftUI

enum RodInputKind: String, CaseIterable, Identifiable {
    case tilt, finger
    var id: String { rawValue }
    var name: String { self == .tilt ? "手首で起こす" : "指で払う" }
}

enum Knob: String, CaseIterable, Identifiable {
    case count, activity, intake, hold
    var id: String { rawValue }
    var name: String {
        switch self {
        case .count: return "寄ってくる数"
        case .activity: return "活性"
        case .intake: return "吸い込みの時間"
        case .hold: return "咥えている時間"
        }
    }
}

struct KnobValue: Equatable {
    var value: Double
    var range: ClosedRange<Double>
    var step: Double
}

struct GameResult: Equatable {
    var kind: String
    var title: String
    var note: String
    var details: [String]
    var caught: Bool { kind == "hooked" }
}

struct GameState: Equatable {
    enum Phase { case arming, lowerHand, fishing, awase, result }

    var phase = Phase.arming
    var input = RodInputKind.tilt
    var hits = 0
    var strikes = 0
    var size = 0.0  // 今釣れた魚の体長 [m]
    var best = 0.0  // これまでで一番大きい魚 [m]
    var baitGone = false
    var result: GameResult?
    var replay: Replay?
    var knobs: [Knob: KnobValue] = [:]
    var speed = ""  // 計算の速さ（設定の画面に出す）
    var problem: String?  // 設定ファイルが読めないなど、始められない理由
}

struct GameActions {
    var recast: () -> Void = {}
    var rearm: () -> Void = {}
    var touch: (CGPoint?) -> Void = { _ in }
    var set: (Knob, Double) -> Void = { _, _ in }
    var tryHaptic: (Wire.Haptic) -> Void = { _ in }
}

struct GameScreen<Water: View>: View {
    let state: GameState
    @Binding var input: RodInputKind
    @Binding var hapticsOn: Bool
    var actions = GameActions()
    @ViewBuilder let water: () -> Water
    @State private var reviewing = false
    @State private var showsSettings = false
    @GestureState private var finger: CGPoint?

    var body: some View {
        ZStack {
            water().ignoresSafeArea()
            if let problem = state.problem {
                Headline("始められません", note: "設定ファイルを直してください。\n" + problem, color: Ink.gold)
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
                    .background(Ink.deep.opacity(0.9))
            } else if reviewing, let replay = state.replay {
                review(replay)
            } else {
                play
            }
        }
        .foregroundStyle(Ink.paper)
        .onChange(of: state.replay == nil) { _, gone in if gone { reviewing = false } }
        .sheet(isPresented: $showsSettings) {
            SettingsSheet(state: state, input: $input, hapticsOn: $hapticsOn, actions: actions)
        }
    }

    private var best: String { state.best > 0 ? "（最大 \(cm(state.best))）" : "" }

    private func cm(_ m: Double) -> String { String(format: "%.0f cm", m * 100) }

    private var play: some View {
        VStack(spacing: 0) {
            HStack(alignment: .top) {
                if state.strikes > 0 || state.hits > 0 {
                    Text("釣果 \(state.hits) 枚\(best)　合わせ \(state.strikes) 回")
                        .font(Ink.text(.footnote).monospacedDigit())
                        .foregroundStyle(Ink.paper.opacity(0.65))
                        .padding(.top, 14)
                }
                Spacer()
                Button { showsSettings = true } label: {
                    Image(systemName: "slider.horizontal.3")
                        .foregroundStyle(Ink.paper.opacity(0.65))
                        .frame(width: 44, height: 44)
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityLabel("設定")
            }
            .padding(.horizontal, 16)
            touchArea
            bottom
                .padding(.horizontal, 20)
                .padding(.bottom, 8)
        }
        .animation(.easeOut(duration: 0.25), value: state.phase)
    }

    /// 指で払う操作の場所。置いた所が構えになる
    private var touchArea: some View {
        Color.clear
            .contentShape(Rectangle())
            .gesture(DragGesture(minimumDistance: 0, coordinateSpace: .global)
                .updating($finger) { value, held, _ in held = value.location }, including: state.input == .finger ? .all : .none)
            .onChange(of: finger) { _, p in actions.touch(p) }
            .accessibilityHidden(true)
    }

    @ViewBuilder private var bottom: some View {
        switch state.phase {
        case .arming:
            guide("構える", "ウキが見やすい角度で止めてください")
        case .lowerHand:
            guide("構える", "手を構えの高さへ戻してください")
        case .fishing, .awase:
            VStack(spacing: 12) {
                if state.baitGone {
                    Text("エサがなくなりました").font(Ink.text(.footnote)).foregroundStyle(Ink.gold)
                } else if state.strikes == 0 {
                    // 一度合わせたら、もう出さない
                    Text(state.input == .tilt ? "上端を手前へ素早く起こすと合わせ" : "画面に指を置き、素早く上へ払うと合わせ")
                        .font(Ink.text(.footnote)).foregroundStyle(Ink.paper.opacity(0.75))
                }
                HStack(spacing: 12) {
                    if state.input == .tilt {
                        HoldPad(title: "構え直す", seconds: 0.7, prominent: false, action: actions.rearm)
                    }
                    HoldPad(title: "打ち返す", seconds: 0.7, prominent: false, action: actions.recast)
                }
                .opacity(state.baitGone ? 1 : 0.55)
            }
        case .result:
            if let result = state.result { card(result) }
        }
    }

    private func guide(_ title: String, _ note: String) -> some View {
        VStack(spacing: 8) {
            Text(title).font(Ink.mincho(30))
            Text(note).font(Ink.text(.callout)).foregroundStyle(Ink.paper.opacity(0.85))
        }
        .frame(maxWidth: .infinity)
        .padding(.vertical, 26)
        .accessibilityElement(children: .combine)
    }

    private func card(_ r: GameResult) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack(alignment: .firstTextBaseline) {
                Text(r.caught ? "釣れた！" : r.title)
                    .font(Ink.mincho(32)).foregroundStyle(r.caught ? Ink.gold : Ink.paper)
                Spacer()
                if r.caught { Text("\(cm(state.size))　\(state.hits) 枚目").font(Ink.mincho(20)).foregroundStyle(Ink.gold) }
            }
            Text(r.caught ? r.title + "　" + r.note : r.note).font(Ink.text(.callout))
            VStack(alignment: .leading, spacing: 3) {
                ForEach(r.details, id: \.self) { Text($0) }
            }
            .font(Ink.text(.footnote))
            .foregroundStyle(Ink.paper.opacity(0.75))
            HStack(spacing: 12) {
                if state.replay != nil {
                    Button { reviewing = true } label: { PadLabel(title: "振り返る", prominent: false) }.buttonStyle(.plain)
                }
                HoldPad(title: "長押しで打ち返す", seconds: 0.4, prominent: false, action: actions.recast)
            }
            .padding(.top, 4)
        }
        .padding(18)
        .background(Ink.deep.opacity(0.78), in: RoundedRectangle(cornerRadius: 24))
    }

    private func review(_ replay: Replay) -> some View {
        VStack(spacing: 14) {
            HStack(alignment: .firstTextBaseline) {
                Text(state.result?.title ?? "").font(Ink.mincho(24)).foregroundStyle(state.result?.caught == true ? Ink.gold : Ink.paper)
                Spacer()
                Button { reviewing = false } label: {
                    Text("閉じる").frame(minWidth: 64, minHeight: 44, alignment: .trailing).contentShape(Rectangle())
                }
                .buttonStyle(.plain)
            }
            ReplayPlayer(replay: replay)
            HoldPad(title: "長押しで打ち返す", seconds: 0.4, prominent: false, action: actions.recast)
        }
        .padding(.horizontal, 20)
        .padding(.vertical, 10)
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background(Ink.deep.ignoresSafeArea())
    }
}

struct SettingsSheet: View {
    let state: GameState
    @Binding var input: RodInputKind
    @Binding var hapticsOn: Bool
    let actions: GameActions
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    Picker("合わせ方", selection: $input) {
                        ForEach(RodInputKind.allCases) { Text($0.name).tag($0) }
                    }
                    .pickerStyle(.segmented)
                } header: {
                    Text("合わせ方")
                } footer: {
                    Text(input == .tilt ? "画面を見たまま持ち、上端を手前へ素早く起こします。斜めに起こすと斜め合わせになります。"
                        : "画面に指を置いて構え、素早く上へ払います。斜めに払うと斜め合わせになります。")
                }
                Section {
                    ForEach(Knob.allCases) { knob in
                        if let k = state.knobs[knob] { row(knob, k) }
                    }
                } header: {
                    Text("魚")
                } footer: {
                    Text("寄ってくる数は次の投から変わり、投ごとに 1 尾からこの数までで決まります。咥えている時間を長くすると、合わせやすくなります。")
                }
                Section("手応え") {
                    Toggle("振動", isOn: $hapticsOn)
                    Button("合わせを試す") { actions.tryHaptic(.strike) }.disabled(!hapticsOn)
                    Button("釣れたを試す") { actions.tryHaptic(.catched) }.disabled(!hapticsOn)
                }
                if !state.speed.isEmpty {
                    Section("計算の速さ") { Text(state.speed).font(.footnote).monospacedDigit() }
                }
            }
            .navigationTitle("設定")
            .toolbar { ToolbarItem(placement: .confirmationAction) { Button("閉じる") { dismiss() } } }
        }
        .tint(Ink.gold)
    }

    private func row(_ knob: Knob, _ k: KnobValue) -> some View {
        VStack(alignment: .leading) {
            HStack {
                Text(knob.name)
                Spacer()
                Text(label(knob, k.value)).foregroundStyle(.secondary).monospacedDigit()
            }
            Slider(value: Binding(get: { k.value }, set: { actions.set(knob, $0) }), in: k.range, step: k.step)
                .accessibilityLabel(knob.name)
        }
    }

    private func label(_ knob: Knob, _ v: Double) -> String {
        switch knob {
        case .count: return v < 1.5 ? "1 尾" : String(format: "最大 %.0f 尾", v)
        case .activity: return String(format: "%.1f ", v) + (v < 0.34 ? "低い" : v > 0.66 ? "高い" : "ふつう")
        case .intake: return String(format: "%.2f 秒", v)
        case .hold: return v < 0.5 ? "短い" : v >= 1 ? "長い" : "ふつう"  // 基準値で、実際に咥えている秒数とは違う
        }
    }
}
