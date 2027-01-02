// What a Space's background can have over its colors (browser/textures.py's, made here the same way): static, paper, linen
// and brushed are a relief, a tile lighter where it catches the light and darker in its shadows; dots, a grid and stars are drawn.

import EclipseKit
import SwiftUI

struct TextureView: View {
    @Environment(\.displayScale) private var scale
    let texture: Texture
    let amount: Double
    let dark: Bool

    var body: some View {
        let most: Double = switch texture { case .static: 0.5; case .paper: 0.8; case .linen, .dots: 0.42; case .brushed, .grid: 0.3; case .stars: 1 }
        Group {
            switch texture {
            case .stars: Stars(amount: amount, dark: dark)
            case .dots: Dots(apart: 16).fill(dark ? .white : .black)
            case .grid: Grid(apart: 24).stroke(dark ? .white : .black, lineWidth: 0.5)
            default: Image(decorative: Relief.tile(texture), scale: texture == .static ? scale : 1.25).resizable(resizingMode: .tile)
            }
        }
        .opacity(texture == .stars ? 1 : 0.04 + (most - 0.04) * amount)
        .allowsHitTesting(false)
        .accessibilityHidden(true)
    }
}

private struct Dots: Shape {
    let apart: CGFloat
    func path(in rect: CGRect) -> Path {
        Path { path in
            for x in stride(from: apart / 2, to: rect.width, by: apart) {
                for y in stride(from: apart / 2, to: rect.height, by: apart) {
                    path.addEllipse(in: CGRect(x: x - 1.1, y: y - 1.1, width: 2.2, height: 2.2))
                }
            }
        }
    }
}

private struct Grid: Shape {
    let apart: CGFloat
    func path(in rect: CGRect) -> Path {
        Path { path in
            for x in stride(from: 0, to: rect.width, by: apart) {
                path.move(to: CGPoint(x: x, y: 0))
                path.addLine(to: CGPoint(x: x, y: rect.height))
            }
            for y in stride(from: 0, to: rect.height, by: apart) {
                path.move(to: CGPoint(x: 0, y: y))
                path.addLine(to: CGPoint(x: rect.width, y: y))
            }
        }
    }
}

private struct Stars: View {
    let amount: Double
    let dark: Bool

    var body: some View {
        Canvas { canvas, size in
            let ink = dark ? Color.white : Color(hex: "#2b2f55"), field = 420.0
            for column in 0...Int(size.width / field) {
                for row in 0...Int(size.height / field) {
                    var any = Chance(UInt64(1000 * column + row + 1))
                    for n in 0..<190 {
                        let x = (Double(column) + any.next()) * field, y = (Double(row) + any.next()) * field
                        let big = pow(any.next(), 4), light = any.next()
                        guard Double(n) < 30 + 160 * amount else { continue }  // (more of them come out, as it gets darker)
                        let size = 0.5 + 0.95 * big, strong = (0.2 + 0.8 * min(1, 1.5 * amount)) * (0.3 + 0.6 * light) * (dark ? 1 : 0.8)
                        func round(_ r: Double) -> Path { Path(ellipseIn: CGRect(x: x - r, y: y - r, width: 2 * r, height: 2 * r)) }
                        if big > 0.55 {  // (the brightest have a glow)
                            canvas.fill(round(size * 4), with: .radialGradient(Gradient(colors: [ink.opacity(strong * 0.35), ink.opacity(0)]),
                                                                              center: CGPoint(x: x, y: y), startRadius: 0, endRadius: size * 4))
                        }
                        canvas.fill(round(size), with: .color(ink.opacity(strong)))
                    }
                }
            }
        }
    }
}

/// The same numbers every time, so a Space never looks a little different.
struct Chance {
    private var state: UInt64
    init(_ seed: UInt64) { state = seed &* 0x9e37_79b9_7f4a_7c15 }

