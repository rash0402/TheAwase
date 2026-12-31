// 端末の姿勢を読み、Bluetooth LE の周辺機器として Mac のゲームへ通知する。すべてメインスレッドで動く。

import CoreBluetooth
import CoreMotion
import Foundation

final class RodLink: NSObject, ObservableObject, CBPeripheralManagerDelegate {
    @Published private(set) var message = "Bluetooth を準備しています"
    @Published private(set) var connected = false

    let haptics = Haptics()

    private let motion = CMMotionManager()
    private var manager: CBPeripheralManager?
    private var motionCharacteristic: CBMutableCharacteristic?
    private var central: CBCentral?
    private var pending: [Wire.Sample] = []
    private var session: UInt16 = 0
    private var startTime: TimeInterval = 0
    private var echo: UInt8 = 0
    private var commandID: UInt16 = 0
    private var command = Wire.Command.none
    private let waiting = "Mac のゲームを待っています。\nMac で B キーを押してください"

    func start() {
        haptics.start()
        if manager == nil {
            manager = CBPeripheralManager(delegate: self, queue: nil)
        }
    }

    func send(_ c: Wire.Command) {
        guard connected else { return }
        commandID &+= 1
        command = c  // 以後のすべての通知に載るので、1 件落ちても届く
    }

    // MARK: 姿勢

    private func startMotion() {
        guard motion.isDeviceMotionAvailable else {
            message = "この端末では姿勢を読めません"
            return
        }
        motion.deviceMotionUpdateInterval = 0.01
        // 磁気は使わない（Mac やスピーカーの近くで方位が乱れるため）。方位のゆっくりしたずれは、
        // 竿が竿掛けにある間に Mac 側（PhoneRod）が吸収する
        motion.startDeviceMotionUpdates(using: .xArbitraryZVertical, to: .main) { [weak self] m, _ in
            if let self, let m { self.add(m) }
        }
    }

    private func add(_ m: CMDeviceMotion) {
        guard central != nil else { return }
        if startTime == 0 { startTime = m.timestamp }
        // CMRotationMatrix は「基準の座標 → 端末の座標」なので、端末の y 軸（長辺）を基準の座標で表すと 2 行目
        let r = m.attitude.rotationMatrix
        let ticks = UInt32(max(0, (m.timestamp - startTime) * 10_000))
        pending.append(Wire.Sample(time: ticks, x: r.m21, y: r.m22, z: r.m23))
        if pending.count > 60 { pending.removeFirst(pending.count - 60) }
        flush()
    }

    /// たまっている標本を送る。送信の待ち行列が一杯なら残しておき、空いたとき（isReady）にまとめて送る
    private func flush() {
        guard let manager, let central, let characteristic = motionCharacteristic else { return }
        let room = max((central.maximumUpdateValueLength - Wire.headSize) / Wire.sampleSize, 1)
        while !pending.isEmpty {
            let part = pending.prefix(min(room, 20))
            let data = Wire.packet(echo: echo, session: session, commandID: commandID, command: command, samples: part)
            guard manager.updateValue(data, for: characteristic, onSubscribedCentrals: [central]) else { return }
            pending.removeFirst(part.count)
        }
    }

    // MARK: Bluetooth

    func peripheralManagerDidUpdateState(_ peripheral: CBPeripheralManager) {
        disconnected()
        switch peripheral.state {
        case .poweredOn:
            let m = CBMutableCharacteristic(type: Wire.motion, properties: .notify, value: nil, permissions: .readable)
            let c = CBMutableCharacteristic(type: Wire.control, properties: .writeWithoutResponse, value: nil, permissions: .writeable)
            let service = CBMutableService(type: Wire.service, primary: true)
            service.characteristics = [m, c]
            motionCharacteristic = m
            peripheral.removeAllServices()
            peripheral.add(service)
        case .unauthorized:
            message = "Bluetooth が許可されていません。\n設定 → アプリ → TheAwase 竿 で\nBluetooth を入れてください"
        case .poweredOff:
            message = "Bluetooth が切れています。\nコントロールセンターで入れてください"
        case .unsupported:
            message = "この端末では使えません"
        default:
            message = "Bluetooth を準備しています"
        }
    }

    func peripheralManager(_ peripheral: CBPeripheralManager, didAdd service: CBService, error: Error?) {
        if let error {
            message = "Bluetooth を始められません:\n\(error.localizedDescription)"
            return
        }
        advertise()
    }

    private func advertise() {
        guard let manager, manager.state == .poweredOn, !manager.isAdvertising else { return }
        manager.startAdvertising([CBAdvertisementDataServiceUUIDsKey: [Wire.service],
                                  CBAdvertisementDataLocalNameKey: "TheAwase"])
        message = waiting
    }

    func peripheralManagerDidStartAdvertising(_ peripheral: CBPeripheralManager, error: Error?) {
        if let error { message = "Mac から見えるようにできません:\n\(error.localizedDescription)" }
    }

    func peripheralManager(_ peripheral: CBPeripheralManager, central: CBCentral,
                           didSubscribeTo characteristic: CBCharacteristic) {
        guard self.central == nil else { return }  // 先につながった Mac を優先する
        self.central = central
        session = UInt16.random(in: 1...UInt16.max)  // Mac 側は番号が変わると、前の接続の続きとみなさない
        startTime = 0
        echo = 0
        commandID = 0
        command = .none
        pending.removeAll()
        peripheral.stopAdvertising()
        peripheral.setDesiredConnectionLatency(.low, for: central)
        connected = true
        message = "Mac とつながりました"
        startMotion()
    }

    func peripheralManager(_ peripheral: CBPeripheralManager, central: CBCentral,
                           didUnsubscribeFrom characteristic: CBCharacteristic) {
        guard central.identifier == self.central?.identifier else { return }
        disconnected()
        advertise()
    }

    private func disconnected() {
        central = nil
        connected = false
        pending.removeAll()
        motion.stopDeviceMotionUpdates()
    }

    func peripheralManagerIsReady(toUpdateSubscribers peripheral: CBPeripheralManager) {
        flush()
    }

    func peripheralManager(_ peripheral: CBPeripheralManager, didReceiveWrite requests: [CBATTRequest]) {
        for request in requests {
            guard request.central.identifier == central?.identifier,
                  let value = request.value, let first = value.first else { continue }
            let body = value.dropFirst()
            switch Wire.Message(rawValue: first) {
            case .status:
                let text = String(decoding: body, as: UTF8.self)
                if !text.isEmpty && text != message { message = text }
            case .haptic:
                if let code = body.first, let kind = Wire.Haptic(rawValue: code) { haptics.play(kind) }
            case .ping:
                echo = body.first ?? 0
            case nil:
                break
            }
        }
    }
}
