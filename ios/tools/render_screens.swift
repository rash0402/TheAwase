// アプリと同じ画面のコード（Screens.swift）を Mac 上で画像にする。iPhone もシミュレータも要らない。
//
//     cd ios && swiftc -parse-as-library TheAwaseRod/Screens.swift TheAwaseRod/Wire.swift tools/render_screens.swift -o /tmp/render_screens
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
        let screens: [(String, RodState)] = [
            ("1_waiting", RodState(link: .waiting)),
            ("2_arming", on(.arming, .none, "そのまま止めると構えます", tilt: 0.25)),
            ("3_fishing", on(.fishing)),
            ("4_awase", on(.awase)),
            ("5_hooked", on(.result, .hooked, "口掛かり！\n成功")),
            ("6_miss", on(.result, .miss, "空振り\n口の中にハリがなかった")),
            ("7_lost", RodState(link: .lost)),
        ]
        for (name, state) in screens {
            let view = RodScreen(state: state, hapticsOn: .constant(true))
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
