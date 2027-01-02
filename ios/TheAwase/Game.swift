// 計算部分（cpp/）と端末をつなぐ: 画面の更新に合わせて物理を進め、傾きか指を竿の入力として渡し、手応えを返す。
// すべてメインスレッドで動く。

import CoreMotion
import QuartzCore
import SwiftUI
import UIKit

/// 毎コマ変わる値（ウキの画面だけが見る）
final class StageClock: ObservableObject {
    @Published var frame = StageFrame()
}

final class Game: ObservableObject {
    @Published private(set) var state = GameState()
    let clock = StageClock()
    let haptics = Haptics()

    private var core: OpaquePointer?
    private let motion = CMMotionManager()
    private var link: CADisplayLink?
    private var last: CFTimeInterval?
    private var touch: CGPoint?
    private var camera = StageCamera()
    private var meter = Meter()
    private let demo = CommandLine.arguments.contains("--demo")
    private var demoTime = 0.0

    init() {
        load()
    }

    deinit {
        ta_destroy(core)
    }

    // MARK: 設定ファイル

    /// アプリに入れた設定を読み、書類フォルダに同じ名前のファイルがあれば、書いてある項目だけを上書きする
    private func load() {
        let files = FileManager.default
        let documents = files.urls(for: .documentDirectory, in: .userDomainMask)[0]
        func bundled(_ name: String) -> String {
            guard let url = Bundle.main.url(forResource: name, withExtension: "json"),
                  let text = try? String(contentsOf: url, encoding: .utf8) else { return "" }
            // 項目名と単位を調べられるよう、既定値の写しを置いておく（読むのは「既定値」の外に置いたファイルだけ）
            let copy = documents.appendingPathComponent("既定値", isDirectory: true)
            try? files.createDirectory(at: copy, withIntermediateDirectories: true)
            try? text.write(to: copy.appendingPathComponent(name + ".json"), atomically: true, encoding: .utf8)
            return text
        }
        func own(_ name: String) -> String {
            (try? String(contentsOf: documents.appendingPathComponent(name + ".json"), encoding: .utf8)) ?? "{}"
        }
        var error = [CChar](repeating: 0, count: 512)
        let seed = demo ? 2 : Int64.random(in: 0..<1_000_000_000)
        core = ta_create(bundled("physics"), own("physics"), bundled("game"), own("game"), seed, &error, error.count)
        guard let core else {
            state.problem = String(cString: error)
            return
        }
        var segments = [TASegment](repeating: TASegment(), count: 16)
        let count = Int(ta_segments(core, &segments, Int32(segments.count)))
        clock.frame.float = FloatShape(segments: segments.prefix(count).map {
            FloatShape.Segment(length: $0.length, bottom: $0.r_bottom, top: $0.r_top, isTop: $0.is_top)
        }, mark: ta_mark_spacing(core))
        for knob in Knob.allCases {
            if let saved = UserDefaults.standard.object(forKey: knob.key) as? Double { _ = ta_set(core, knob.core, saved) }
        }
        readKnobs()
    }

    // MARK: 操作

