// 水面のウキの画面。描き方の元は Mac 版の FloatView（src/theawase/game/render.py）で、太さや沈みを誇張しない。
//
// 待っている間に見せるのはウキだけ。魚・エサ・振動・光など、アタリを教えるものは何も出さない。

import SwiftUI

struct FloatShape {
    struct Segment {
        var length: Double
        var bottom: Double  // 半径 [m]
        var top: Double
        var isTop: Bool
    }

    var segments: [Segment] = []
    var mark = 0.01
}

/// ウキを追う視点。ずれが遊びを超えた分だけを、時間をかけて詰める（跳ねて見えないように）
struct StageCamera {
    var x: Double?
    var water = Stage.rest  // 水面の高さ（画面の上からの割合）
}

struct StageFrame {
    struct Ripple {
        var x: Double
        var start: Double
        var strength: Double
    }

    var float = FloatShape()
    var time = 0.0
    var top = CGPoint.zero  // [m]。y は水面から上向き
    var bottom = CGPoint.zero
    var cameraX = 0.0
    var water = Stage.rest
    var ripples: [Ripple] = []
    var settled = 0.0  // 結果が出た後、ウキの全体が収まる縮尺へ寄せる割合（0〜1）
    var landed: Double?  // 口掛かりからの時間 [s]
    var side = 1.0  // 魚を寄せる向き
    var fish = 0.35  // 釣れた魚の体長 [m]

    private var lastRipple = -1.0

    mutating func advance(_ v: TAView, dt: Double, camera: inout StageCamera, side yaw: Double) {
        if v.t < time {
            ripples = []
            lastRipple = -1
        } else if !v.landed, bottom.y < 0, v.top_y > 0, v.t - lastRipple > 0.12, v.t > time {
            let speed = abs(v.top_y - top.y) / (v.t - time)
            if speed > 0.012, time > 0 {
                ripples.append(Ripple(x: v.top_x, start: v.t, strength: min(speed / 0.08, 1)))
                lastRipple = v.t
            }
        }
        time = v.t
        ripples.removeAll { v.t - $0.start > 2 }
        top = CGPoint(x: v.top_x, y: v.top_y)
        bottom = CGPoint(x: v.bottom_x, y: v.bottom_y)
        if v.landed {
            if landed == nil {
                side = yaw < -0.05 ? -1 : 1
                for k in 0..<3 { ripples.append(Ripple(x: v.top_x, start: v.t + 0.12 * Double(k), strength: 1)) }
            }
            fish = v.fish_length
            landed = (landed ?? 0) + dt
            // 走るウキと、その後に浮く魚を真ん中で見せる
            let x = camera.x ?? v.top_x
            camera.x = x + (v.top_x - x) * (1 - exp(-dt / 0.2))
        } else {
            landed = nil
            var x = camera.x ?? v.top_x
            let off = v.top_x - x
            x += (off - min(max(off, -0.02), 0.02)) * (1 - exp(-dt / 0.5))
            camera.x = min(max(x, v.top_x - 0.04), v.top_x + 0.04)
        }
        // トップが高く出たら水面を下げ、沈んだら水面を上げて水中のウキを見せる。ふだんは動かさない
        var target = Stage.rest
        if v.top_y > 0.13 { target = min(Stage.rest + (v.top_y - 0.13) * 4.5, 0.80) }
        if v.top_y < 0 { target = max(Stage.rest + v.top_y * 3.0, 0.38) }
        // 結果の札は画面の下側に出るので、水際とウキ・魚をその上に置く
        if v.phase == TA_RESULT { target = min(target, Stage.rest) }
        if v.landed { target = Stage.landing }
        camera.water += (target - camera.water) * (1 - exp(-dt / (abs(target - Stage.rest) > 0.001 ? 0.08 : 0.4)))
        settled = v.phase == TA_RESULT ? settled + (1 - settled) * (1 - exp(-dt / 0.25)) : 0
        cameraX = camera.x ?? v.top_x
        water = camera.water
    }
}

struct Stage: View {
    static let rest = 0.60
    static let landing = 0.48  // 釣れた後の水面の高さ
    static let scale = 3600.0  // [pt/m]。1 目盛り（1 cm）が 36 pt
    @ObservedObject var clock: StageClock

    var body: some View {
        Canvas { c, size in StagePainter(frame: clock.frame, size: size).draw(&c) }
            .accessibilityLabel("水面のウキ")
    }
}

struct StagePainter {
    let frame: StageFrame
    let size: CGSize

    private static let bands = [Color(red: 0.92, green: 0.16, blue: 0.12), Color(red: 0.98, green: 0.78, blue: 0.08),
                                Color(red: 0.16, green: 0.78, blue: 0.27)]
    private static let tip = Color(red: 0.94, green: 0.94, blue: 0.92)
    private static let bodyColor = Color(red: 0.47, green: 0.16, blue: 0.10)
    private static let foot = Color(white: 0.24)

    private var line: CGFloat { size.height * frame.water }

