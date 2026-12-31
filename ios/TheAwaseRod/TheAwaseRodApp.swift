// iPhone を TheAwase（Mac のゲーム）の竿にするアプリ。

import SwiftUI
import UIKit

@main
struct TheAwaseRodApp: App {
    var body: some Scene {
        WindowGroup { RodView() }
    }
}

struct RodView: View {
    @StateObject private var link = RodLink()
    @Environment(\.scenePhase) private var scenePhase

    private let ink = Color(red: 0.91, green: 0.93, blue: 0.90)
    private let gold = Color(red: 0.94, green: 0.84, blue: 0.59)

    var body: some View {
        VStack(spacing: 14) {
            Text("↑ こちらを画面の方へ向け、竿のように持つ")
                .font(.subheadline)
                .foregroundStyle(gold)
            Spacer()
            Text(link.message)
                .font(.title3)
                .multilineTextAlignment(.center)
            Spacer()
            if link.connected {
                HoldButton(title: "長押し: この高さで構え直す", height: 60) { link.send(.rearm) }
                HoldButton(title: "長押し: 回収して打ち返す", height: 92) { link.send(.recast) }
            } else {
                HStack(spacing: 14) {
                    TestButton(title: "合わせの振動を試す") { link.haptics.play(.strike) }
                    TestButton(title: "釣れた振動を試す") { link.haptics.play(.catched) }
                }
            }
        }
        .padding(20)
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .foregroundStyle(ink)
        .background(Color(red: 0.06, green: 0.13, blue: 0.12).ignoresSafeArea())
        .statusBarHidden()
        .persistentSystemOverlays(.hidden)
        .onChange(of: scenePhase, initial: true) { _, phase in
            // 遊んでいる間に画面が消えると姿勢が止まるので、表示中は自動ロックしない
            UIApplication.shared.isIdleTimerDisabled = phase == .active
            if phase == .active { link.start() }
        }
    }
}

/// 振っている間に指が触れても働かないよう、0.4 秒の長押しだけを受け付けるボタン
struct HoldButton: View {
    let title: String
    let height: CGFloat
    let action: () -> Void
    @State private var pressing = false

    var body: some View {
        Text(title)
            .frame(maxWidth: .infinity, minHeight: height)
            .background(alignment: .leading) {
                GeometryReader { g in
                    Color.yellow.opacity(0.3)
                        .frame(width: pressing ? g.size.width : 0)
                        .animation(pressing ? .linear(duration: 0.4) : nil, value: pressing)
                }
            }
            .background(Color(red: 0.11, green: 0.20, blue: 0.20))
            .clipShape(RoundedRectangle(cornerRadius: 14))
            .contentShape(Rectangle())
            .onLongPressGesture(minimumDuration: 0.4, maximumDistance: 40, perform: action) { pressing = $0 }
            .accessibilityAddTraits(.isButton)
    }
}

struct TestButton: View {
    let title: String
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            Text(title)
                .font(.subheadline)
                .frame(maxWidth: .infinity, minHeight: 52)
                .background(Color(red: 0.11, green: 0.20, blue: 0.20))
                .clipShape(RoundedRectangle(cornerRadius: 14))
        }
    }
}
