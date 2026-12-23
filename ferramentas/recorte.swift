import Foundation
import Vision
import CoreImage
import AppKit
let ctx = CIContext()
for a in CommandLine.arguments.dropFirst() {
  let p = a.components(separatedBy: "=>"); let url = URL(fileURLWithPath: p[0])
  let h = VNImageRequestHandler(url: url); let r = VNGenerateForegroundInstanceMaskRequest()
  do { try h.perform([r]); guard let o = r.results?.first else { print("sem objeto", p[0]); continue }
    let b = try o.generateMaskedImage(ofInstances: o.allInstances, from: h, croppedToInstancesExtent: true)
    let ci = CIImage(cvPixelBuffer: b)
    try ctx.writePNGRepresentation(of: ci, to: URL(fileURLWithPath: p[1]), format: .RGBA8, colorSpace: CGColorSpace(name: CGColorSpace.sRGB)!)
    print("ok", p[1], ci.extent.size, "inst", o.allInstances.count)
  } catch { print("erro", p[0], error) } }
