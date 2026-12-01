// Optional local experiment. Reads only public QA titles on stdin and never requests assets.
import Foundation
import NaturalLanguage

struct Input: Decodable {
    let titles: [[String]]
    let queries: [String]
    let repetitions: Int
}
enum EmbeddingError: Error { case noVector, invalidInput }

func elapsedMs(_ start: UInt64) -> Double {
    Double(DispatchTime.now().uptimeNanoseconds - start) / 1e6
}

@available(macOS 14.0, *)
func measure(_ input: Input) -> [String: Any] {
    guard let model = NLContextualEmbedding(language: .korean) else {
        return ["status": "UNSUPPORTED", "reason": "Korean contextual embedding unavailable."]
    }
    var report: [String: Any] = [
        "model_identifier": model.modelIdentifier, "revision": model.revision,
        "dimension": model.dimension, "assets_available": model.hasAvailableAssets,
        "pooling": "mean subword vectors, L2 normalization, exact cosine, top 10",
        "remote_calls": 0,
    ]
    guard model.hasAvailableAssets else {
        report["status"] = "BLOCKED"
        report["reason"] = "Korean model assets unavailable locally."
        return report
    }
    var calls = 0
    func vector(_ text: String) throws -> [Double] {
        calls += 1
        let result = try model.embeddingResult(for: text, language: .korean)
        var pooled = Array(repeating: 0.0, count: model.dimension)
        result.enumerateTokenVectors(in: text.startIndex..<text.endIndex) { token, _ in
            for i in pooled.indices { pooled[i] += token[i] }
            return true
        }
        let norm = sqrt(pooled.reduce(0.0) { $0 + $1 * $1 })
        guard norm > 0 && norm.isFinite else { throw EmbeddingError.noVector }
        return pooled.map { $0 / norm }
    }
    do {
        let start = DispatchTime.now().uptimeNanoseconds
        try model.load()
        defer { model.unload() }
        var index = [(String, [Double])]()
        for row in input.titles {
            guard row.count == 2 else { throw EmbeddingError.invalidInput }
            try index.append((row[0], vector(row[1])))
        }
        report["setup_ms"] = elapsedMs(start)
        report["vector_payload_bytes"] = index.count * model.dimension * MemoryLayout<Double>.size
        var times = [Double]()
        var queries = [String: Any]()
        for query in input.queries {
            var first: [String]?
            for _ in 0...input.repetitions {
                let start = DispatchTime.now().uptimeNanoseconds
                let queryVector = try vector(query)
                let scores = index.map { id, values in
                    (id, zip(queryVector, values).reduce(0.0) { $0 + $1.0 * $1.1 })
                }
                let top = scores.sorted { a, b in
                    a.1 == b.1 ? a.0 < b.0 : a.1 > b.1
                }.prefix(10).map { $0.0 }
                if let expected = first {
                    guard expected == top else { throw EmbeddingError.invalidInput }
                    times.append(elapsedMs(start))
                } else { first = top }
            }
            queries[query] = ["ids": first ?? [], "count": first?.count ?? 0] as [String: Any]
        }
        times.sort()
        report["warm_p50_ms"] = times[(times.count - 1) / 2]
        report["warm_p95_ms"] = times[Int(ceil(0.95 * Double(times.count))) - 1]
        report["queries"] = queries
        report["status"] = "PASSED"
    } catch {
        let error = error as NSError
        report["status"] = "BLOCKED"
        report["error_domain"] = error.domain
        report["error_code"] = error.code
        report["reason"] = error.localizedDescription
    }
    report["local_inference_attempts"] = calls
    return report
}

let input = try JSONDecoder().decode(Input.self, from: FileHandle.standardInput.readDataToEndOfFile())
if #available(macOS 14.0, *) {
    print(String(decoding: try JSONSerialization.data(withJSONObject: measure(input)), as: UTF8.self))
} else { print("{\"status\":\"UNSUPPORTED\",\"reason\":\"Requires macOS 14+\"}") }
