// 振り返りの画面。ウキと水中の絵（FloatCanvas・WaterCanvas）は Replay.Scene だけから描き、再生や通信のことは知らない。
//
// 考え方: ウキの動きと水中の出来事を、同じ時刻で上下に並べる。下のグラフはトップの目盛りの動きで、
// 指でなぞると時刻が動く。色だけに頼らず、「口の中」「合わせ」は文字でも示す。

import SwiftUI

struct ReplayPlayer: View {
    let replay: Replay
    @State private var time: Double  // 止まっているときの時刻、または再生を始めた時刻 [s]
    @State private var playing: Bool
    @State private var started = Date()
    @State private var speed = 0.5

    init(replay: Replay, stopAt: Double? = nil) {
        self.replay = replay
        _time = State(initialValue: stopAt ?? 0)
        _playing = State(initialValue: stopAt == nil)
    }

    var body: some View {
        TimelineView(.animation(paused: !playing)) { context in
            let t = position(at: context.date)
            let scene = replay.scene(at: t)
            VStack(spacing: 10) {
                FloatCanvas(scene: scene, shape: replay.shape, home: replay.scenes[0].top)
                    .overlay(alignment: .topLeading) { Tag(String(format: "トップ %.1f 目盛り", scene.marks)) }
                    .overlay(alignment: .topTrailing) { Tag(clock(t)) }
                    .clipShape(RoundedRectangle(cornerRadius: 14))
                WaterCanvas(scene: scene, home: replay.scenes[0].baits[1].pos)
                    .overlay(alignment: .topLeading) { Tag("水中（横から。左が竿、右が沖）") }
                    .clipShape(RoundedRectangle(cornerRadius: 14))
                    .frame(height: 200)
                Trace(replay: replay, time: t) { seek($0) }
                    .frame(height: 104)
                HStack(spacing: 10) {
                    key(playing ? "止める" : "再生") { toggle(at: t) }
                    key(speed == 1 ? "等速" : speed == 0.5 ? "1/2 の速さ" : "1/4 の速さ") {
                        time = t
                        started = Date()
                        speed = speed == 1 ? 0.5 : speed == 0.5 ? 0.25 : 1
                    }
                }
            }
        }
    }

    /// 終わりまで行ったら、少し止めてから最初へ戻る
    private func position(at now: Date) -> Double {
        guard playing else { return time }
        let run = time + max(now.timeIntervalSince(started), 0) * speed
        let t = run.truncatingRemainder(dividingBy: replay.duration + 1.0 * speed)
        return min(t, replay.duration)
    }

    private func toggle(at t: Double) {
        time = !playing && t >= replay.duration ? 0 : t
        started = Date()
        playing.toggle()
    }

    private func seek(_ t: Double) {
        playing = false
        time = min(max(t, 0), replay.duration)
    }

    private func clock(_ t: Double) -> String {
        guard let a = replay.awase else { return String(format: "%.2f 秒", t) }
        return t < a ? String(format: "合わせまで %.2f 秒", a - t) : String(format: "合わせから %.2f 秒", t - a)
    }

    private func key(_ title: String, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Text(title)
                .font(Ink.text(.subheadline).weight(.medium))
                .frame(maxWidth: .infinity, minHeight: 44)
                .background(Ink.paper.opacity(0.12), in: RoundedRectangle(cornerRadius: 12))
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
    }
}

private struct Tag: View {
    let text: String
    init(_ text: String) { self.text = text }

    var body: some View {
        Text(text)
            .font(Ink.text(.caption).monospacedDigit())
            .padding(.horizontal, 8)
            .padding(.vertical, 4)
            .background(Ink.deep.opacity(0.7), in: Capsule())
            .padding(8)
    }
}

/// 物理の座標 [m] を画面の点へ
private struct Lens {
    let size: CGSize
    let scale: CGFloat
    var center: CGPoint  // 画面の中央に来る位置 [m]

    func callAsFunction(_ p: CGPoint) -> CGPoint {
        CGPoint(x: size.width / 2 + (p.x - center.x) * scale, y: size.height / 2 - (p.y - center.y) * scale)
    }
}