    func start(input: RodInputKind) {
        guard core != nil else { return }
        haptics.start()
        use(input)
        guard link == nil else { return }
        last = nil
        let link = CADisplayLink(target: self, selector: #selector(tick(_:)))
        link.add(to: .main, forMode: .common)
        self.link = link
    }

    func pause() {
        link?.invalidate()
        link = nil
        touch = nil
        motion.stopDeviceMotionUpdates()
    }

    func use(_ input: RodInputKind) {
        guard let core else { return }
        let tilt = input == .tilt && motion.isDeviceMotionAvailable && !demo
        state.input = tilt ? .tilt : .finger
        ta_use_motion(core, tilt)
        if tilt, !motion.isDeviceMotionActive {
            motion.deviceMotionUpdateInterval = 0.01
            // 磁気は使わない（方位が乱れるため）。方位のずれは、竿が竿掛けにある間に MotionRod が吸収する
            motion.startDeviceMotionUpdates(using: .xArbitraryZVertical)
        } else if !tilt {
            motion.stopDeviceMotionUpdates()
        }
    }

    func touch(_ p: CGPoint?) { touch = p }

    func rearm() {
        if let core { ta_rearm(core) }
    }

    func recast() {
        guard let core else { return }
        ta_recast(core)
        camera = StageCamera()
        demoTime = 0
        state.result = nil
        state.replay = nil
        refresh()
    }

    func set(_ knob: Knob, _ value: Double) {
        guard let core else { return }
        UserDefaults.standard.set(ta_set(core, knob.core, value), forKey: knob.key)
        readKnobs()
    }

    private func readKnobs() {
        guard let core else { return }
        for knob in Knob.allCases {
            let s = ta_setting(core, knob.core)
            state.knobs[knob] = KnobValue(value: s.value, range: s.low...s.high, step: s.step)
        }
    }

    // MARK: 1 コマ

    @objc private func tick(_ link: CADisplayLink) {
        guard let core else { return }
        let dt = last.map { link.timestamp - $0 } ?? 0
        last = link.timestamp
        guard dt > 0 else { return }
        if demo { play(dt) }
        if state.input == .tilt {
            if let r = motion.deviceMotion?.attitude.rotationMatrix {
                // CMRotationMatrix は「基準の座標 → 端末の座標」。行が、端末の軸（右・上・画面の手前）を基準の座標で表したもの
                ta_attitude(core, [r.m11, r.m12, r.m13], [r.m21, r.m22, r.m23], [r.m31, r.m32, r.m33])
            }
        } else {
            ta_touch(core, touch != nil, Double(touch?.x ?? 0), Double(touch?.y ?? 0))
        }
        let before = ta_view(core).t, began = CACurrentMediaTime()
        let events = Int(ta_update(core, dt))
        let spent = CACurrentMediaTime() - began
        let view = ta_view(core)
        feel(events)
        if events & Int(TA_EVENT_RESULT) != 0 { finish() }
        clock.frame.advance(view, dt: dt, camera: &camera, side: ta_result_yaw(core))
        refresh()
        if !view.landed, let line = meter.add(dt: dt, simulated: view.t - before, spent: spent) {
            state.speed = line
            if demo { print("PERF", line) }
        }
    }

    /// 画面の文字に関わる値。変わったときだけ書き換える（毎コマ画面全体を作り直さない）
    private func refresh() {
        guard let core else { return }
        let v = ta_view(core)
        var s = state
        switch v.phase {
        case TA_ARMING: s.phase = v.hint == TA_HINT_LOWER_HAND ? .lowerHand : .arming
        case TA_FISHING: s.phase = .fishing
        case TA_AWASE: s.phase = .awase
        default: s.phase = .result
        }
        s.hits = Int(v.hits)
        s.strikes = Int(v.strikes)
        if v.landed {
            s.size = v.fish_length
            s.best = max(s.best, v.fish_length)
        }
        s.baitGone = v.bait_gone
        if s != state { state = s }
    }

    private func finish() {
        guard let core else { return }
        state.result = GameResult(
            kind: String(cString: ta_result_kind(core)), title: String(cString: ta_result_title(core)),
            note: String(cString: ta_result_subtitle(core)),
            details: String(cString: ta_result_details(core)).split(separator: "\n").map(String.init))
        var bytes = [UInt8](repeating: 0, count: ta_replay(core, nil, 0))
        if !bytes.isEmpty {
            _ = ta_replay(core, &bytes, bytes.count)
            state.replay = Replay(bytes)
        }
        if demo { print("RESULT", state.result?.title ?? "", state.replay?.scenes.count ?? 0) }
    }

    /// 合わせた瞬間と、その結果だけを手に返す。アタリは知らせない
    private func feel(_ events: Int) {
        let table: [(Int32, Wire.Haptic)] = [
            (Int32(TA_EVENT_ARMED), .armed), (Int32(TA_EVENT_STRIKE), .strike), (Int32(TA_EVENT_CATCH), .catched),
            (Int32(TA_EVENT_SLIP), .slip), (Int32(TA_EVENT_SNAP), .snap), (Int32(TA_EVENT_HEAVY), .heavy),
        ]
        for (bit, kind) in table where events & Int(bit) != 0 { haptics.play(kind) }
    }

    /// --demo: 人の手なしで投を繰り返す（実機の速さを測る、画面を確かめる）
    private func play(_ dt: Double) {
        demoTime += dt
        let up = min(max((demoTime - 9) / 0.12, 0), 1)
        touch = demoTime > 0.5 ? CGPoint(x: 200, y: 600 - 130 * up) : nil
        if demoTime > 16 { recast() }
    }
}

/// 物理が実時間に追いついているかを 5 秒ごとに見る
private struct Meter {
    private var wall = 0.0, simulated = 0.0, spent = 0.0, worst = 0.0
    private var frames = 0

    mutating func add(dt: Double, simulated s: Double, spent c: Double) -> String? {
        wall += dt
        simulated += s
        spent += c
        worst = max(worst, c)
        frames += 1
        guard wall >= 5 else { return nil }
        defer { self = Meter() }
        return String(format: "実時間の %.2f 倍・%.0f コマ/秒・計算 平均 %.2f ms 最大 %.1f ms",
                      simulated / wall, Double(frames) / wall, spent / Double(frames) * 1000, worst * 1000)
    }
}

extension Knob {
    var core: TAKnob {
        switch self {
        case .count: return TA_FISH_COUNT
        case .activity: return TA_ACTIVITY
        case .intake: return TA_INTAKE
        case .hold: return TA_HOLD
        }
    }

    var key: String { "knob." + rawValue }
}
