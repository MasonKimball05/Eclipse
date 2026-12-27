import Foundation
import IOSurface
import Metal
import ObjectiveC

// The last picture of a page that's gone (browser/last_picture.py). Qt WebEngine never lets go of the Metal texture it
// last drew a page with (NativeSkiaOutputDeviceMetal's m_currentMetalTexture, as of 6.12), and the texture keeps the
// page's picture: 6 MB for a small window, 16 for a big one, each time a tab closes, sleeps or goes to another site.
//
// So the textures made while a page's surface draws are noted, without holding on to them. A second after the surface
// is gone, any still there are only there because of that. Their pictures are emptied, and nothing is freed: were one
// in use after all, it would draw blank rather than crash Eclipse.

private final class Drawn {
    weak var texture: AnyObject?
    init(_ texture: AnyObject) { self.texture = texture }
}

// (all of it on the main thread, where Qt draws pages in windows like Eclipse's)
private var drawn: [Int32: [Drawn]] = [:]
private var drawing: Int32 = 0
private var emptied: Int64 = 0
private var watching = false

/// Start noting textures. False where they can't be (no Metal): then nothing here does anything.
@_cdecl("eclipse_picture_watch")
public func eclipsePictureWatch() -> Bool {
    if watching { return true }
    let selector = NSSelectorFromString("newTextureWithDescriptor:iosurface:plane:")
    guard let device = MTLCreateSystemDefaultDevice(), let kind = object_getClass(device),
          let method = class_getInstanceMethod(kind, selector) else { return false }
    typealias Make = @convention(c) (AnyObject, Selector, AnyObject, IOSurfaceRef, UInt) -> Unmanaged<AnyObject>?
    let make = unsafeBitCast(method_getImplementation(method), to: Make.self)
    let noted: @convention(block) (AnyObject, AnyObject, IOSurfaceRef, UInt) -> Unmanaged<AnyObject>? = {
        device, descriptor, surface, plane in
        let made = make(device, selector, descriptor, surface, plane)
        if pthread_main_np() != 0, drawing != 0, let made {
            if let list = drawn[drawing], list.count > 8 { drawn[drawing] = list.filter { $0.texture != nil } }
            drawn[drawing, default: []].append(Drawn(made.takeUnretainedValue()))
        }
        return made
    }
    method_setImplementation(method, imp_implementationWithBlock(noted))
    watching = true
    return true
}

/// The surface about to take its page's newest picture; 0 once it has.
@_cdecl("eclipse_picture_drawing")
public func eclipsePictureDrawing(_ surface: Int32) { drawing = surface }

/// A surface that's been gone a while: empty what it left. How many pictures that was.
@_cdecl("eclipse_picture_gone")
public func eclipsePictureGone(_ surface: Int32) -> Int32 {
    var count: Int32 = 0
    for one in drawn.removeValue(forKey: surface) ?? [] {
        guard let texture = one.texture as? MTLTexture, let picture = texture.iosurface else { continue }
        if IOSurfaceSetPurgeable(picture, 2, nil) == 0 {  // (kIOSurfacePurgeableEmpty)
            count += 1
            emptied += Int64(IOSurfaceGetAllocSize(picture))
        }
    }
    return count
}

/// How many bytes have been given back since Eclipse opened.
@_cdecl("eclipse_picture_emptied")
public func eclipsePictureEmptied() -> Int64 { emptied }
