// Mac との間でやりとりする内容。src/theawase/game/phone_ble.py と同じ値にする
// （一致は tests/test_phone_ble.py が検査する）。数値はリトルエンディアン。

import CoreBluetooth
import Foundation

enum Wire {
    static let service = CBUUID(string: "7A5E0001-3C1B-4E5D-9B7F-6D1C0A52E9F4")
    static let motion = CBUUID(string: "7A5E0002-3C1B-4E5D-9B7F-6D1C0A52E9F4")
    static let control = CBUUID(string: "7A5E0003-3C1B-4E5D-9B7F-6D1C0A52E9F4")
    static let replay = CBUUID(string: "7A5E0004-3C1B-4E5D-9B7F-6D1C0A52E9F4")  // 振り返り: 番号, 何番目, 全部でいくつ, 中身
    static let version: UInt8 = 2
    static let headSize = 8
    static let sampleSize = 10

    /// iPhone → Mac: ボタンの操作
    enum Command: UInt8 {
        case none = 0
        case recast = 1
        case rearm = 2
    }

    /// Mac → iPhone: 先頭の 1 バイトが種類
    enum Message: UInt8 {
        case state = 1  // 段階, 結果, 釣果 (2), 合わせの回数 (2), 文
        case haptic = 2
        case ping = 3
    }

    enum Haptic: UInt8 {
        case strike = 1
        case catched = 2
        case slip = 3  // すっぽ抜け・浅掛かり
        case snap = 4  // 糸切れ
        case heavy = 5  // スレ・向こう合わせ
        case armed = 6  // 構えが決まった
    }

    struct Sample {
        var time: UInt32  // つながってからの時刻 [0.1 ms]
        var x: Double  // 端末の長辺（上端の向き）の単位ベクトル。z が鉛直上向き、x・y は水平
        var y: Double
        var z: Double
    }

    static func packet(echo: UInt8, session: UInt16, commandID: UInt16, command: Command, samples: ArraySlice<Sample>) -> Data {
        var data = Data(capacity: headSize + samples.count * sampleSize)
        data.append(version)
        data.append(echo)
        append(session, to: &data)
        append(commandID, to: &data)
        data.append(command.rawValue)
        data.append(UInt8(samples.count))
        for s in samples {
            append(s.time, to: &data)
            for v in [s.x, s.y, s.z] {
                append(Int16((min(max(v, -1), 1) * 32767).rounded()), to: &data)
            }
        }
        return data
    }

    private static func append<T: FixedWidthInteger>(_ value: T, to data: inout Data) {
        withUnsafeBytes(of: value.littleEndian) { data.append(contentsOf: $0) }
    }
}
