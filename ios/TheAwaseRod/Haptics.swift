// 振動。画面を見ずに区別できるよう、強さの差ではなくリズムを変える（拍の違いは振動の中で最も聞き分けやすい:
// Brown, Brewster & Purchase 2006）。空振りは何も返さない。竿が軽いまま、が空振りの手応えなので。
// 合わせ・釣れたの 2 つは実機で確かめてもらった形なので、変えるときは本人に確かめる。

import CoreHaptics
import UIKit

final class Haptics {
    var enabled = true

    private var engine: CHHapticEngine?
    private let impact = UIImpactFeedbackGenerator(style: .heavy)
    private let notice = UINotificationFeedbackGenerator()

    /// アプリが画面に出るたびに呼ぶ。鳴らすときの遅れを減らすため、先に動かしておく
    func start() {
        guard CHHapticEngine.capabilitiesForHardware().supportsHaptics else { return }
        if engine == nil {
            engine = try? CHHapticEngine()
            engine?.playsHapticsOnly = true
            engine?.isAutoShutdownEnabled = false
            engine?.resetHandler = { [weak self] in
                DispatchQueue.main.async { try? self?.engine?.start() }
            }
        }
        try? engine?.start()
    }

    func play(_ kind: Wire.Haptic) {
        guard enabled else { return }
        switch kind {
        case .strike:
            if !run([tap(at: 0, intensity: 1.0, sharpness: 0.7)]) { impact.impactOccurred() }
        case .catched:
            // 掛かった重みが乗り、そのあと 3 回引き込む
            let events = [
                tap(at: 0, intensity: 1.0, sharpness: 0.4),
                pull(at: 0.03, duration: 0.35, intensity: 0.9),
                pull(at: 0.48, duration: 0.18, intensity: 0.7),
                pull(at: 0.74, duration: 0.14, intensity: 0.8),
                pull(at: 0.96, duration: 0.22, intensity: 0.6),
            ]
            if !run(events) { notice.notificationOccurred(.success) }
        case .slip:
            // 乗りかけた重みが、ふっと消える
            if !run([pull(at: 0, duration: 0.13, intensity: 0.75)]) { impact.impactOccurred(intensity: 0.6) }
        case .snap:
            // 乾いた 2 連。糸が飛ぶ
            let events = [tap(at: 0, intensity: 1.0, sharpness: 1.0), tap(at: 0.07, intensity: 0.6, sharpness: 1.0)]
            if !run(events) { notice.notificationOccurred(.error) }
        case .heavy:
            // 口に掛かったときの頭を振る引きと違う、鈍く間のびした重さ
            let events = [pull(at: 0, duration: 0.3, intensity: 0.55), pull(at: 0.5, duration: 0.3, intensity: 0.55)]
            if !run(events) { notice.notificationOccurred(.warning) }
        case .armed:
            // 竿掛けに竿を預けた、小さなコトッ
            if !run([tap(at: 0, intensity: 0.45, sharpness: 0.3)]) { impact.impactOccurred(intensity: 0.4) }
        }
    }

    /// Mac との接続が途中で切れた（目はウキにあるので、手に知らせる）
    func lost() {
        if enabled { notice.notificationOccurred(.warning) }
    }

    private func tap(at time: TimeInterval, intensity: Float, sharpness: Float) -> CHHapticEvent {
        CHHapticEvent(eventType: .hapticTransient, parameters: [
            CHHapticEventParameter(parameterID: .hapticIntensity, value: intensity),
            CHHapticEventParameter(parameterID: .hapticSharpness, value: sharpness),
        ], relativeTime: time)
    }

    private func pull(at time: TimeInterval, duration: TimeInterval, intensity: Float) -> CHHapticEvent {
        CHHapticEvent(eventType: .hapticContinuous, parameters: [
            CHHapticEventParameter(parameterID: .hapticIntensity, value: intensity),
            CHHapticEventParameter(parameterID: .hapticSharpness, value: 0.2),
        ], relativeTime: time, duration: duration)
    }

    private func run(_ events: [CHHapticEvent]) -> Bool {
        guard let engine else { return false }
        do {
            try engine.start()  // 電話などで止められていたら動かし直す。動いていれば何も起きない
            let player = try engine.makePlayer(with: CHHapticPattern(events: events, parameters: []))
            try player.start(atTime: CHHapticTimeImmediate)
            return true
        } catch {
            return false
        }
    }
}
