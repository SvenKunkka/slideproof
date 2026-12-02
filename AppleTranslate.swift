import Foundation
import Translation

let codes = ["en": "en", "zh": "zh-Hans", "ja": "ja"]
func output(_ object: Any) throws {
    let bytes = try JSONSerialization.data(withJSONObject: object)
    FileHandle.standardOutput.write(bytes)
}
do {
    if CommandLine.arguments.contains("--pairs") {
        var pairs: [[String]] = []
        let catalog = LanguageAvailability()
        for (a, source) in codes {
            for (b, target) in codes where a != b {
                if await catalog.status(from: Locale.Language(identifier: source), to: Locale.Language(identifier: target)) == .installed {
                    pairs.append([a,b])
                }
            }
        }
        try output(pairs)
    } else {
        let data = FileHandle.standardInput.readDataToEndOfFile()
        guard let object = try JSONSerialization.jsonObject(with: data) as? [String:String],
              let source = codes[object["source"] ?? ""], let target = codes[object["target"] ?? ""],
              let input = object["text"] else { exit(2) }
        let session = TranslationSession(installedSource: Locale.Language(identifier: source), target: Locale.Language(identifier: target))
        let reply = try await session.translate(input)
        try output(["text":reply.targetText])
    }
} catch {
    FileHandle.standardError.write(Data(error.localizedDescription.utf8))
    exit(1)
}

