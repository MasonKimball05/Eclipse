// A picture of part of a Qt window fading away over it, drawn by Core Animation: the landing of a swipe between
// Spaces (browser/motion.py's fade_away), and the page just left, held till the new Space's has drawn (content.py's
// PageVeil). Qt's own fade (a widget painting the picture a little fainter each frame) repaints the whole window under it every frame, on the main thread, for the length of the fade: 35–50 ms a frame
// on a big window, while the next swipe was often starting. Here the picture is a layer, and the render server fades
// it: the main thread hands it over once and does nothing more.

import AppKit
import QuartzCore

/// Fade `pixels` (Qt's ARGB32 premultiplied, `width` × `height` device pixels, `stride` bytes a row) away over the
/// rect (x, y, w, h: points, from the top left) of the Qt window whose content view is `view` (its winId), in
/// `seconds`. Under the native views in it (the sidebar), as Qt's fade was. False if it couldn't (Qt's then).
@_cdecl("eclipse_native_fade_picture")
public func eclipseNativeFadePicture(_ view: UInt, _ pixels: UnsafeRawPointer, _ width: Int, _ height: Int,
                                     _ stride: Int, _ x: Double, _ y: Double, _ w: Double, _ h: Double,
                                     _ seconds: Double) -> Bool {
    MainActor.assumeIsolated {
        guard let picture = Pictures.show(view, pixels, width, height, stride, x, y, w, h, radius: 0) else {
            return false
        }
        Pictures.fade(picture, seconds)
        return true
    }
}

/// The same picture held over the window (the page just left, with the page's rounded corners: `radius` points), till
/// eclipse_native_fade_held fades it; gone after `longest` seconds whatever happens. Its number, or 0 if it couldn't.
@_cdecl("eclipse_native_hold_picture")
public func eclipseNativeHoldPicture(_ view: UInt, _ pixels: UnsafeRawPointer, _ width: Int, _ height: Int,
                                     _ stride: Int, _ x: Double, _ y: Double, _ w: Double, _ h: Double,
                                     _ radius: Double, _ longest: Double) -> Int {
    MainActor.assumeIsolated {
        guard let picture = Pictures.show(view, pixels, width, height, stride, x, y, w, h, radius: radius) else {
            return 0
        }
        Pictures.next += 1
        let number = Pictures.next
        Pictures.held[number] = picture
        // (never left over the page: a picture held there is the page frozen)
        DispatchQueue.main.asyncAfter(deadline: .now() + longest) {
            Pictures.held[number] = nil
            picture.removeFromSuperlayer()
        }
        return number
    }
}

/// A held picture faded away in `seconds` (none: gone at once). False if it's already gone.
@_cdecl("eclipse_native_fade_held")
public func eclipseNativeFadeHeld(_ number: Int, _ seconds: Double) -> Bool {
    MainActor.assumeIsolated {
        guard let picture = Pictures.held.removeValue(forKey: number) else { return false }
        if seconds <= 0 {
            CATransaction.begin()
            CATransaction.setDisableActions(true)
            picture.removeFromSuperlayer()
            CATransaction.commit()
        } else {
            Pictures.fade(picture, seconds)
        }
        return true
    }
}