/// p が中央から room より離れたときだけ、離れた分を追う
private func follow(_ home: CGFloat, _ p: CGFloat, room: CGFloat) -> CGFloat {
    home + max(p - home - room, 0) + min(p - home + room, 0)
}

/// 水面のウキ
struct FloatCanvas: View {
    let scene: Replay.Scene
    let shape: Replay.Shape
    let home: CGPoint  // 最初のウキの位置

    private static let bands = [Color(red: 0.92, green: 0.20, blue: 0.14), Color(red: 0.98, green: 0.78, blue: 0.10),
                                Color(red: 0.16, green: 0.74, blue: 0.30)]

    var body: some View {
        Canvas { c, size in
            // 高さに 20 cm を入れ、水面はふだん下から 1/4。合わせでウキが引き込まれたら、水面を上げながら引いて、
            // 水面とウキの両方を枠に残す
            let sunk = max(-scene.top.y, 0)
            let surface = 0.75 - 0.60 * min(sunk / 0.15, 1)  // 水面の高さ（枠の上からの割合）
            let height = max(0.20, (sunk + 0.05) / (1 - surface), (scene.top.y + 0.01) / surface)
            let scale = size.height / height
            let lens = Lens(size: size, scale: scale, center: CGPoint(
                x: follow(home.x, scene.top.x, room: size.width / scale * 0.38), y: (surface - 0.5) * height))
            let all = CGRect(origin: .zero, size: size)
            let line = lens(.zero).y
            c.fill(Path(all), with: .linearGradient(
                Gradient(colors: [Color(red: 0.17, green: 0.30, blue: 0.28), Color(red: 0.34, green: 0.47, blue: 0.42)]),
                startPoint: .zero, endPoint: CGPoint(x: 0, y: max(line, 1))))
            draw(&c, lens)
            // 水はウキの上から重ねるので、沈んだ所は水の色にかすむ
            c.fill(Path(CGRect(x: 0, y: line, width: size.width, height: max(size.height - line, 0))), with: .linearGradient(
                Gradient(colors: [Color(red: 0.08, green: 0.20, blue: 0.18).opacity(0.45), Ink.deep.opacity(0.80)]),
                startPoint: CGPoint(x: 0, y: line), endPoint: CGPoint(x: 0, y: line + 0.35 * scale)))
            c.fill(Path(CGRect(x: 0, y: line - 0.75, width: size.width, height: 1.5)), with: .color(Ink.paper.opacity(0.55)))
        }
        .accessibilityLabel(String(format: "ウキのトップは %.1f 目盛り", scene.marks))
    }

    private func draw(_ c: inout GraphicsContext, _ lens: Lens) {
        let total = hypot(scene.top.x - scene.bottom.x, scene.top.y - scene.bottom.y)
        guard total > 0 else { return }
        func at(_ s: CGFloat) -> CGPoint {
            lens(CGPoint(x: scene.bottom.x + (scene.top.x - scene.bottom.x) * s / total,
                         y: scene.bottom.y + (scene.top.y - scene.bottom.y) * s / total))
        }
        func stroke(_ a: CGFloat, _ b: CGFloat, _ color: Color, _ width: CGFloat) {
            var p = Path()
            p.move(to: at(a))
            p.addLine(to: at(b))
            c.stroke(p, with: .color(color), lineWidth: width)
        }
        let bodyTop = shape.foot + shape.body
        stroke(0, shape.foot, Color(white: 0.3), 1.5)
        // 胴: 両端が細い紡錘形
        let steps = 12
        for k in 0..<steps {
            let u = (CGFloat(k) + 0.5) / CGFloat(steps)
            stroke(shape.foot + shape.body * CGFloat(k) / CGFloat(steps), shape.foot + shape.body * CGFloat(k + 1) / CGFloat(steps),
                   Color(red: 0.47, green: 0.16, blue: 0.10), max(2 * shape.radius * lens.scale * min(1, 3 * min(u, 1 - u)), 2))
        }
        // トップ: 1 目盛りごとの塗り分け。実物は 1 mm 未満なので、読めるように少し太く描く
        let count = Int(((total - bodyTop) / shape.mark).rounded())
        for k in 0..<max(count, 0) {
            let color = k >= count - 1 ? Color(white: 0.95) : Self.bands[k % 3]
            stroke(bodyTop + shape.mark * CGFloat(k), min(bodyTop + shape.mark * CGFloat(k + 1), total), color, 4)
            if k > 0 { stroke(bodyTop + shape.mark * CGFloat(k), bodyTop + shape.mark * CGFloat(k) + 0.0006, .black, 4) }
        }
    }
}

