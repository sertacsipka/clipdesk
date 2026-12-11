// ClipDesk cihaz içi çeviri yardımcısı (macOS 26+, Apple Translation).
// Kullanım: clipdesk-translate <hedef> [kaynak|auto]   — metin standart girdiden okunur.
// Çıkış kodları: 0 başarılı, 2 dil paketi yok/desteklenmiyor, 3 çeviri hatası, 4 hatalı kullanım.
// Ağ kullanmaz: yalnızca cihazda kurulu dil paketleriyle çalışır.
import Foundation
import NaturalLanguage
import Translation

func fail(_ code: Int32, _ msg: String) -> Never {
    FileHandle.standardError.write((msg + "\n").data(using: .utf8)!)
    exit(code)
}

@main
struct Main {
    static func main() async {
        let args = CommandLine.arguments
        guard args.count >= 2, args[1].count <= 10 else { fail(4, "kullanım: clipdesk-translate <hedef> [kaynak]") }
        let target = Locale.Language(identifier: args[1])
        let data = FileHandle.standardInput.readDataToEndOfFile()
        guard data.count <= 200_000 else { fail(4, "metin çok uzun") }
        let text = String(decoding: data, as: UTF8.self)
        var sourceId = args.count >= 3 ? args[2] : "auto"
        if sourceId == "auto" {
            let rec = NLLanguageRecognizer()
            rec.processString(text)
            sourceId = rec.dominantLanguage?.rawValue ?? "tr"
        }
        let source = Locale.Language(identifier: sourceId)
        if source.minimalIdentifier == target.minimalIdentifier {
            print(text)
            exit(0)
        }
        // macOS 26.4+ iki model türü sunar: yüksek doğruluk ve düşük gecikme. Kullanıcının cihazında hangisi
        // kuruluysa onu kullan (SDK'ya göre varsayılan değişebildiği için açıkça denenir).
        #if compiler(>=6.3)
        if #available(macOS 26.4, *) {
            var anySupported = false
            for strategy in [TranslationSession.Strategy.highFidelity, .lowLatency] {
                let status = await LanguageAvailability(preferredStrategy: strategy).status(from: source, to: target)
                if status == .installed {
                    await run(TranslationSession(installedSource: source, target: target, preferredStrategy: strategy),
                              text, sourceId)
                }
                if status == .supported { anySupported = true }
            }
            fail(2, anySupported ? "NOT_INSTALLED \(sourceId)" : "UNSUPPORTED \(sourceId)")
        }
        #endif
        let status = await LanguageAvailability().status(from: source, to: target)
        switch status {
        case .installed: break
        case .supported: fail(2, "NOT_INSTALLED \(sourceId)")
        default: fail(2, "UNSUPPORTED \(sourceId)")
        }
        await run(TranslationSession(installedSource: source, target: target), text, sourceId)
    }

    static func run(_ session: TranslationSession, _ text: String, _ sourceId: String) async -> Never {
        do {
            let response = try await session.translate(text)
            FileHandle.standardError.write("SOURCE \(sourceId)\n".data(using: .utf8)!)
            print(response.targetText)
            exit(0)
        } catch {
            fail(3, "ERROR \(error)")
        }
    }
}
