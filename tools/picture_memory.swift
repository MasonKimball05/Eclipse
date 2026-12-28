// Does macOS really give back a page's last picture when it's told to empty it (native/Sources/LastPicture.swift)? On a
// Mac, pictures just drawn go within a couple of seconds, as the graphics chip lets go of them. On GitHub's Macs the
// window tests' memory test (tests/live/test_last_picture.py) saw them stay. This asks macOS alone, without Eclipse:
//   swiftc -O tools/picture_memory.swift -o /tmp/picture_memory && /tmp/picture_memory

import Foundation
import IOSurface
import Metal

func footprint() -> Double {
    var info = task_vm_info_data_t()
    var count = mach_msg_type_number_t(MemoryLayout<task_vm_info_data_t>.size / MemoryLayout<integer_t>.size)
    _ = withUnsafeMutablePointer(to: &info) {
        $0.withMemoryRebound(to: integer_t.self, capacity: Int(count)) { task_info(mach_task_self_, task_flavor_t(TASK_VM_INFO), $0, &count) }
    }
    return Double(info.phys_footprint) / 1_048_576
}
let device = MTLCreateSystemDefaultDevice()
let queue = device?.makeCommandQueue()
print(ProcessInfo.processInfo.operatingSystemVersionString, "|", device?.name ?? "no Metal")

func picture() -> IOSurfaceRef {
    IOSurfaceCreate([kIOSurfaceWidth: 1024, kIOSurfaceHeight: 1024, kIOSurfaceBytesPerElement: 4,
                     kIOSurfacePixelFormat: 0x42475241] as CFDictionary)!
}
func filled(_ surface: IOSurfaceRef) {
    IOSurfaceLock(surface, [], nil)
    memset(IOSurfaceGetBaseAddress(surface), 0x7f, IOSurfaceGetAllocSize(surface))
    IOSurfaceUnlock(surface, [], nil)
}
func textured(_ surface: IOSurfaceRef) -> MTLTexture? {
    let d = MTLTextureDescriptor.texture2DDescriptor(pixelFormat: .bgra8Unorm, width: 1024, height: 1024, mipmapped: false)
    d.usage = [.renderTarget, .shaderRead]
    return device?.makeTexture(descriptor: d, iosurface: surface, plane: 0)
}
func drawn(_ texture: MTLTexture) {
    let pass = MTLRenderPassDescriptor()
    pass.colorAttachments[0].texture = texture
    pass.colorAttachments[0].loadAction = .clear
    pass.colorAttachments[0].clearColor = MTLClearColor(red: 1, green: 0.5, blue: 0, alpha: 1)
    pass.colorAttachments[0].storeAction = .store
    guard let buffer = queue?.makeCommandBuffer(), let encoder = buffer.makeRenderCommandEncoder(descriptor: pass) else { return }
    encoder.endEncoding(); buffer.commit(); buffer.waitUntilCompleted()
}

setvbuf(stdout, nil, _IONBF, 0)
func trial(_ name: String, draw: Bool, _ after: ([IOSurfaceRef], [MTLTexture]) -> Void) {
    var textures: [MTLTexture] = [], surfaces: [IOSurfaceRef] = []
    let start = footprint()
    autoreleasepool {
        for _ in 0..<24 {
            autoreleasepool {
                let s = picture(); surfaces.append(s)
                if !draw { filled(s) }
                if let t = textured(s) { if draw { drawn(t) }; textures.append(t) }
            }
        }
    }
    usleep(300_000)
    let full = footprint() - start
    for s in surfaces { IOSurfaceSetPurgeable(s, 2, nil) }
    after(surfaces, textures)
    var line = ""
    for wait in [500_000, 1_500_000, 8_000_000] { usleep(useconds_t(wait)); line += String(format: " %.0f", footprint() - start) }
    print(String(format: "%@: added %.0f; emptied (after 0.5, 2, 10 s):", name, full) + line)
    textures = []; surfaces = []
    usleep(500_000)
}
trial("texture made, never drawn", draw: false) { _, _ in }
trial("drawn", draw: true) { _, _ in }
trial("drawn, then other GPU work", draw: true) { _, _ in
    let s = picture(); if let t = textured(s) { for _ in 0..<20 { drawn(t) } } }
trial("drawn, texture emptied too", draw: true) { _, t in for one in t { one.setPurgeableState(.empty) } }
print(String(format: "at the end: %.0f MB", footprint()))
