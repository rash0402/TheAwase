// アプリと同じ画面のコード（Screens.swift）を Mac 上で画像にする。iPhone もシミュレータも要らない。
//
//     cd ios && swiftc -parse-as-library TheAwaseRod/{Screens,Wire,Replay,ReplayView}.swift tools/render_screens.swift -o /tmp/render_screens
//     /tmp/render_screens ../docs/screenshots/ios

import AppKit
import SwiftUI

@main
struct Render {
    @MainActor static func main() throws {
        let out = URL(fileURLWithPath: CommandLine.arguments.dropFirst().first ?? ".", isDirectory: true)
        try FileManager.default.createDirectory(at: out, withIntermediateDirectories: true)
        func on(_ phase: RodPhase, _ outcome: RodOutcome = .none, _ text: String = "", tilt: Double = 0) -> RodState {
            RodState(link: .connected, phase: phase, outcome: outcome, hits: 3, strikes: 5, text: text, elevation: tilt)
        }
        // 実際の 1 投（tools/make_replay_sample.py で作ったもの）。Python 側と形式が合わなければここで止まる
        let tools = URL(fileURLWithPath: "tools/replay_sample.bin")
        guard let replay = Replay([UInt8](try Data(contentsOf: tools))), let awase = replay.awase else {
            fatalError("振り返りの見本を読めません")
        }
        print("振り返り: \(replay.scenes.count) コマ、\(replay.duration) 秒、合わせ \(awase) 秒、口の中 \(replay.inMouth)")
        WaterCanvas.picture = { Image(nsImage: NSImage(contentsOfFile: "TheAwaseRod/Assets.xcassets/\($0).imageset/\($0).png")!) }
        var reviewed = on(.result, .hooked, "口掛かり！\n成功")
        reviewed.replay = replay

        let screens: [(String, RodState)] = [
            ("1_waiting", RodState(link: .waiting)),
            ("2_arming", on(.arming, .none, "そのまま止めると構えます", tilt: 0.25)),
            ("3_fishing", on(.fishing)),
            ("4_awase", on(.awase)),
            ("5_hooked", reviewed),
            ("6_miss", on(.result, .miss, "空振り\n口の中にハリがなかった")),
            ("7_lost", RodState(link: .lost)),
            ("8_replay", reviewed),
            ("9_replay_struck", reviewed),
        ]
        for (name, state) in screens {
            let view = RodScreen(state: state, hapticsOn: .constant(true), reviewing: name.contains("replay"),
                                 reviewAt: name.hasSuffix("struck") ? replay.duration : awase - 0.05)
                .frame(width: 402, height: 780)
                .background(Ink.deep)
                .environment(\.colorScheme, .dark)
            let renderer = ImageRenderer(content: view)
            renderer.scale = 2
            guard let image = renderer.cgImage,
                  let png = NSBitmapImageRep(cgImage: image).representation(using: .png, properties: [:]) else {
                fatalError("描けません: \(name)")
            }
            try png.write(to: out.appendingPathComponent("\(name).png"))
        }
    }
}