    /// 合わせの間は実寸の比を変えない。結果の後だけ、立てた竿で高く出たウキが上の文字に掛からないように縮める
    private var scale: Double {
        let room = max(line - 130, 100), height = frame.top.y * Stage.scale
        guard frame.landed == nil, height > room else { return Stage.scale }
        return Stage.scale * (1 - frame.settled * (1 - room / height))
    }

    private func at(_ x: Double, _ y: Double) -> CGPoint {
        CGPoint(x: size.width / 2 + (x - frame.cameraX) * scale, y: line - y * scale)
    }

    func draw(_ c: inout GraphicsContext) {
        background(c)
        ripples(c)
        if let t = frame.landed {
            landing(c, t)
        } else {
            float(c, bottom: frame.bottom, top: frame.top)
        }
    }

    private func background(_ c: GraphicsContext) {
        c.fill(Path(CGRect(x: 0, y: 0, width: size.width, height: line)), with: .linearGradient(
            Gradient(colors: [Color(red: 0.11, green: 0.20, blue: 0.19), Color(red: 0.36, green: 0.48, blue: 0.43)]),
            startPoint: .zero, endPoint: CGPoint(x: 0, y: line)))
        c.fill(Path(CGRect(x: 0, y: line, width: size.width, height: size.height - line)), with: .linearGradient(
            Gradient(colors: [Color(red: 0.27, green: 0.39, blue: 0.35), Ink.deep]),
            startPoint: CGPoint(x: 0, y: line), endPoint: CGPoint(x: 0, y: size.height)))
        // 水面のきらめき（位置は固定）。手前ほど長く、間を空ける
        var u = 0.37
        for k in 0..<26 {
            u = (u * 7.13 + 0.291).truncatingRemainder(dividingBy: 1)
            let depth = pow(Double(k) / 26, 1.6)
            let w = 14 + 90 * depth
            let y = line + 4 + depth * (size.height - line)
            let x = u * (size.width + w) - w
            c.fill(Path(CGRect(x: x, y: y, width: w, height: 1)), with: .color(.white.opacity(0.07)))
        }
    }

    private func ripples(_ c: GraphicsContext) {
        for r in frame.ripples {
            let age = frame.time - r.start
            guard age > 0, age < 2 else { continue }
            let radius = (0.004 + 0.06 * age) * scale
            let p = at(r.x, 0)
            let box = CGRect(x: p.x - radius, y: p.y - radius * 0.16, width: 2 * radius, height: radius * 0.32)
            c.stroke(Path(ellipseIn: box), with: .color(Color(red: 0.85, green: 0.92, blue: 0.90).opacity(0.55 * r.strength * (1 - age / 2))),
                     lineWidth: 1)
        }
    }

    /// 形と色の変わる所で区切った、ウキの一部
    private struct Piece {
        var from: Double, to: Double  // 下端からの長さ [m]
        var r0: Double, r1: Double
        var color: Color
        var mark: Bool  // 下の縁が目盛りの線か
    }

    private var pieces: [Piece] {
        var out: [Piece] = []
        var s = 0.0, started = false
        for seg in frame.float.segments {
            defer { s += seg.length }
            guard seg.isTop else {
                out.append(Piece(from: s, to: s + seg.length, r0: seg.bottom, r1: seg.top,
                                 color: started ? Self.bodyColor : Self.foot, mark: false))
                started = true
                continue
            }
            let count = max(Int((seg.length / frame.float.mark).rounded()), 1)
            for k in 0..<count {
                let u0 = Double(k) / Double(count), u1 = Double(k + 1) / Double(count)
                out.append(Piece(from: s + seg.length * u0, to: s + seg.length * u1,
                                 r0: seg.bottom + (seg.top - seg.bottom) * u0, r1: seg.bottom + (seg.top - seg.bottom) * u1,
                                 color: k == count - 1 ? Self.tip : Self.bands[k % 3], mark: true))
            }
        }
        return out
    }