/// 水中のエサと魚。ハリが口の中にあるときは、魚の上に透かして示す
struct WaterCanvas: View {
    let scene: Replay.Scene
    let home: CGPoint  // 最初の下バリの位置

    /// 絵の読み込み方。アプリは画像カタログから、Mac で画面を画像にする道具はファイルから
    static var picture: (String) -> Image = { Image($0) }
    private static let length: CGFloat = 0.35  // 魚の全長 [m]（core/params.py の fish.length）

    var body: some View {
        Canvas { c, size in
            let bait = scene.baits[1].pos
            let lens = Lens(size: size, scale: size.width / 0.62, center: CGPoint(
                x: follow(home.x + 0.06, bait.x, room: 0.20), y: follow(home.y + 0.03, bait.y, room: 0.10)))
            c.fill(Path(CGRect(origin: .zero, size: size)), with: .linearGradient(
                Gradient(colors: [Color(red: 0.13, green: 0.29, blue: 0.25), Color(red: 0.04, green: 0.12, blue: 0.11)]),
                startPoint: .zero, endPoint: CGPoint(x: 0, y: size.height)))
            for f in scene.fish { draw(f, c, lens) }
            for (k, b) in scene.baits.enumerated() {
                let p = lens(b.pos)
                if b.state != .detached {
                    var line = Path()
                    line.move(to: lens(scene.sinker))
                    line.addLine(to: p)
                    c.stroke(line, with: .color(Ink.paper.opacity(0.55)), lineWidth: 1)
                }
                let held = b.state == .inMouth || b.state == .hooked
                let r = max(b.diameter / 2 * lens.scale, 0)
                if r > 0 {
                    c.fill(Path(ellipseIn: CGRect(x: p.x - r, y: p.y - r, width: 2 * r, height: 2 * r)),
                           with: .color(k == 0 ? Color(red: 0.90, green: 0.84, blue: 0.66) : Color(red: 0.96, green: 0.94, blue: 0.86)))
                }
                var hook = Path()
                hook.move(to: CGPoint(x: p.x + 2, y: p.y - 4))
                hook.addLine(to: CGPoint(x: p.x + 2, y: p.y + 2))
                hook.addArc(center: CGPoint(x: p.x - 0.5, y: p.y + 2), radius: 2.5, startAngle: .zero, endAngle: .degrees(200), clockwise: false)
                c.stroke(hook, with: .color(held ? Ink.gold : Color(white: 0.75)), lineWidth: 1.5)
                if held || b.state == .foul {
                    c.stroke(Path(ellipseIn: CGRect(x: p.x - 10, y: p.y - 10, width: 20, height: 20)),
                             with: .color(Ink.gold), lineWidth: 1.5)
                }
            }
        }
        .accessibilityLabel(scene.baits.contains { $0.state == .inMouth || $0.state == .hooked } ? "エサは口の中" : "エサは口の外")
    }

