import AppKit
import CoreGraphics
import ImageIO
import UniformTypeIdentifiers

// Generates the 20 bundled Superagent bot avatars. Minimal "bot dot" marks in
// the flavour of Grok / OpenAI agent glyphs: flat single-weight geometry on a
// deep slate tile, one restrained brand accent per mark. No cartoon faces,
// antennae or mouths. Accents come from the SuperQode brand family
// (purple #7C1FE8, pink #E9198C, orange #FFA400) plus cool companions.
// Ids stay "robot-01"..."robot-20" so existing agents keep their face.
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

// Brand-first palette: the three SuperQode hues lead, followed by refined
// companions. Slightly deeper than neon so the marks read premium, not toy.
let accents: [Accent] = [
  Accent(name: "purple", r: 0.486, g: 0.122, b: 0.910),   // Brand.purple
  Accent(name: "pink", r: 0.914, g: 0.098, b: 0.549),     // Brand.pink
  Accent(name: "orange", r: 1.000, g: 0.643, b: 0.000),   // Brand.orange
  Accent(name: "violet", r: 0.545, g: 0.360, b: 0.965),
  Accent(name: "magenta", r: 0.800, g: 0.235, b: 0.800),
  Accent(name: "amber", r: 0.957, g: 0.686, b: 0.208),
  Accent(name: "cyan", r: 0.180, g: 0.760, b: 0.870),
  Accent(name: "rose", r: 0.937, g: 0.345, b: 0.545),
  Accent(name: "ice", r: 0.580, g: 0.780, b: 0.950),
  Accent(name: "mint", r: 0.270, g: 0.800, b: 0.600),
  Accent(name: "indigo", r: 0.380, g: 0.420, b: 0.950),
  Accent(name: "coral", r: 0.945, g: 0.440, b: 0.360),
  Accent(name: "sky", r: 0.320, g: 0.660, b: 0.950),
  Accent(name: "lilac", r: 0.680, g: 0.540, b: 0.960),
  Accent(name: "gold", r: 0.920, g: 0.760, b: 0.280),
  Accent(name: "teal", r: 0.180, g: 0.700, b: 0.660),
  Accent(name: "fuchsia", r: 0.870, g: 0.280, b: 0.700),
  Accent(name: "steel", r: 0.560, g: 0.640, b: 0.800),
  Accent(name: "peach", r: 0.960, g: 0.660, b: 0.480),
  Accent(name: "green", r: 0.320, g: 0.740, b: 0.440),
]

let size = 512
let space = CGColorSpace(name: CGColorSpace.sRGB)!
let ink = CGColor(srgbRed: 0.949, green: 0.953, blue: 0.973, alpha: 1)  // soft white

