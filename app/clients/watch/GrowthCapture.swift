import SwiftUI
import CryptoKit
import Foundation

struct Note: Codable, Identifiable {
    let id: String
    let text: String
}

private struct Batch: Encodable {
    let schema = "gm.capture.v1"
    let device: String
    let items: [Note]
}
private struct Envelope: Encodable {
    let device: String
    let payload: String
    let signature: String
}
private struct Receipt: Decodable { let received: String }

private final class NoRedirect: NSObject, URLSessionTaskDelegate {
    func urlSession(_ session: URLSession, task: URLSessionTask,
                    willPerformHTTPRedirection response: HTTPURLResponse,
                    newRequest request: URLRequest,
                    completionHandler: @escaping (URLRequest?) -> Void) {
        completionHandler(nil)
    }
}

@main
struct GrowthCapture: App {
    var body: some Scene { WindowGroup { CaptureView() } }
}

struct CaptureView: View {
    @AppStorage("capture.v1") private var journal = Data("[]".utf8)
    @State private var text = ""
    @State private var device = ""
    @State private var key = ""
    @State private var busy = false
    @State private var status = ""
    @Environment(\.scenePhase) private var phase
    private var notes: [Note]? { try? JSONDecoder().decode([Note].self, from: journal) }
    private var endpoint: URL? {
        guard let s = Bundle.main.object(forInfoDictionaryKey: "GrowthSyncOrigin") as? String,
              let url = URL(string: s), url.scheme == "https", url.host != nil,
              url.user == nil, url.password == nil, url.query == nil, url.fragment == nil,
              url.path.isEmpty || url.path == "/" else { return nil }
        return url.appendingPathComponent("api/v1/clients/sync")
    }

    var body: some View {
        ScrollView {
            TextField("我刚做了什么？", text: $text)
            Button("保存在手表") {
                let clean = text.trimmingCharacters(in: .whitespacesAndNewlines)
                guard var batch = notes, !clean.isEmpty, clean.utf16.count <= 4000,
                      batch.count < 100 else { status = "请检查记录长度、存储或队列"; return }
                let id = UUID().uuidString.lowercased().replacingOccurrences(of: "-", with: "")
                batch.append(Note(id: id, text: clean))
                if let updated = try? JSONEncoder().encode(batch) {
                    journal = updated
                    text = ""
                    status = "已保存"
                }
            }.disabled(busy || notes == nil)
            Text("待同步 \(notes?.count ?? 0) 条")
            Text(endpoint?.host ?? "未配置接收域名").font(.footnote)
            TextField("设备编号", text: $device)
            SecureField("配对密钥", text: $key)
            Button("同步到待审列表") { Task { await upload() } }
                .disabled(busy || notes?.isEmpty != false || endpoint == nil)
            Text(status)
        }.onChange(of: phase) { phase in if phase != .active { key = "" } }
    }

    @MainActor private func upload() async {
        guard !busy, let url = endpoint, let batch = notes, !batch.isEmpty,
              device.range(of: "^[0-9a-f]{32}$", options: .regularExpression) != nil,
              key.range(of: "^[0-9a-f]{64}$", options: .regularExpression) != nil
        else { status = "请检查配对信息"; return }
        busy = true
        defer { busy = false }
        let bytes = stride(from: 0, to: 64, by: 2).compactMap {
            UInt8(key.dropFirst($0).prefix(2), radix: 16)
        }
        key = ""
        do {
            let content = try JSONEncoder().encode(Batch(device: device, items: batch))
            let mac = HMAC<SHA256>.authenticationCode(for: content, using: SymmetricKey(data: Data(bytes)))
            let signature = mac.map { String(format: "%02x", $0) }.joined()
            let envelope = Envelope(device: device, payload: String(decoding: content, as: UTF8.self),
                                    signature: signature)
            var request = URLRequest(url: url, timeoutInterval: 20)
            request.httpMethod = "POST"
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
            request.httpBody = try JSONEncoder().encode(envelope)
            let (data, response) = try await URLSession.shared.data(for: request, delegate: NoRedirect())
            guard (response as? HTTPURLResponse)?.statusCode == 200,
                  try JSONDecoder().decode(Receipt.self, from: data).received == signature
            else { status = "未收到回执，保留记录"; return }
            journal = Data("[]".utf8)
            status = "已接收，请在桌面审核"
        } catch { status = "同步失败，可重试" }
    }
}
