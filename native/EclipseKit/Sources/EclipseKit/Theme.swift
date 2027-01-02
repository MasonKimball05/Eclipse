// A Space's look, as the Mac has it (browser/theme.py and textures.py): its colors as a gradient, how strongly they tint,
// light or dark, and what's over them. Worked out here the same way, so a Space looks itself on the phone too, and words
// over it can always be read. (tests/test_theme_swift_fixture.py checks the two against each other.)

import Foundation

public struct RGB: Equatable, Hashable, Sendable {
    public var red, green, blue: Double  // (0 to 1)

    public init(_ red: Double, _ green: Double, _ blue: Double) { (self.red, self.green, self.blue) = (red, green, blue) }

    /// "#rrggbb", and nothing else.
    public init?(hex: String) {
        let digits = hex.dropFirst()
        guard hex.hasPrefix("#"), digits.utf8.count == 6, digits.allSatisfy(\.isHexDigit), let all = UInt32(digits, radix: 16) else { return nil }
        self.init(Double(all >> 16) / 255, Double(all >> 8 & 0xff) / 255, Double(all & 0xff) / 255)
    }

    public var hex: String {
        "#" + [red, green, blue].map { String(format: "%02x", Int((min(max($0, 0), 1) * 255).rounded())) }.joined()
    }

    public static let white = RGB(1, 1, 1), black = RGB(0, 0, 0)

    public func mixed(_ other: RGB, _ much: Double) -> RGB { each { $0 * (1 - much) + $1 * much }(other) }

    private func each(_ how: @escaping (Double, Double) -> Double) -> (RGB) -> RGB {
        { RGB(how(red, $0.red), how(green, $0.green), how(blue, $0.blue)) }
    }

    /// Brighter by so much; what would be past full brightness takes the color out instead (as Qt's).
    func brighter(_ much: Double) -> RGB {
        let top = max(red, green, blue), strong = top == 0 ? 0 : (top - min(red, green, blue)) / top
        guard top * much > 1, strong > 0 else { return RGB(min(red * much, 1), min(green * much, 1), min(blue * much, 1)) }
        let left = max(0, strong - (top * much - 1))
        func channel(_ c: Double) -> Double { 1 - left * (top - c) / (top * strong) }
        return RGB(channel(red), channel(green), channel(blue))
    }

    var luminance: Double {
        func channel(_ exact: Double) -> Double {
            let c = (exact * 255).rounded() / 255  // (as it's shown, and as the Mac measures it)
            return c <= 0.03928 ? c / 12.92 : pow((c + 0.055) / 1.055, 2.4)
        }
        return 0.2126 * channel(red) + 0.7152 * channel(green) + 0.0722 * channel(blue)
    }

    /// From 1 (the same) to 21 (black on white).
    public func contrast(_ other: RGB) -> Double {
        let (a, b) = (luminance, other.luminance)
        return (max(a, b) + 0.05) / (min(a, b) + 0.05)
    }
}

/// What a Space's background can have over its colors.
public enum Texture: String, CaseIterable, Codable, Sendable, Identifiable {
    case `static`, paper, linen, brushed, dots, grid, stars
    public static let usual = 0.4
    public var id: String { rawValue }
    public var name: String { rawValue.prefix(1).uppercased() + rawValue.dropFirst() }
}

/// A Space's look as it's chosen. Kept under the Mac's own names.
public struct Look: Equatable, Sendable, Codable {
    public static let most = 3  // (colors you can choose)

    public enum Mode: String, CaseIterable, Codable, Sendable { case auto, light, dark }

    public var colors: [String] = []
    public var intensity = 0.5
    public var mode = Mode.auto
    public var texture: Texture?
    public var amount = Texture.usual

    public init(colors: [String] = [], intensity: Double = 0.5, mode: Mode = .auto, texture: Texture? = nil, amount: Double = Texture.usual) {
        (self.colors, self.intensity, self.mode, self.texture, self.amount) = (colors, intensity, mode, texture, amount)
    }

    /// From a Space's "theme", only what makes sense.
    init(_ theme: [String: JSONValue]) {
        colors = (theme["colors"]?.array ?? []).compactMap(\.string).filter { RGB(hex: $0) != nil }
        if let strong = theme["intensity"]?.number { intensity = Self.part(strong, 0.5) }
        mode = theme["mode"]?.string.flatMap(Mode.init) ?? .auto
        if let kind = theme["texture"]?.string, kind.isEmpty || Texture(rawValue: kind) != nil {
            texture = Texture(rawValue: kind)
            if let much = theme["texture_amount"]?.number { amount = Self.part(much, Texture.usual) }
        } else if theme["grain"]?.bool == true {
            (texture, amount) = (.static, 0.2)  // (from before there was a choice)
        }
    }

