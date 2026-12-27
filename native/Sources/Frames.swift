// Limit animations to 60 frames a second (Settings → General; browser/limit_frames.py): on a ProMotion screen, the
// glide after a swipe between Spaces, and pictures moving, drawn half as often. While your fingers are down macOS
// itself moves the Spaces, at its own rate; pages are drawn by Chromium, at theirs.

import QuartzCore

@MainActor
enum Frames {
    static var limited = false
    static var range: CAFrameRateRange? {
        limited ? CAFrameRateRange(minimum: 30, maximum: 60, preferred: 60) : nil
    }
}

@_cdecl("eclipse_native_limit_frames")
public func eclipseNativeLimitFrames(_ on: Bool) -> Bool {
    MainActor.assumeIsolated {
        Frames.limited = on
        return Frames.range?.maximum == 60
    }
}
