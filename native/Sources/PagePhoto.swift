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