    private func draw(_ f: Replay.Fish, _ context: GraphicsContext, _ lens: Lens) {
        var c = context
        let half = Self.length / 2
        let dx = f.center.x - f.mouth.x, dy = f.center.y - f.mouth.y
        // 魚が奥や手前を向くと横の長さは縮むが、頭の上げ下げは縮まない
        let pitch = asin(min(max(dy / half, -1), 1))
        let width = min(max(abs(dx) / (half * max(cos(pitch), 0.2)), 0.35), 1)
        let p = lens(f.mouth)
        c.translateBy(x: p.x, y: p.y)
        if dx < 0 { c.scaleBy(x: -1, y: 1) }
        c.rotate(by: .radians(-pitch))
        let w = Self.length * lens.scale
        // 絵の寸法と口先の高さ（assets/fish/hera_sprites.json。幅に対する比）
        for (name, height, nose, alpha) in [("hera_side", 518.0 / 900, 276.5 / 900, 1.0),
                                            ("hera_suck", 526.0 / 900, 279.5 / 900, min(max((f.gape - 0.005) / 0.008, 0), 1))]
        where alpha > 0 {
            c.opacity = alpha
            c.draw(Self.picture(name), in: CGRect(x: 0, y: -nose * w, width: w * width, height: height * w))
        }
    }
}

/// トップの目盛りの動き。指でなぞると、その時刻を見られる
private struct Trace: View {
    let replay: Replay
    let time: Double
    let seek: (Double) -> Void
    private static let inset: CGFloat = 6  // 端でもつまみが欠けない余白

    var body: some View {
        GeometryReader { g in
            Canvas { c, size in
                let x = { (t: Double) in Self.inset + CGFloat(t / replay.duration) * (size.width - 2 * Self.inset) }
                // 上に「口の中」「合わせ」の文字の行を取り、その下に線を描く
                let box = CGRect(x: 0, y: 34, width: size.width, height: size.height - 40)
                for r in replay.inMouth {
                    let a = x(r.lowerBound), b = max(x(r.upperBound), x(r.lowerBound) + 2)
                    c.fill(Path(CGRect(x: a, y: 16, width: b - a, height: size.height - 16)), with: .color(Ink.gold.opacity(0.22)))
                    label("口の中", at: (a + b) / 2, y: 8, Ink.gold, &c, size)
                }
                // 合わせた後の跳ね上がりではなく、合わせる前の動きに縦を合わせる
                let before = replay.scenes.filter { $0.time <= replay.awase ?? replay.duration }.map(\.marks)
                let low = (before.min() ?? 0) - 0.5, high = (before.max() ?? 1) + 0.5
                let y = { (m: Double) in box.maxY - CGFloat((min(max(m, low), high) - low) / (high - low)) * box.height }
                var line = Path()
                for (i, s) in replay.scenes.enumerated() {
                    let p = CGPoint(x: x(s.time), y: y(s.marks))
                    if i == 0 { line.move(to: p) } else { line.addLine(to: p) }
                }
                c.stroke(line, with: .color(Ink.paper), style: StrokeStyle(lineWidth: 2, lineJoin: .round))
                if let a = replay.awase {
                    c.fill(Path(CGRect(x: x(a) - 1, y: 32, width: 2, height: size.height - 32)), with: .color(Color(red: 1, green: 0.45, blue: 0.35)))
                    label("合わせ", at: x(a), y: 24, Color(red: 1, green: 0.55, blue: 0.45), &c, size)
                }
                c.fill(Path(CGRect(x: x(time) - 0.75, y: 34, width: 1.5, height: size.height - 34)), with: .color(.white))
                c.fill(Path(ellipseIn: CGRect(x: x(time) - 5, y: size.height - 10, width: 10, height: 10)), with: .color(.white))
            }
            .contentShape(Rectangle())
            .gesture(DragGesture(minimumDistance: 0).onChanged { 
                seek(Double(($0.location.x - Self.inset) / (g.size.width - 2 * Self.inset)) * replay.duration)
             })
        }
        .accessibilityElement()
        .accessibilityLabel("時刻")
        .accessibilityValue(String(format: "%.1f 秒", time))
        .accessibilityAdjustableAction { seek(time + ($0 == .increment ? 0.1 : -0.1)) }
    }

    private func label(_ s: String, at x: CGFloat, y: CGFloat, _ color: Color, _ c: inout GraphicsContext, _ size: CGSize) {
        let t = c.resolve(Text(s).font(Ink.text(.caption2).weight(.medium)).foregroundStyle(color))
        let w = t.measure(in: size).width / 2
        c.draw(t, at: CGPoint(x: min(max(x, w), size.width - w), y: y))
    }
}
