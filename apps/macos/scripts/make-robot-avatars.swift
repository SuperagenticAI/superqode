import AppKit
import CoreGraphics
import ImageIO
import UniformTypeIdentifiers

// Generates the 20 bundled Superagent robot avatars. Flat "companion bot"
// artwork: dark rounded tile, glowing accent eyes, antenna/ear variations.
// These are drawn marks, not Apple emoji, so they render identically on
// macOS, iOS and watchOS and follow the SuperQode brand flavour.
//
// Usage: xcrun swift scripts/make-robot-avatars.swift <macos-app-dir> <ios-assets-dir>

let args = CommandLine.arguments
guard args.count >= 2 else {
  FileHandle.standardError.write(Data("usage: make-robot-avatars.swift <macos-app-dir> [ios-assets-dir]\n".utf8))
  exit(1)
}
let appDir = URL(fileURLWithPath: args[1])
let outDir = appDir.appendingPathComponent("Sources/SuperQode/Resources/Avatars")
try FileManager.default.createDirectory(at: outDir, withIntermediateDirectories: true)
let iosAssets = args.count >= 3 ? URL(fileURLWithPath: args[2]) : nil

struct Accent {
  let name: String
  let r: CGFloat
  let g: CGFloat
  let b: CGFloat
  var color: CGColor { CGColor(srgbRed: r, green: g, blue: b, alpha: 1) }
  func alpha(_ a: CGFloat) -> CGColor { CGColor(srgbRed: r, green: g, blue: b, alpha: a) }
}

// 20 distinct accent hues, ordered around the wheel.
let accents: [Accent] = [
  Accent(name: "cyan", r: 0.20, g: 0.85, b: 0.95),
  Accent(name: "mint", r: 0.30, g: 0.90, b: 0.65),
  Accent(name: "lime", r: 0.65, g: 0.90, b: 0.30),
  Accent(name: "gold", r: 0.98, g: 0.80, b: 0.25),
  Accent(name: "amber", r: 0.98, g: 0.62, b: 0.20),
  Accent(name: "coral", r: 0.98, g: 0.45, b: 0.35),
  Accent(name: "red", r: 0.95, g: 0.30, b: 0.35),
  Accent(name: "rose", r: 0.98, g: 0.40, b: 0.60),
  Accent(name: "pink", r: 0.98, g: 0.55, b: 0.80),
  Accent(name: "magenta", r: 0.90, g: 0.35, b: 0.90),
  Accent(name: "purple", r: 0.70, g: 0.40, b: 0.98),
  Accent(name: "violet", r: 0.55, g: 0.45, b: 0.98),
  Accent(name: "indigo", r: 0.40, g: 0.50, b: 0.98),
  Accent(name: "blue", r: 0.30, g: 0.62, b: 0.98),
  Accent(name: "sky", r: 0.35, g: 0.75, b: 0.98),
  Accent(name: "teal", r: 0.20, g: 0.80, b: 0.75),
  Accent(name: "green", r: 0.35, g: 0.82, b: 0.45),
  Accent(name: "ice", r: 0.65, g: 0.85, b: 0.98),
  Accent(name: "peach", r: 0.98, g: 0.72, b: 0.55),
  Accent(name: "steel", r: 0.62, g: 0.70, b: 0.85),
]

let size = 512
let space = CGColorSpace(name: CGColorSpace.sRGB)!

func roundedRect(_ ctx: CGContext, _ rect: CGRect, _ radius: CGFloat) {
  let path = CGPath(roundedRect: rect, cornerWidth: radius, cornerHeight: radius, transform: nil)
  ctx.addPath(path)
}

func fillRounded(_ ctx: CGContext, _ rect: CGRect, _ radius: CGFloat, _ color: CGColor) {
  ctx.saveGState()
  roundedRect(ctx, rect, radius)
  ctx.setFillColor(color)
  ctx.fillPath()
  ctx.restoreGState()
}

func strokeRounded(_ ctx: CGContext, _ rect: CGRect, _ radius: CGFloat, _ color: CGColor, _ width: CGFloat) {
  ctx.saveGState()
  roundedRect(ctx, rect, radius)
  ctx.setStrokeColor(color)
  ctx.setLineWidth(width)
  ctx.strokePath()
  ctx.restoreGState()
}