/// A held picture moved to the rect (x, y, w, h: points, from the top left; stretched to it) in `seconds`, easing out as
/// Qt's OutCubic does, over the held picture `over` (0: where it is). From `fades` (0 to 1) of the way in time, it fades
/// away too (1: it doesn't). It stays, moved, till it's faded or its time is up. False if it's already gone.
@_cdecl("eclipse_native_move_held")
public func eclipseNativeMoveHeld(_ number: Int, _ over: Int, _ x: Double, _ y: Double, _ w: Double, _ h: Double,
                                  _ seconds: Double, _ fades: Double) -> Bool {
    MainActor.assumeIsolated {
        guard let picture = Pictures.held[number], let root = picture.superlayer else { return false }
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        if let under = Pictures.held[over], under.superlayer === root { root.insertSublayer(picture, above: under) }
        let top = root.isGeometryFlipped ? y : Double(root.bounds.height) - y - h
        let from = picture.frame, to = CGRect(x: x, y: top, width: w, height: h)
        picture.frame = to
        let move = CABasicAnimation(keyPath: "position")
        move.fromValue = CGPoint(x: from.midX, y: from.midY)
        move.toValue = CGPoint(x: to.midX, y: to.midY)
        let stretch = CABasicAnimation(keyPath: "bounds")
        stretch.fromValue = CGRect(origin: .zero, size: from.size)
        stretch.toValue = CGRect(origin: .zero, size: to.size)
        for (key, animation) in [("move", move), ("stretch", stretch)] {
            animation.duration = seconds
            if let range = Frames.range { animation.preferredFrameRateRange = range }
            animation.timingFunction = CAMediaTimingFunction(controlPoints: 0.215, 0.61, 0.355, 1)
            picture.add(animation, forKey: key)
        }
        if fades < 1 {
            let fade = CAKeyframeAnimation(keyPath: "opacity")
            fade.values = [1, 1, 0]
            fade.keyTimes = [0, NSNumber(value: fades), 1]
            fade.duration = seconds
            picture.opacity = 0
            picture.add(fade, forKey: "fade")
        }
        CATransaction.commit()
        CATransaction.flush()
        return true
    }
}

@MainActor
enum Pictures {
    static var held: [Int: CALayer] = [:]
    static var next = 0

    static func show(_ view: UInt, _ pixels: UnsafeRawPointer, _ width: Int, _ height: Int, _ stride: Int,
                     _ x: Double, _ y: Double, _ w: Double, _ h: Double, radius: Double) -> CALayer? {
        guard let raw = UnsafeRawPointer(bitPattern: view), width > 0, height > 0, w > 0, h > 0 else { return nil }
        let host = Unmanaged<NSView>.fromOpaque(raw).takeUnretainedValue()
        guard let root = host.layer else { return nil }
        let space = host.window?.colorSpace?.cgColorSpace ?? CGColorSpace(name: CGColorSpace.sRGB)!
        let info = CGBitmapInfo(rawValue: CGImageAlphaInfo.premultipliedFirst.rawValue
                                | CGBitmapInfo.byteOrder32Little.rawValue)
        guard let provider = CGDataProvider(data: Data(bytes: pixels, count: stride * height) as CFData),
              let image = CGImage(width: width, height: height, bitsPerComponent: 8, bitsPerPixel: 32,
                                  bytesPerRow: stride, space: space, bitmapInfo: info, provider: provider,
                                  decode: nil, shouldInterpolate: false, intent: .defaultIntent) else { return nil }
        // Over Qt's content layer (what it draws the window in) and under the native views' layers (the sidebar
        // glides over it)
        guard let content = root.sublayers?.first(where: { $0.name == "Qt content layer" })
                ?? root.sublayers?.first(where: { $0 is CAMetalLayer }) else { return nil }
        let picture = CALayer()
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        picture.contents = image
        picture.contentsGravity = .resize
        picture.contentsScale = CGFloat(width) / CGFloat(w)
        if radius > 0 {
            picture.cornerRadius = radius
            picture.masksToBounds = true
        }
        // (Qt's container layer counts from the bottom, as layers do unless flipped)
        let top = root.isGeometryFlipped ? y : Double(root.bounds.height) - y - h
        picture.frame = CGRect(x: x, y: top, width: w, height: h)
        root.insertSublayer(picture, above: content)
        CATransaction.commit()
        CATransaction.flush()  // (to the render server now, before Qt draws the window's new look under it)
        return picture
    }

    static func fade(_ picture: CALayer, _ seconds: Double) {
        CATransaction.begin()
        CATransaction.setCompletionBlock { picture.removeFromSuperlayer() }
        let fade = CABasicAnimation(keyPath: "opacity")
        fade.fromValue = 1.0
        fade.toValue = 0.0
        fade.duration = seconds
        fade.timingFunction = CAMediaTimingFunction(name: .easeOut)
        picture.opacity = 0
        picture.add(fade, forKey: "fade")
        CATransaction.commit()
        CATransaction.flush()
        // (gone a moment after it should have, whatever happened to its animation: a picture left over the window
        // is the window frozen)
        DispatchQueue.main.asyncAfter(deadline: .now() + seconds + 1) { picture.removeFromSuperlayer() }
    }
}
