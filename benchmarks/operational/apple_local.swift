// Optional macOS benchmark client. The only model is the system's on-device model.
import Foundation
import FoundationModels

@main
struct LocalModel {
    struct Input: Decodable {
        let instructions: String
        let prompt: String
    }

    static func emit(_ fields: [String: String]) {
        if let encoded = try? JSONSerialization.data(withJSONObject: fields) {
            FileHandle.standardOutput.write(encoded + Data([10]))
        }
    }

    static func main() async {
        guard case .available = SystemLanguageModel.default.availability else {
            emit(["status": "unavailable"])
            return
        }
        if CommandLine.arguments.dropFirst().first == "availability" {
            emit(["status": "available"])
            return
        }
        do {
            let data = FileHandle.standardInput.readDataToEndOfFile()
            guard data.count <= 60000 else { emit(["status": "input_limit"]); return }
            let request = try JSONDecoder().decode(Input.self, from: data)
            let session = LanguageModelSession(model: SystemLanguageModel.default, instructions: request.instructions)
            let response = try await session.respond(to: request.prompt,
                options: GenerationOptions(samplingMode: .greedy, maximumResponseTokens: 450))
            emit(["status": "ok", "text": response.content])
        } catch {
            let issue = error as NSError
            emit(["status": "generation_error", "kind": String(describing: type(of: error)),
                  "domain": issue.domain, "code": String(issue.code)])
        }
    }
}