func fillCircle(_ ctx: CGContext, center: CGPoint, radius: CGFloat, color: CGColor) {
  ctx.saveGState()
  ctx.setFillColor(color)
  ctx.fillEllipse(in: CGRect(x: center.x - radius, y: center.y - radius, width: radius * 2, height: radius * 2))
  ctx.restoreGState()
}

func glow(_ ctx: CGContext, _ accent: Accent, blur: CGFloat, _ draw: () -> Void) {
  ctx.saveGState()
  ctx.setShadow(offset: .zero, blur: blur, color: accent.alpha(0.9))
  draw()
  ctx.restoreGState()
}

func verticalGradient(_ ctx: CGContext, rect: CGRect, radius: CGFloat, top: CGColor, bottom: CGColor) {
  ctx.saveGState()
  roundedRect(ctx, rect, radius)
  ctx.clip()
  let gradient = CGGradient(colorsSpace: space, colors: [top, bottom] as CFArray, locations: [0, 1])!
  ctx.drawLinearGradient(gradient, start: CGPoint(x: rect.midX, y: rect.minY), end: CGPoint(x: rect.midX, y: rect.maxY), options: [])
  ctx.restoreGState()
}

/// Draws one avatar. Coordinates are top-left origin (context is flipped).
func render(index: Int, accent: Accent) -> CGImage {
  let ctx = CGContext(
    data: nil, width: size, height: size, bitsPerComponent: 8, bytesPerRow: size * 4,
    space: space, bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
  // Flip to top-left coordinates.
  ctx.translateBy(x: 0, y: CGFloat(size))
  ctx.scaleBy(x: 1, y: -1)
  ctx.setAllowsAntialiasing(true)
  ctx.interpolationQuality = .high

  let s = CGFloat(size)
  let style = index % 5          // head / eye architecture
  let mouth = (index / 5) % 4    // mouth variation

  // Tile background: deep slate gradient with a faint accent tint at the bottom.
  let tile = CGRect(x: 0, y: 0, width: s, height: s)
  verticalGradient(ctx, rect: tile, radius: s * 0.22,
    top: CGColor(srgbRed: 0.11, green: 0.13, blue: 0.19, alpha: 1),
    bottom: CGColor(srgbRed: 0.05, green: 0.06, blue: 0.10, alpha: 1))
  ctx.saveGState()
  roundedRect(ctx, tile, s * 0.22)
  ctx.clip()
  let tint = CGGradient(colorsSpace: space, colors: [accent.alpha(0.0), accent.alpha(0.14)] as CFArray, locations: [0, 1])!
  ctx.drawLinearGradient(tint, start: CGPoint(x: s / 2, y: s * 0.45), end: CGPoint(x: s / 2, y: s), options: [])
  ctx.restoreGState()
  strokeRounded(ctx, CGRect(x: 2, y: 2, width: s - 4, height: s - 4), s * 0.22, CGColor(srgbRed: 1, green: 1, blue: 1, alpha: 0.07), 3)

  let headFillTop = CGColor(srgbRed: 0.19, green: 0.22, blue: 0.31, alpha: 1)
  let headFillBottom = CGColor(srgbRed: 0.12, green: 0.14, blue: 0.21, alpha: 1)
  let plate = CGColor(srgbRed: 0.07, green: 0.08, blue: 0.13, alpha: 1)
  let metal = CGColor(srgbRed: 0.45, green: 0.50, blue: 0.62, alpha: 1)

  // Head geometry per style.
  var head: CGRect
  var headRadius: CGFloat
  switch style {
  case 0: head = CGRect(x: 126, y: 168, width: 260, height: 216); headRadius = 62
  case 1: head = CGRect(x: 106, y: 190, width: 300, height: 180); headRadius = 82   // wide visor bot
  case 2: head = CGRect(x: 136, y: 160, width: 240, height: 232); headRadius = 116  // round bot
  case 3: head = CGRect(x: 132, y: 176, width: 248, height: 208); headRadius = 40   // boxy bot
  default: head = CGRect(x: 122, y: 172, width: 268, height: 214); headRadius = 90  // soft bot
  }

  // Antenna / ears before the head so the head covers the stems.
  ctx.setStrokeColor(metal)
  ctx.setLineWidth(10)
  ctx.setLineCap(.round)
  switch style {
  case 0, 3:
    ctx.move(to: CGPoint(x: head.midX, y: head.minY + 8))
    ctx.addLine(to: CGPoint(x: head.midX, y: 118))
    ctx.strokePath()
    glow(ctx, accent, blur: 22) { fillCircle(ctx, center: CGPoint(x: head.midX, y: 108), radius: 16, color: accent.color) }
  case 1:
    // Twin short antennae.
    for dx in [-70.0, 70.0] {
      ctx.move(to: CGPoint(x: head.midX + dx, y: head.minY + 8))
      ctx.addLine(to: CGPoint(x: head.midX + dx, y: 148))
      ctx.strokePath()
      glow(ctx, accent, blur: 16) { fillCircle(ctx, center: CGPoint(x: head.midX + dx, y: 140), radius: 11, color: accent.color) }
    }
  case 2:
    // Side ear bolts.
    for side in [-1.0, 1.0] {
      let earX = side < 0 ? head.minX - 16 : head.maxX + 16
      fillRounded(ctx, CGRect(x: earX - 14, y: head.midY - 34, width: 28, height: 68), 12, metal)
      fillCircle(ctx, center: CGPoint(x: earX, y: head.midY), radius: 7, color: accent.alpha(0.9))
    }
    ctx.move(to: CGPoint(x: head.midX, y: head.minY + 6))
    ctx.addLine(to: CGPoint(x: head.midX, y: 126))
    ctx.strokePath()
    glow(ctx, accent, blur: 18) { fillCircle(ctx, center: CGPoint(x: head.midX, y: 116), radius: 13, color: accent.color) }
  default:
    // Soft bot: single curved antenna with a ring.
    ctx.move(to: CGPoint(x: head.midX, y: head.minY + 8))
    ctx.addQuadCurve(to: CGPoint(x: head.midX + 44, y: 122), control: CGPoint(x: head.midX + 4, y: 132))
    ctx.strokePath()
    glow(ctx, accent, blur: 20) {
      ctx.setStrokeColor(accent.color)
      ctx.setLineWidth(9)
      ctx.strokeEllipse(in: CGRect(x: head.midX + 30, y: 100, width: 30, height: 30))
    }
  }

  // Head shell.
  verticalGradient(ctx, rect: head, radius: headRadius, top: headFillTop, bottom: headFillBottom)
  strokeRounded(ctx, head, headRadius, accent.alpha(0.55), 6)

  // Face plate.
  let plateRect = head.insetBy(dx: 26, dy: 30)
  fillRounded(ctx, plateRect, max(18, headRadius - 26), plate)

  // Eyes.
  let eyeY = plateRect.midY - 12
  glow(ctx, accent, blur: 26) {
    switch style {
    case 0:
      fillCircle(ctx, center: CGPoint(x: plateRect.midX - 52, y: eyeY), radius: 24, color: accent.color)
      fillCircle(ctx, center: CGPoint(x: plateRect.midX + 52, y: eyeY), radius: 24, color: accent.color)
    case 1:
      // Single visor bar.
      fillRounded(ctx, CGRect(x: plateRect.minX + 22, y: eyeY - 16, width: plateRect.width - 44, height: 32), 16, accent.color)
    case 2:
      // Tall friendly eyes.
      fillRounded(ctx, CGRect(x: plateRect.midX - 70, y: eyeY - 28, width: 36, height: 56), 18, accent.color)
      fillRounded(ctx, CGRect(x: plateRect.midX + 34, y: eyeY - 28, width: 36, height: 56), 18, accent.color)
    case 3:
      // Square pixel eyes.
      fillRounded(ctx, CGRect(x: plateRect.midX - 68, y: eyeY - 22, width: 44, height: 44), 10, accent.color)
      fillRounded(ctx, CGRect(x: plateRect.midX + 24, y: eyeY - 22, width: 44, height: 44), 10, accent.color)
    default:
      // Happy arc eyes.
      ctx.setStrokeColor(accent.color)
      ctx.setLineWidth(14)
      ctx.setLineCap(.round)
      for dx in [-52.0, 52.0] {
        ctx.addArc(center: CGPoint(x: plateRect.midX + dx, y: eyeY + 10), radius: 24,
          startAngle: .pi * 1.15, endAngle: .pi * 1.85, clockwise: false)
        ctx.strokePath()
      }
    }
  }
  // Eye highlights (skip the visor).
  if style != 1 {
    ctx.setFillColor(CGColor(srgbRed: 1, green: 1, blue: 1, alpha: 0.85))
    let dots: [CGPoint]
    switch style {
    case 0: dots = [CGPoint(x: plateRect.midX - 58, y: eyeY - 8), CGPoint(x: plateRect.midX + 46, y: eyeY - 8)]
    case 2: dots = [CGPoint(x: plateRect.midX - 60, y: eyeY - 16), CGPoint(x: plateRect.midX + 44, y: eyeY - 16)]
    case 3: dots = [CGPoint(x: plateRect.midX - 58, y: eyeY - 12), CGPoint(x: plateRect.midX + 34, y: eyeY - 12)]
    default: dots = []
    }
    for p in dots { ctx.fillEllipse(in: CGRect(x: p.x - 5, y: p.y - 5, width: 10, height: 10)) }
  }

  // Mouth.
  let mouthY = plateRect.maxY - 34
  ctx.setStrokeColor(accent.alpha(0.85))
  ctx.setFillColor(accent.alpha(0.85))
  ctx.setLineWidth(9)
  ctx.setLineCap(.round)
  switch mouth {
  case 0:
    ctx.move(to: CGPoint(x: plateRect.midX - 30, y: mouthY))
    ctx.addLine(to: CGPoint(x: plateRect.midX + 30, y: mouthY))
    ctx.strokePath()
  case 1:
    ctx.addArc(center: CGPoint(x: plateRect.midX, y: mouthY - 12), radius: 24,
      startAngle: .pi * 0.15, endAngle: .pi * 0.85, clockwise: false)
    ctx.strokePath()
  case 2:
    for dx in [-26.0, 0.0, 26.0] {
      ctx.fillEllipse(in: CGRect(x: plateRect.midX + dx - 6, y: mouthY - 6, width: 12, height: 12))
    }
  default:
    fillRounded(ctx, CGRect(x: plateRect.midX - 22, y: mouthY - 10, width: 44, height: 20), 8, accent.alpha(0.85))
  }

  // Chin status light.
  fillCircle(ctx, center: CGPoint(x: head.midX, y: head.maxY + 26), radius: 7, color: accent.alpha(0.7))

  return ctx.makeImage()!
}

func writePNG(_ image: CGImage, to url: URL) throws {
  let dest = CGImageDestinationCreateWithURL(url as CFURL, UTType.png.identifier as CFString, 1, nil)!
  CGImageDestinationAddImage(dest, image, nil)
  guard CGImageDestinationFinalize(dest) else { throw NSError(domain: "avatars", code: 1) }
}

for index in 0..<20 {
  let id = String(format: "robot-%02d", index + 1)
  let image = render(index: index, accent: accents[index])
  try writePNG(image, to: outDir.appendingPathComponent("\(id).png"))
  if let iosAssets {
    let imageset = iosAssets.appendingPathComponent("Avatar-\(id).imageset")
    try FileManager.default.createDirectory(at: imageset, withIntermediateDirectories: true)
    try writePNG(image, to: imageset.appendingPathComponent("\(id).png"))
    let contents = """
    {
      "images" : [
        {
          "filename" : "\(id).png",
          "idiom" : "universal"
        }
      ],
      "info" : {
        "author" : "xcode",
        "version" : 1
      }
    }
    """
    try contents.write(to: imageset.appendingPathComponent("Contents.json"), atomically: true, encoding: .utf8)
  }
  print("rendered \(id) (\(accents[index].name))")
}
print("done: 20 robot avatars")