    mutating func next() -> Double {
        state &+= 0x9e37_79b9_7f4a_7c15
        var z = state
        z = (z ^ z >> 30) &* 0xbf58_476d_1ce4_e5b9
        z = (z ^ z >> 27) &* 0x94d0_49bb_1331_11eb
        return Double((z ^ z >> 31) >> 11) / Double(1 << 53)
    }

    /// About nothing, mostly within `spread` of it.
    mutating func bell(_ spread: Double) -> Double { spread * sqrt(-2 * log(1 - next())) * cos(2 * .pi * next()) }
}

/// Each tile is made once, and meets itself at its edges.
@MainActor
enum Relief {
    static let side = 256
    private static var made: [Texture: CGImage] = [:]

    static func tile(_ texture: Texture) -> CGImage {
        if let tile = made[texture] { return tile }
        var any = Chance(7)
        let fine = (0..<side * side).map { _ in any.bell(46) }
        let relief: [Double]
        switch texture {
        case .paper:
            relief = mix(mix(patches(&any, 7, 7, 9), patches(&any, 110, 110, 60), 0.3), fine, 0.38)
        case .linen:
            relief = mix(mix(threads(&any, 46, across: true, run: 24), threads(&any, 46, across: false, run: 24), 0.5), fine, 0.15)
        case .brushed: relief = threads(&any, 40, across: true, run: 5)
        default: relief = fine
        }
        let tile = picture(relief)
        made[texture] = tile
        return tile
    }

    private static func mix(_ a: [Double], _ b: [Double], _ much: Double) -> [Double] { zip(a, b).map { $0 * (1 - much) + $1 * much } }

    /// Soft patches, so many across and down.
    private static func patches(_ any: inout Chance, _ wide: Int, _ tall: Int, _ spread: Double) -> [Double] {
        stretch((0..<wide * tall).map { _ in any.bell(spread) }, wide, tall)
    }

    /// Lines side by side, each changing a little along its length.
    private static func threads(_ any: inout Chance, _ spread: Double, across: Bool, run: Int) -> [Double] {
        let lines = (0..<side).map { _ in any.bell(spread) }, (wide, tall) = across ? (run, side) : (side, run)
        return stretch((0..<wide * tall).map { lines[across ? $0 / wide : $0 % wide] * 0.65 + any.bell(spread) * 0.35 }, wide, tall)
    }

    private static func stretch(_ small: [Double], _ wide: Int, _ tall: Int) -> [Double] {
        func place(_ i: Int, _ count: Int) -> (Int, Int, Double) {
            let at = Double(i) * Double(count) / Double(side), low = Int(at), part = at - Double(low)
            return (low % count, (low + 1) % count, part * part * (3 - 2 * part))
        }
        let columns = (0..<side).map { place($0, wide) }
        var out: [Double] = []
        out.reserveCapacity(side * side)
        for y in 0..<side {
            let (top, bottom, down) = place(y, tall)
            for (left, right, along) in columns {
                let a = small[top * wide + left] * (1 - along) + small[top * wide + right] * along
                let b = small[bottom * wide + left] * (1 - along) + small[bottom * wide + right] * along
                out.append(a * (1 - down) + b * down)
            }
        }
        return out
    }

    /// White where it's raised and black where it's sunk, as strong as it's far from flat.
    private static func picture(_ relief: [Double]) -> CGImage {
        var bytes: [UInt8] = []
        bytes.reserveCapacity(relief.count * 4)
        for one in relief {
            let strong = UInt8(min(255, abs(one) * 2)), light = one >= 0 ? strong : 0  // (the color times how strong, as it's kept)
            bytes += [light, light, light, strong]
        }
        return CGImage(width: side, height: side, bitsPerComponent: 8, bitsPerPixel: 32, bytesPerRow: side * 4, space: CGColorSpaceCreateDeviceRGB(),
                       bitmapInfo: CGBitmapInfo(rawValue: CGImageAlphaInfo.premultipliedLast.rawValue),
                       provider: CGDataProvider(data: Data(bytes) as CFData)!, decode: nil, shouldInterpolate: true, intent: .defaultIntent)!
    }
}
