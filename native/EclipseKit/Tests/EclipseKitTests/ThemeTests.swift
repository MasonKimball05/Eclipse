import XCTest
@testable import EclipseKit

final class ThemeTests: XCTestCase {
    /// What the Mac makes of each look (made by tests/test_theme_swift_fixture.py).
    func testThemesAsTheMacHasThem() throws {
        let file = try XCTUnwrap(Bundle.module.url(forResource: "themes", withExtension: "json", subdirectory: "Fixtures"))
        let cases = try XCTUnwrap(JSONValue(data: Data(contentsOf: file)).array)
        XCTAssertGreaterThan(cases.count, 200)
        func near(_ mine: RGB, _ hex: String?, _ what: String) {
            guard let theirs = hex.flatMap(RGB.init(hex:)) else { return XCTFail(what) }
            let off = max(abs(mine.red - theirs.red), abs(mine.green - theirs.green), abs(mine.blue - theirs.blue)) * 255
            XCTAssertLessThanOrEqual(off, 2, "\(what): \(mine.hex), not \(theirs.hex)")  // (Qt rounds as it goes)
        }
        for one in cases {
            let look = Look(colors: one["colors"]!.array!.compactMap(\.string), intensity: one["intensity"]!.number!,
                            texture: Texture(rawValue: one["texture"]!.string!), amount: one["amount"]!.number!)
            let theme = Theme(look, dark: one["dark"]!.bool!, moreContrast: one["contrast"]!.bool!)
            let stops = one["stops"]!.array!
            XCTAssertEqual(theme.stops.count, stops.count)
            for (mine, theirs) in zip(theme.stops, stops) { near(mine, theirs.string, "a color of \(one)") }
            near(theme.text, one["text"]?.string, "the words of \(one)")
            near(theme.accent, one["accent"]?.string, "the accent of \(one)")
        }
    }

    func testALookIsOnlyWhatMakesSense() throws {
        let odd = Look(["colors": .array([.string("#14b8a6"), .string("red"), .string("#12345")]), "intensity": .init(7), "mode": .string("sepia"),
                        "texture": .string("lava"), "grain": .init(true)])
        XCTAssertEqual(odd, Look(colors: ["#14b8a6"], intensity: 1, texture: .static, amount: 0.2))
        XCTAssertNil(Look(["texture": .string(""), "grain": .init(true)]).texture)
        XCTAssertEqual(Look([:]), Look())
    }

    func testChoicesAreKeptUnderTheMacsNames() throws {
        var mine = SpaceChoices()
        mine.look = Look(colors: ["#000000", "#ffffff"], intensity: 0.25, mode: .dark, texture: .stars, amount: 0.75)
        mine.engine = .kagi
        mine.hidden = true
        let data = try JSONEncoder().encode(mine)
        XCTAssertEqual(try JSONDecoder().decode(SpaceChoices.self, from: data), mine)
        let look = try XCTUnwrap(JSONValue(data: data)["look"]?.object)
        XCTAssertEqual(Set(look.keys), ["colors", "intensity", "mode", "texture", "texture_amount", "grain"])
        XCTAssertEqual(Look(look), mine.look)
        XCTAssertEqual(try JSONDecoder().decode(SpaceChoices.self, from: Data(#"{"look": 3, "engine": "someday", "tidyHours": 24}"#.utf8)).tidyHours, 24)
    }
}