    private func float(_ c: GraphicsContext, bottom: CGPoint, top: CGPoint) {
        // 沖や手前へ傾いたウキは、奥行きの分だけ短く見える（ax, ay は長さ 1 とは限らない）
        let length = frame.float.segments.reduce(0) { $0 + $1.length }
        let seen = hypot(top.x - bottom.x, top.y - bottom.y)
        guard length > 0, seen > 0 else { return }
        let nx = -(top.y - bottom.y) / seen, ny = (top.x - bottom.x) / seen  // 太さの向き
        let ax = (top.x - bottom.x) / length, ay = (top.y - bottom.y) / length
        func point(_ s: Double, _ r: Double, _ flip: Double) -> CGPoint {
            at(bottom.x + ax * s + nx * r, (bottom.y + ay * s + ny * r) * flip)
        }
        func shape(_ p: Piece, _ a: Double, _ b: Double, wide: Double, flip: Double = 1) -> Path {
            let k = 1 / max(p.to - p.from, 1e-9)
            let r0 = (p.r0 + (p.r1 - p.r0) * (a - p.from) * k) * wide, r1 = (p.r0 + (p.r1 - p.r0) * (b - p.from) * k) * wide
            var path = Path()
            path.addLines([point(a, r0, flip), point(b, r1, flip), point(b, -r1, flip), point(a, -r0, flip)])
            path.closeSubpath()
            return path
        }
        // 水面を横切る所。これより下端の側が水中。合わせで先が足より深く引き込まれている間は、全体の高さで決める
        let cut = ay > 1e-6 ? -bottom.y / ay : (top.y + bottom.y < 0 ? length : 0)
        // 沈んだウキは水中にうっすら見える（深いほど薄い）。トップの先が水面を割ったら現れる
        let ghost = min(max((0.01 - top.y) / 0.01, 0), 1)
        if ghost > 0 {
            for p in pieces where p.from < cut {
                let b = min(p.to, cut), depth = -(bottom.y + ay * (p.from + b) / 2)
                let alpha = 0.9 * ghost * exp(-depth / 0.05)
                guard alpha > 0.02 else { continue }
                let path = shape(p, p.from, b, wide: 2.0)
                c.fill(path, with: .color(p.color.opacity(alpha * 0.6)))
                c.fill(path, with: .color(Color(red: 0.27, green: 0.43, blue: 0.41).opacity(alpha * 0.4)))
            }
        }
        for p in pieces where p.to > cut {  // 映り込み
            c.fill(shape(p, max(p.from, cut), p.to, wide: 1.2, flip: -0.8), with: .color(p.color.opacity(0.22)))
        }
        for p in pieces where p.to > cut {
            let a = max(p.from, cut)
            c.fill(shape(p, a, p.to, wide: 1), with: .color(p.color))
            if p.mark, a == p.from {
                var edge = Path()
                edge.move(to: point(a, p.r0 * 1.15, 1))
                edge.addLine(to: point(a, -p.r0 * 1.15, 1))
                c.stroke(edge, with: .color(.black.opacity(0.85)), lineWidth: 1.2)
            }
        }
        if cut > 0, cut < length {  // 水際
            let w = at(bottom.x + ax * cut, 0)
            c.stroke(Path(ellipseIn: CGRect(x: w.x - 8, y: w.y - 1.8, width: 16, height: 3.6)), with: .color(.white.opacity(0.55)), lineWidth: 1)
        }
    }

    /// 口掛かりの後。ウキが魚に引かれて水中を走り、やがて魚が水面に横たわる
    private func landing(_ c: GraphicsContext, _ t: Double) {
        let run = min(t / 1.1, 1)
        var under = c
        under.opacity = 1 - min(max((t - 0.9) / 0.4, 0), 1)
        // 水面のすぐ下を走らせる（深いと濁りで見えない）。左右は画面に収まる幅まで。
        // 引かれるのは足の側なので、トップは進む向きと逆へ傾く。始まりは合わせた時の姿勢からつなぐ
        let settle = min(t / 0.25, 1), turn = run * .pi * 1.5
        let dx = frame.top.x - frame.bottom.x, dy = frame.top.y - frame.bottom.y
        let lean = -frame.side * 0.45 * cos(turn) * settle, length = frame.float.segments.reduce(0) { $0 + $1.length }
        let top = CGPoint(x: frame.top.x + frame.side * 0.035 * sin(turn),
                          y: frame.top.y + (-0.006 - frame.top.y) * settle - 0.010 * sin(run * .pi))
        let ax = dx * (1 - settle) + length * sin(lean) * settle, ay = dy * (1 - settle) + length * cos(lean) * settle
        float(under, bottom: CGPoint(x: top.x - ax, y: top.y - ay), top: top)
        let up = min(max((t - 1.1) / 0.6, 0), 1), ease = 1 - pow(1 - up, 3)
        guard up > 0 else { return }
        var fish = c
        fish.opacity = ease
        let w = size.width * min(0.80 * frame.fish / 0.35, 1), h = w * 518 / 900
        fish.translateBy(x: size.width / 2 + frame.side * 14 * exp(-t), y: line + 12 + 70 * (1 - ease) + 3 * sin(t * 2.2))
        fish.scaleBy(x: -frame.side, y: 1)
        fish.rotate(by: .degrees(4 * sin(t * 1.7)))
        // 体の下側は水にかすむ。魚の絵の上だけに塗る
        fish.drawLayer { layer in
            let box = CGRect(x: -w / 2, y: -h / 2, width: w, height: h)
            layer.draw(Image("hera_side"), in: box)
            layer.blendMode = .sourceAtop
            let haze = Color(red: 0.16, green: 0.27, blue: 0.24)
            layer.fill(Path(box), with: .linearGradient(Gradient(colors: [haze.opacity(0), haze.opacity(0.75)]),
                                                       startPoint: CGPoint(x: 0, y: -h * 0.05), endPoint: CGPoint(x: 0, y: h * 0.45)))
        }
        for k in 0..<3 {
            let r = w * (0.52 + 0.12 * Double(k)) + 5 * sin(t * 2 + Double(k))
            c.stroke(Path(ellipseIn: CGRect(x: size.width / 2 - r, y: line + 16 - r * 0.2, width: 2 * r, height: r * 0.4)),
                     with: .color(.white.opacity(0.28 * ease / Double(k + 1))), lineWidth: 1)
        }
    }
}
