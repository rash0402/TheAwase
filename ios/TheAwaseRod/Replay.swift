// 合わせた後の振り返りのデータ。Bluetooth にも画面にも依存しない。
// 形式は src/theawase/game/replay.py と同じ（一致は tests/test_replay.py と tools/render_screens.swift が確かめる）。

import CoreGraphics
import Foundation

struct Replay: Equatable {
    static let version: UInt8 = 1
    static let sized: UInt8 = 2  // 頭の直後に、魚ごとの体長（1 バイト、2 mm 単位）が付く版。大きさが基準と違うときだけ送られる
    static let usualLength = 0.35  // 版 1 の魚の体長 [m]（core/params.py の fish.length）
    static let headSize = 13
    static let frameSize = 16
    static let baitSize = 6
    static let fishSize = 9
    static let unit = 2e-4  // 位置の単位 [m]

    enum BaitState: UInt8 {
        case free = 0
        case inMouth = 1
        case hooked = 2
        case foul = 3
        case detached = 4
    }

    struct Bait: Equatable {
        var pos: CGPoint
        var diameter: Double  // [m]。0 はハリだけ
        var state: BaitState
    }

    struct Fish: Equatable {
        var mouth: CGPoint
        var center: CGPoint
        var gape: Double  // [m]
        var length = Replay.usualLength  // [m]
    }

    /// ある瞬間のウキと水中。位置は [m]、x は沖向き、y は水面から上向き
    struct Scene: Equatable {
        var time: Double  // 最初のコマから [s]
        var top: CGPoint
        var bottom: CGPoint
        var sinker: CGPoint
        var marks: Double  // 水面に出ている目盛り
        var baits: [Bait]
        var fish: [Fish]
    }

    /// ウキの形 [m]
    struct Shape: Equatable {
        var foot: Double
        var body: Double
        var mark: Double
        var radius: Double
    }

    let scenes: [Scene]
    let awase: Double?  // 合わせの時刻 [s]
    let shape: Shape

    var duration: Double { scenes[scenes.count - 1].time }

    /// 読めなければ nil（途中で欠けたものは出さない）
    init?(_ b: [UInt8]) {
        var i = 0
        func u8() -> UInt8 { defer { i += 1 }; return b[i] }
        func u16() -> UInt16 { defer { i += 2 }; return UInt16(b[i]) | UInt16(b[i + 1]) << 8 }
        func i16() -> Double { Double(Int16(bitPattern: u16())) }
        func point() -> CGPoint {
            let x = i16() * Self.unit
            return CGPoint(x: x, y: i16() * Self.unit)
        }
        guard b.count >= Self.headSize, b[0] == Self.version || b[0] == Self.sized else { return nil }
        let varied = u8() == Self.sized
        let fishCount = Int(u8()), count = Int(u16())
        let awaseTime = u16()
        guard count >= 2,
              b.count == Self.headSize + (varied ? fishCount : 0) + count * (Self.frameSize + 2 * Self.baitSize + fishCount * Self.fishSize)
        else { return nil }
        shape = Shape(foot: Double(u16()) * 1e-4, body: Double(u16()) * 1e-4, mark: Double(u16()) * 1e-4, radius: Double(u8()) * 1e-4)
        let lengths = (0..<fishCount).map { _ in varied ? Double(u8()) * 2e-3 : Self.usualLength }
        var list: [Scene] = []
        for _ in 0..<count {
            var s = Scene(time: Double(u16()) / 1000, top: point(), bottom: point(), sinker: point(), marks: i16() / 100,
                          baits: [], fish: [])
            for _ in 0..<2 {
                s.baits.append(Bait(pos: point(), diameter: Double(u8()) * 1e-4, state: BaitState(rawValue: u8()) ?? .free))
            }
            for length in lengths {
                s.fish.append(Fish(mouth: point(), center: point(), gape: Double(u8()) * Self.unit, length: length))
            }
            list.append(s)
        }
        scenes = list
        awase = awaseTime == 0xFFFF ? nil : Double(awaseTime) / 1000
    }

    /// 時刻 t の様子。コマの間は位置を補間する（状態は前のコマのまま）
    func scene(at t: Double) -> Scene {
        let n = scenes.firstIndex { $0.time > t } ?? scenes.count
        guard n > 0 else { return scenes[0] }
        guard n < scenes.count else { return scenes[scenes.count - 1] }
        let a = scenes[n - 1], b = scenes[n]
        let u = (t - a.time) / max(b.time - a.time, 1e-6)
        func mix(_ p: CGPoint, _ q: CGPoint) -> CGPoint { CGPoint(x: p.x + (q.x - p.x) * u, y: p.y + (q.y - p.y) * u) }
        var s = a
        s.time = t
        s.top = mix(a.top, b.top)
        s.bottom = mix(a.bottom, b.bottom)
        s.sinker = mix(a.sinker, b.sinker)
        s.marks = a.marks + (b.marks - a.marks) * u
        for k in s.baits.indices { s.baits[k].pos = mix(a.baits[k].pos, b.baits[k].pos) }
        for k in s.fish.indices {
            s.fish[k].mouth = mix(a.fish[k].mouth, b.fish[k].mouth)
            s.fish[k].center = mix(a.fish[k].center, b.fish[k].center)
            s.fish[k].gape = a.fish[k].gape + (b.fish[k].gape - a.fish[k].gape) * u
        }
        return s
    }

    /// エサ（どちらか）が口の中にあった区間
    var inMouth: [ClosedRange<Double>] {
        var out: [ClosedRange<Double>] = []
        var start: Double?
        for s in scenes {
            let held = s.baits.contains { $0.state == .inMouth || $0.state == .hooked }
            if held, start == nil { start = s.time }
            if !held, let a = start {
                out.append(a...s.time)
                start = nil
            }
        }
        if let a = start { out.append(a...duration) }
        return out
    }
}

/// 分かれて届く振り返りをつなぐ。番号が変わったら、前の集めかけは捨てる
struct ReplayParts {
    private var number: UInt8 = 0
    private var parts: [Int: [UInt8]] = [:]

    mutating func add(_ b: [UInt8]) -> [UInt8]? {
        guard b.count > 3, b[1] < b[2] else { return nil }
        if b[0] != number {
            number = b[0]
            parts = [:]
        }
        parts[Int(b[1])] = Array(b[3...])
        guard parts.count == Int(b[2]) else { return nil }
        defer { parts = [:] }
        return (0..<Int(b[2])).flatMap { parts[$0] ?? [] }
    }
}
