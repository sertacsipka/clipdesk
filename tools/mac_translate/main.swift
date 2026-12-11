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
        let status = await LanguageAvailability().status(from: source, to: target)
        switch status {
        case .installed: break
        case .supported: fail(2, "NOT_INSTALLED \(sourceId)")
        default: fail(2, "UNSUPPORTED \(sourceId)")
        }
        do {
            let session = TranslationSession(installedSource: source, target: target)
            let response = try await session.translate(text)
            FileHandle.standardError.write("SOURCE \(sourceId)\n".data(using: .utf8)!)
            print(response.targetText)
        } catch {
            fail(3, "ERROR \(error)")
        }
    }
}