    private enum CodingKeys: String, CodingKey { case colors, intensity, mode, texture, amount = "texture_amount", grain }

    public init(from decoder: Decoder) throws {
        let kept = try decoder.container(keyedBy: CodingKeys.self)
        colors = ((try? kept.decode([String].self, forKey: .colors)) ?? []).filter { RGB(hex: $0) != nil }
        intensity = Self.part((try? kept.decode(Double.self, forKey: .intensity)) ?? 0.5, 0.5)
        mode = (try? kept.decode(Mode.self, forKey: .mode)) ?? .auto
        texture = try? kept.decode(Texture.self, forKey: .texture)
        amount = Self.part((try? kept.decode(Double.self, forKey: .amount)) ?? Texture.usual, Texture.usual)
    }

    public func encode(to encoder: Encoder) throws {
        var to = encoder.container(keyedBy: CodingKeys.self)
        try to.encode(colors, forKey: .colors)
        try to.encode(intensity, forKey: .intensity)
        try to.encode(mode, forKey: .mode)
        try to.encode(texture?.rawValue ?? "", forKey: .texture)
        try to.encode(amount, forKey: .amount)
        try to.encode(texture == .static, forKey: .grain)
    }

    private static func part(_ value: Double, _ usual: Double) -> Double { value.isFinite ? min(max(value, 0), 1) : usual }
}

/// A look, worked out for light or dark.
public struct Theme: Equatable, Sendable {
    public var stops: [RGB]  // (top left to bottom right)
    public var text: RGB
    /// Its color, for words and buttons: deepened (or lightened, in the dark) until it can be read.
    public var accent: RGB
    public var dark: Bool
    public var texture: Texture?
    public var amount: Double

    public init(_ look: Look, dark: Bool, moreContrast: Bool = false) {
        self.dark = dark
        let found = look.colors.compactMap(RGB.init(hex:)), colors = found.isEmpty ? [RGB(hex: "#6b7280")!] : found
        let bases = dark ? (RGB(hex: "#151517")!, RGB(hex: "#0d0d0f")!) : (.white, .white)
        var base = dark ? 0.95 - 0.5 * look.intensity : 0.9 - 0.65 * look.intensity  // (how much of it shows through)
        func made(_ base: Double) -> [RGB] {
            guard colors.count == 1 else { return colors.map { $0.mixed(bases.0, base) } }
            return [colors[0].mixed(bases.0, min(base + 0.12, 1)), colors[0].mixed(bases.1, max(base - 0.12, 0))]
        }
        text = moreContrast ? (dark ? .white : .black) : RGB(hex: dark ? "#f2f2f4" : "#1d1d22")!
        texture = moreContrast ? nil : look.texture
        amount = texture == nil ? 0 : look.amount
        let enough = (moreContrast ? 7 : 4.5) + 1.5 * amount
        stops = made(base)
        while stops.map(text.contrast).min()! < enough, base < 1 {
            base = min(1, base + 0.05)
            stops = made(base)
        }
        let panel = dark ? RGB(hex: "#242428")! : RGB.white
        accent = colors[0]
        for _ in 0..<16 where accent.contrast(panel) < 4.5 { accent = accent.brighter(dark ? 1.12 : 1 / 1.12) }
        var step = 0.0  // (black, made brighter, is still black)
        while accent.contrast(panel) < 4.5, step < 1 {
            step = min(1, step + 0.1)
            accent = colors[0].mixed(dark ? .white : .black, step)
        }
    }
}

/// What you chose for a Space on this device. What isn't chosen is as your computers, or Settings, have it.
public struct SpaceChoices: Codable, Equatable, Sendable {
    public var look: Look?
    public var engine: SearchEngine?
    public var tidyHours: Int?
    public var desktop: Bool?
    public var hidden = false

    public init() {}

    public init(from decoder: Decoder) throws {
        let kept = try decoder.container(keyedBy: CodingKeys.self)
        look = try? kept.decode(Look.self, forKey: .look)
        if look?.colors.isEmpty == true { look = nil }
        engine = try? kept.decode(SearchEngine.self, forKey: .engine)
        tidyHours = try? kept.decode(Int.self, forKey: .tidyHours)
        desktop = try? kept.decode(Bool.self, forKey: .desktop)
        hidden = (try? kept.decode(Bool.self, forKey: .hidden)) ?? false
    }
}
