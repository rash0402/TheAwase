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
    @AppStorage("haptics") private var hapticsOn = true
    @Environment(\.scenePhase) private var scenePhase

    var body: some View {
        RodScreen(state: link.state, hapticsOn: $hapticsOn, actions: RodActions(
            recast: { link.send(.recast) },
            rearm: { link.send(.rearm) },
            tryHaptic: { link.haptics.play($0) },
            openSettings: {
                if let url = URL(string: UIApplication.openSettingsURLString) { UIApplication.shared.open(url) }
            }))
            .background(Ink.deep.ignoresSafeArea())
            .preferredColorScheme(.dark)
            .statusBarHidden()
            .persistentSystemOverlays(.hidden)
            .defersSystemGestures(on: .all)  // 握った手が画面の端に触れても、ホームや通知へ移らないように
            .onChange(of: hapticsOn, initial: true) { _, on in link.haptics.enabled = on }
            .onChange(of: scenePhase, initial: true) { _, phase in
                // 遊んでいる間に画面が消えると姿勢が止まるので、表示中は自動ロックしない
                UIApplication.shared.isIdleTimerDisabled = phase == .active
                if phase == .active { link.start() }
            }
    }
}
