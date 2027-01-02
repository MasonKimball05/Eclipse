// The words in a photo of a printed page, and the barcode on a book's back, read by the Mac itself (Vision): nothing leaves it.
// Called on a thread (browser/page_photo.py), as a page takes a second or two.

import Foundation
import ImageIO
import Vision

/// {"lines": [[text, x, y, width, height]] (parts of the picture, from its top left), "codes": ["9780312429980"]}, or nil if it
/// couldn't be read. Freed with free().
@_cdecl("eclipse_native_read_photo")
public func eclipseNativeReadPhoto(_ path: UnsafePointer<CChar>) -> UnsafeMutablePointer<CChar>? {
    autoreleasepool {
        let url = URL(fileURLWithPath: String(cString: path)) as CFURL
        // (a phone's photo is larger than reading it needs; made smaller, it's also turned the right way up)
        let options = [kCGImageSourceCreateThumbnailFromImageAlways: true, kCGImageSourceCreateThumbnailWithTransform: true,
                       kCGImageSourceThumbnailMaxPixelSize: 4000] as CFDictionary
        guard let source = CGImageSourceCreateWithURL(url, nil),
              let image = CGImageSourceCreateThumbnailAtIndex(source, 0, options) else { return nil }
        let words = VNRecognizeTextRequest()
        words.recognitionLevel = .accurate
        words.usesLanguageCorrection = true
        words.automaticallyDetectsLanguage = true
        let codes = VNDetectBarcodesRequest()
        codes.symbologies = [.ean13]
        let handler = VNImageRequestHandler(cgImage: image, options: [:])
        do { try handler.perform([words]) } catch { return nil }
        // A phone held flat over a book often has the page on its side. Its words are read all the same, but in no order: so it's
        // turned the way they go, and read again.
        if let turned = turned(words.results ?? [], image.width, image.height) {
            try? VNImageRequestHandler(cgImage: image, orientation: turned, options: [:]).perform([words])
        }
        try? handler.perform([codes])  // (its words are still good without)
        let lines: [[Any]] = (words.results ?? []).compactMap { found in
            guard let text = found.topCandidates(1).first?.string else { return nil }
            let box = found.boundingBox
            return [text, box.minX, 1 - box.maxY, box.width, box.height]
        }
        let said: [String: Any] = ["lines": lines, "codes": (codes.results ?? []).compactMap(\.payloadStringValue)]
        guard let data = try? JSONSerialization.data(withJSONObject: said), let text = String(data: data, encoding: .utf8) else { return nil }
        return strdup(text)
    }
}

/// How to turn a photo so that its lines go from left to right, or nil if most do. By which way each line runs, the long ones
/// counting for more.
private func turned(_ lines: [VNRecognizedTextObservation], _ width: Int, _ height: Int) -> CGImagePropertyOrientation? {
    var across = 0.0, up = 0.0
    for line in lines {
        across += (line.topRight.x - line.topLeft.x) * Double(width)
        up += (line.topRight.y - line.topLeft.y) * Double(height)
    }
    if abs(across) >= abs(up) { return across >= 0 ? nil : .down }
    return up > 0 ? .right : .left
}