func roundedRect(_ ctx: CGContext, _ rect: CGRect, _ radius: CGFloat) {
  ctx.addPath(CGPath(roundedRect: rect, cornerWidth: radius, cornerHeight: radius, transform: nil))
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

func fillCircle(_ ctx: CGContext, _ center: CGPoint, _ radius: CGFloat, _ color: CGColor) {
  ctx.saveGState()
  ctx.setFillColor(color)
  ctx.fillEllipse(in: CGRect(x: center.x - radius, y: center.y - radius, width: radius * 2, height: radius * 2))
  ctx.restoreGState()
}

func strokeCircle(_ ctx: CGContext, _ center: CGPoint, _ radius: CGFloat, _ color: CGColor, _ width: CGFloat) {
  ctx.saveGState()
  ctx.setStrokeColor(color)
  ctx.setLineWidth(width)
  ctx.strokeEllipse(in: CGRect(x: center.x - radius, y: center.y - radius, width: radius * 2, height: radius * 2))
  ctx.restoreGState()
}

func strokeLine(_ ctx: CGContext, _ a: CGPoint, _ b: CGPoint, _ color: CGColor, _ width: CGFloat) {
  ctx.saveGState()
  ctx.setStrokeColor(color)
  ctx.setLineWidth(width)
  ctx.setLineCap(.round)
  ctx.move(to: a)
  ctx.addLine(to: b)
  ctx.strokePath()
  ctx.restoreGState()
}

/// One flat bot mark. All geometry is single-weight, centered on (256, 256),
/// with exactly one accent element so the set reads as a family.
func drawMark(_ ctx: CGContext, index: Int, accent: Accent) {
  let c = CGPoint(x: 256, y: 256)
  let w: CGFloat = 22  // unified stroke weight

  switch index {
  case 0:  // twin dots + status dot
    fillCircle(ctx, CGPoint(x: c.x - 62, y: c.y), 30, ink)
    fillCircle(ctx, CGPoint(x: c.x + 62, y: c.y), 30, ink)
    fillCircle(ctx, CGPoint(x: c.x, y: c.y + 86), 11, accent.color)
  case 1:  // capsule eyes, right one lit
    fillRounded(ctx, CGRect(x: c.x - 80, y: c.y - 44, width: 36, height: 88), 18, ink)
    fillRounded(ctx, CGRect(x: c.x + 44, y: c.y - 44, width: 36, height: 88), 18, accent.color)
  case 2:  // visor bar with lit segment
    fillRounded(ctx, CGRect(x: c.x - 110, y: c.y - 18, width: 220, height: 36), 18, ink)
    fillRounded(ctx, CGRect(x: c.x + 46, y: c.y - 18, width: 64, height: 36), 18, accent.color)
  case 3:  // split visor, accent dot in the gap
    fillRounded(ctx, CGRect(x: c.x - 110, y: c.y - 18, width: 88, height: 36), 18, ink)
    fillRounded(ctx, CGRect(x: c.x + 22, y: c.y - 18, width: 88, height: 36), 18, ink)
    fillCircle(ctx, c, 12, accent.color)
  case 4:  // pixel pair, right one lit
    fillRounded(ctx, CGRect(x: c.x - 90, y: c.y - 28, width: 56, height: 56), 14, ink)
    fillRounded(ctx, CGRect(x: c.x + 34, y: c.y - 28, width: 56, height: 56), 14, accent.color)
  case 5:  // orbit ring, accent core
    strokeCircle(ctx, c, 78, ink, w)
    fillCircle(ctx, c, 24, accent.color)
  case 6:  // twin rings, left one lit
    strokeCircle(ctx, CGPoint(x: c.x - 62, y: c.y), 34, accent.color, 18)
    strokeCircle(ctx, CGPoint(x: c.x + 62, y: c.y), 34, ink, 18)
  case 7:  // diagonal slash pair (Grok flavour)
    strokeLine(ctx, CGPoint(x: c.x - 78, y: c.y + 56), CGPoint(x: c.x - 22, y: c.y - 56), ink, w + 4)
    strokeLine(ctx, CGPoint(x: c.x + 22, y: c.y + 56), CGPoint(x: c.x + 78, y: c.y - 56), accent.color, w + 4)
  case 8:  // arc + accent dot
    ctx.saveGState()
    ctx.setStrokeColor(ink)
    ctx.setLineWidth(w)
    ctx.setLineCap(.round)
    ctx.addArc(center: CGPoint(x: c.x, y: c.y + 18), radius: 74, startAngle: .pi, endAngle: 2 * .pi, clockwise: false)
    ctx.strokePath()
    ctx.restoreGState()
    fillCircle(ctx, CGPoint(x: c.x, y: c.y + 18), 24, accent.color)
  case 9:  // ellipsis, middle lit
    fillCircle(ctx, CGPoint(x: c.x - 72, y: c.y), 20, ink)
    fillCircle(ctx, c, 20, accent.color)
    fillCircle(ctx, CGPoint(x: c.x + 72, y: c.y), 20, ink)
  case 10:  // logo-frame echo: rounded frame + accent eyes
    strokeRounded(ctx, CGRect(x: c.x - 100, y: c.y - 78, width: 200, height: 156), 40, ink, 18)
    fillCircle(ctx, CGPoint(x: c.x - 42, y: c.y), 18, accent.color)
    fillCircle(ctx, CGPoint(x: c.x + 42, y: c.y), 18, accent.color)
  case 11:  // scan line + accent cursor dot
    strokeLine(ctx, CGPoint(x: c.x - 108, y: c.y - 34), CGPoint(x: c.x + 108, y: c.y - 34), ink, 16)
    fillCircle(ctx, CGPoint(x: c.x + 40, y: c.y + 40), 24, accent.color)
  case 12:  // offset dots (asymmetric, calm)
    fillCircle(ctx, CGPoint(x: c.x - 60, y: c.y - 26), 27, ink)
    fillCircle(ctx, CGPoint(x: c.x + 60, y: c.y + 26), 27, accent.color)
  case 13:  // plus with accent core
    fillRounded(ctx, CGRect(x: c.x - 52, y: c.y - 11, width: 104, height: 22), 11, ink)
    fillRounded(ctx, CGRect(x: c.x - 11, y: c.y - 52, width: 22, height: 104), 11, ink)
    fillCircle(ctx, c, 15, accent.color)
  case 14:  // inward chevrons + accent dot
    for side in [-1.0, 1.0] {
      let x = c.x + side * 78
      ctx.saveGState()
      ctx.setStrokeColor(ink)
      ctx.setLineWidth(20)
      ctx.setLineCap(.round)
      ctx.setLineJoin(.round)
      ctx.move(to: CGPoint(x: x - side * 26, y: c.y - 44))
      ctx.addLine(to: CGPoint(x: x + side * 10, y: c.y))
      ctx.addLine(to: CGPoint(x: x - side * 26, y: c.y + 44))
      ctx.strokePath()
      ctx.restoreGState()
    }
    fillCircle(ctx, c, 16, accent.color)
  case 15:  // quad grid, one cell lit
    for (dx, dy) in [(-42.0, -42.0), (42.0, -42.0), (-42.0, 42.0), (42.0, 42.0)] {
      let lit = dx > 0 && dy < 0
      fillRounded(ctx, CGRect(x: c.x + dx - 22, y: c.y + dy - 22, width: 44, height: 44), 12,
        lit ? accent.color : ink)
    }
  case 16:  // planet: white core, accent orbit
    fillCircle(ctx, c, 34, ink)
    strokeCircle(ctx, c, 76, accent.color, 16)
  case 17:  // half-lit circle
    fillCircle(ctx, c, 58, ink)
    ctx.saveGState()
    ctx.addRect(CGRect(x: c.x, y: c.y - 60, width: 62, height: 120))
    ctx.clip()
    fillCircle(ctx, c, 58, accent.color)
    ctx.restoreGState()
  case 18:  // brackets + accent dot
    for side in [-1.0, 1.0] {
      let x = c.x + side * 84
      ctx.saveGState()
      ctx.setStrokeColor(ink)
      ctx.setLineWidth(20)
      ctx.setLineCap(.round)
      ctx.setLineJoin(.round)
      ctx.move(to: CGPoint(x: x + side * 22, y: c.y - 58))
      ctx.addLine(to: CGPoint(x: x, y: c.y - 58))
      ctx.addLine(to: CGPoint(x: x, y: c.y + 58))
      ctx.addLine(to: CGPoint(x: x + side * 22, y: c.y + 58))
      ctx.strokePath()
      ctx.restoreGState()
    }
    fillCircle(ctx, c, 19, accent.color)
  default:  // signal bars, tallest lit
    let bars: [(CGFloat, CGFloat)] = [(-66, 48), (0, 82), (66, 116)]
    for (i, bar) in bars.enumerated() {
      fillRounded(ctx, CGRect(x: c.x + bar.0 - 13, y: c.y + 58 - bar.1, width: 26, height: bar.1), 13,
        i == 2 ? accent.color : ink)
    }
  }
}

/// Draws one avatar tile: deep slate, faint accent bloom, flat bot mark.
func render(index: Int, accent: Accent) -> CGImage {
  let ctx = CGContext(
    data: nil, width: size, height: size, bitsPerComponent: 8, bytesPerRow: size * 4,
    space: space, bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
  ctx.translateBy(x: 0, y: CGFloat(size))
  ctx.scaleBy(x: 1, y: -1)
  ctx.setAllowsAntialiasing(true)
  ctx.interpolationQuality = .high

  let s = CGFloat(size)
  let tile = CGRect(x: 0, y: 0, width: s, height: s)
  let radius = s * 0.22

  // Deep slate base.
  ctx.saveGState()
  roundedRect(ctx, tile, radius)
  ctx.clip()
  let base = CGGradient(colorsSpace: space, colors: [
    CGColor(srgbRed: 0.102, green: 0.110, blue: 0.157, alpha: 1),
    CGColor(srgbRed: 0.047, green: 0.051, blue: 0.086, alpha: 1),
  ] as CFArray, locations: [0, 1])!
  ctx.drawLinearGradient(base, start: CGPoint(x: s / 2, y: 0), end: CGPoint(x: s / 2, y: s), options: [])

  // Faint accent bloom in the lower-right corner; keeps the tile calm.
  let bloom = CGGradient(colorsSpace: space, colors: [accent.alpha(0.16), accent.alpha(0.0)] as CFArray, locations: [0, 1])!
  ctx.drawRadialGradient(bloom, startCenter: CGPoint(x: s * 0.82, y: s * 0.92), startRadius: 0,
    endCenter: CGPoint(x: s * 0.82, y: s * 0.92), endRadius: s * 0.75, options: [])
  ctx.restoreGState()

  // Hairline border.
  strokeRounded(ctx, CGRect(x: 2, y: 2, width: s - 4, height: s - 4), radius,
    CGColor(srgbRed: 1, green: 1, blue: 1, alpha: 0.07), 3)

  drawMark(ctx, index: index, accent: accent)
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
    try (contents + "\n").write(to: imageset.appendingPathComponent("Contents.json"), atomically: true, encoding: .utf8)
  }
  print("rendered \(id) (\(accents[index].name))")
}
print("done: 20 bot avatars")
