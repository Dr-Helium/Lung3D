import Foundation

enum Updates {
    static let project = URL(string: "https://github.com/Dr-Helium/Lung3D")!
    static let latest = project.appendingPathComponent("releases/latest")
    private static let endpoint = URL(string: "https://api.github.com/repos/Dr-Helium/Lung3D/releases/latest")!

    // Each separately opened model may launch another process. Claim the local
    // calendar day before networking, including when the first attempt fails.
    static func claimDay(in directory: URL, now: Date = Date()) throws -> Bool {
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        let file = directory.appendingPathComponent("last-update-check")
        let fd = open(file.path, O_CREAT | O_RDWR, 0o600)
        guard fd >= 0 else { throw CocoaError(.fileWriteUnknown) }
        defer { close(fd) }
        guard flock(fd, LOCK_EX) == 0 else { throw CocoaError(.fileWriteUnknown) }
        let calendar = Calendar.current
        let day = String(Int(calendar.startOfDay(for: now).timeIntervalSince1970))
        if try String(contentsOf: file, encoding: .utf8) == day { return false }
        try day.write(to: file, atomically: false, encoding: .utf8)
        return true
    }

    private struct Release: Decodable {
        let tag_name: String
    }

    static func newerVersion(in data: Data, current: String) throws -> String? {
        let tag = try JSONDecoder().decode(Release.self, from: data).tag_name
        let version = tag.hasPrefix("v") ? String(tag.dropFirst()) : tag
        func numbers(_ value: String) throws -> [Int] {
            let parts = value.split(separator: ".", omittingEmptySubsequences: false)
            guard parts.count == 3 else { throw URLError(.cannotParseResponse) }
            return try parts.map { part in
                guard part.allSatisfy({ $0.isASCII && $0.isNumber }), let n = Int(part) else {
                    throw URLError(.cannotParseResponse)
                }
                return n
            }
        }
        return try numbers(current).lexicographicallyPrecedes(numbers(version)) ? version : nil
    }

    static func check(current: String) async throws -> String? {
        var request = URLRequest(url: endpoint, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 12)
        request.setValue("Lung3D", forHTTPHeaderField: "User-Agent")
        let session = URLSession(configuration: .ephemeral)
        defer { session.finishTasksAndInvalidate() }
        let (data, response) = try await session.data(for: request)
        guard (response as? HTTPURLResponse)?.statusCode == 200 else {
            throw URLError(.badServerResponse)
        }
        return try newerVersion(in: data, current: current)
    }
}
