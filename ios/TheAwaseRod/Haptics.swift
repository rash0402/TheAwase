// 振動。合わせた瞬間は短く 1 回、釣れたときは魚の引きのように 1 秒ほど。

import CoreHaptics
import UIKit

final class Haptics {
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
        }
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
