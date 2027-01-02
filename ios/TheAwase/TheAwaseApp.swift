// iPhone 1 台で遊ぶ TheAwase。

import SwiftUI
import UIKit

@main
struct TheAwaseApp: App {
    var body: some Scene {
        WindowGroup { GameView() }
    }
}

struct GameView: View {
    @StateObject private var game = Game()
    @AppStorage("input") private var input = RodInputKind.tilt
    @AppStorage("haptics") private var hapticsOn = true
    @Environment(\.scenePhase) private var scenePhase

    var body: some View {
        GameScreen(state: game.state, input: $input, hapticsOn: $hapticsOn, actions: GameActions(
            recast: { game.recast() },
            rearm: { game.rearm() },
            touch: { game.touch($0) },
            set: { game.set($0, $1) },
            tryHaptic: { game.haptics.play($0) }
        )) {
            Stage(clock: game.clock)
        }
        .preferredColorScheme(.dark)
        .statusBarHidden()
        .persistentSystemOverlays(.hidden)
        .defersSystemGestures(on: .all)
        .onChange(of: hapticsOn, initial: true) { _, on in game.haptics.enabled = on }
        .onChange(of: input) { _, now in game.use(now) }
        .onChange(of: scenePhase, initial: true) { _, phase in
            UIApplication.shared.isIdleTimerDisabled = phase == .active  // 触れずに待つので、自動ロックを止める
            if phase == .active { game.start(input: input) } else { game.pause() }
        }
    }
}
