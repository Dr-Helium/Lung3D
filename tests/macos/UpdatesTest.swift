import Foundation

@main
struct UpdatesTest {
    static func main() throws {
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: directory) }
        let day = Calendar.current.startOfDay(for: Date())
        let first = try Updates.claimDay(in: directory, now: day.addingTimeInterval(-1))
        let second = try Updates.claimDay(in: directory, now: day)
        let repeated = try Updates.claimDay(in: directory, now: day.addingTimeInterval(1))
        precondition(first && second && !repeated)

        let cases: [(String, String?)] = [
            ("v0.10.0", "0.10.0"), ("0.9.1", "0.9.1"), ("v1.0.0", "1.0.0"),
            ("v0.9.0", nil), ("0.8.10", nil)
        ]
        for (tag, expected) in cases {
            let data = try JSONEncoder().encode(["tag_name": tag])
            let result = try Updates.newerVersion(in: data, current: "0.9.0")
            precondition(result == expected)
        }
        for tag in ["v1.0.0-beta", "v0.9", "v1..0", "v1.0.-1", "latest"] {
            let data = try JSONEncoder().encode(["tag_name": tag])
            do {
                _ = try Updates.newerVersion(in: data, current: "0.9.0")
                preconditionFailure("Unexpected release tag: \(tag)")
            } catch URLError.cannotParseResponse {}
        }
        print("Update schedule and version checks passed")
    }
}
