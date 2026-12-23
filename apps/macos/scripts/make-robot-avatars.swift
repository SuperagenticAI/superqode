import AppKit
import CoreGraphics
import ImageIO
import UniformTypeIdentifiers

// Generates the 21 bundled Superagent bot avatars. Filled-block marks: a solid
// brand-accent tile carrying chunky soft-white blocks with exactly one deep-ink
// block per mark. No strokes, no thin lines — every shape is a filled rounded
// block so the set stays legible at 20 pt. Accents come from the SuperQode
// brand family (purple #7C1FE8, pink #E9198C, orange #FFA400) plus companions.
// Ids stay "robot-01"..."robot-21" so existing agents keep their face;
// robot-21 is the terminal-prompt coding mark (picker opt-in only).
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
  Accent(name: "terminal", r: 0.043, g: 0.545, b: 0.325),
]

let size = 512
let space = CGColorSpace(name: CGColorSpace.sRGB)!
let ink = CGColor(srgbRed: 0.972, green: 0.976, blue: 0.990, alpha: 1)  // soft white blocks
let dark = CGColor(srgbRed: 0.086, green: 0.094, blue: 0.133, alpha: 1)  // deep-ink block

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

/// A filled rounded bar rotated around its own center (for diagonal marks).
func fillRotatedBar(_ ctx: CGContext, center: CGPoint, width: CGFloat, height: CGFloat, angle: CGFloat, color: CGColor) {
  ctx.saveGState()
  ctx.translateBy(x: center.x, y: center.y)
  ctx.rotate(by: angle)
  fillRounded(ctx, CGRect(x: -width / 2, y: -height / 2, width: width, height: height), width / 2, color)
  ctx.restoreGState()
}

func fillCircle(_ ctx: CGContext, _ center: CGPoint, _ radius: CGFloat, _ color: CGColor) {
  ctx.saveGState()
  ctx.setFillColor(color)
  ctx.fillEllipse(in: CGRect(x: center.x - radius, y: center.y - radius, width: radius * 2, height: radius * 2))
  ctx.restoreGState()
}



/// One filled-block bot mark. Every shape is a filled rounded block centered
/// on (256, 256); soft white carries the form and exactly one deep-ink block
/// gives each mark its spark, so the set reads as a family.
func drawMark(_ ctx: CGContext, index: Int, accent: Accent) {
  let c = CGPoint(x: 256, y: 256)

  switch index {
  case 0:  // twin block eyes + status block
    fillRounded(ctx, CGRect(x: c.x - 98, y: c.y - 56, width: 78, height: 78), 22, ink)
    fillRounded(ctx, CGRect(x: c.x + 20, y: c.y - 56, width: 78, height: 78), 22, ink)
    fillRounded(ctx, CGRect(x: c.x - 16, y: c.y + 58, width: 32, height: 32), 9, dark)
  case 1:  // tall capsule pair, right one inked
    fillRounded(ctx, CGRect(x: c.x - 74, y: c.y - 58, width: 46, height: 116), 23, ink)
    fillRounded(ctx, CGRect(x: c.x + 28, y: c.y - 58, width: 46, height: 116), 23, dark)
  case 2:  // visor bar with inked segment
    fillRounded(ctx, CGRect(x: c.x - 114, y: c.y - 28, width: 228, height: 56), 28, ink)
    fillRounded(ctx, CGRect(x: c.x + 46, y: c.y - 28, width: 68, height: 56), 28, dark)
  case 3:  // split visor, inked pixel in the gap
    fillRounded(ctx, CGRect(x: c.x - 114, y: c.y - 28, width: 96, height: 56), 24, ink)
    fillRounded(ctx, CGRect(x: c.x + 18, y: c.y - 28, width: 96, height: 56), 24, ink)
    fillRounded(ctx, CGRect(x: c.x - 14, y: c.y - 14, width: 28, height: 28), 8, dark)
  case 4:  // pixel pair, right one inked
    fillRounded(ctx, CGRect(x: c.x - 96, y: c.y - 36, width: 72, height: 72), 20, ink)
    fillRounded(ctx, CGRect(x: c.x + 24, y: c.y - 36, width: 72, height: 72), 20, dark)
  case 5:  // block frame, inked core
    fillRounded(ctx, CGRect(x: c.x - 88, y: c.y - 88, width: 176, height: 176), 48, ink)
    fillRounded(ctx, CGRect(x: c.x - 58, y: c.y - 58, width: 116, height: 116), 32, accent.color)
    fillRounded(ctx, CGRect(x: c.x - 28, y: c.y - 28, width: 56, height: 56), 16, dark)
  case 6:  // twin blocks, left one inked
    fillRounded(ctx, CGRect(x: c.x - 100, y: c.y - 38, width: 76, height: 76), 22, dark)
    fillRounded(ctx, CGRect(x: c.x + 24, y: c.y - 38, width: 76, height: 76), 22, ink)
  case 7:  // diagonal block slash pair
    fillRotatedBar(ctx, center: CGPoint(x: c.x - 52, y: c.y), width: 38, height: 156, angle: 0.36, color: ink)
    fillRotatedBar(ctx, center: CGPoint(x: c.x + 52, y: c.y), width: 38, height: 156, angle: 0.36, color: dark)
  case 8:  // half-disc sunrise + inked pixel
    ctx.saveGState()
    ctx.addRect(CGRect(x: c.x - 90, y: c.y - 90, width: 180, height: 90))
    ctx.clip()
    fillCircle(ctx, c, 82, ink)
    ctx.restoreGState()
    fillRounded(ctx, CGRect(x: c.x - 19, y: c.y + 26, width: 38, height: 38), 11, dark)
  case 9:  // block ellipsis, middle inked
    fillRounded(ctx, CGRect(x: c.x - 98, y: c.y - 25, width: 50, height: 50), 15, ink)
    fillRounded(ctx, CGRect(x: c.x - 25, y: c.y - 25, width: 50, height: 50), 15, dark)
    fillRounded(ctx, CGRect(x: c.x + 48, y: c.y - 25, width: 50, height: 50), 15, ink)
  case 10:  // logo-frame echo: block frame + inked eyes
    fillRounded(ctx, CGRect(x: c.x - 102, y: c.y - 80, width: 204, height: 160), 44, ink)
    fillRounded(ctx, CGRect(x: c.x - 76, y: c.y - 54, width: 152, height: 108), 30, accent.color)
    fillRounded(ctx, CGRect(x: c.x - 58, y: c.y - 20, width: 40, height: 40), 12, dark)
    fillRounded(ctx, CGRect(x: c.x + 18, y: c.y - 20, width: 40, height: 40), 12, dark)
  case 11:  // scan bars + inked cursor block
    fillRounded(ctx, CGRect(x: c.x - 100, y: c.y - 66, width: 200, height: 38), 19, ink)
    fillRounded(ctx, CGRect(x: c.x - 100, y: c.y - 8, width: 126, height: 38), 19, ink)
    fillRounded(ctx, CGRect(x: c.x + 52, y: c.y - 10, width: 44, height: 44), 13, dark)
  case 12:  // offset blocks (asymmetric, calm)
    fillRounded(ctx, CGRect(x: c.x - 94, y: c.y - 72, width: 66, height: 66), 19, ink)
    fillRounded(ctx, CGRect(x: c.x + 28, y: c.y + 6, width: 66, height: 66), 19, dark)
  case 13:  // block plus, inked core
    fillRounded(ctx, CGRect(x: c.x - 76, y: c.y - 23, width: 152, height: 46), 20, ink)
    fillRounded(ctx, CGRect(x: c.x - 23, y: c.y - 76, width: 46, height: 152), 20, ink)
    fillRounded(ctx, CGRect(x: c.x - 18, y: c.y - 18, width: 36, height: 36), 10, dark)
  case 14:  // corner-pixel block
    fillRounded(ctx, CGRect(x: c.x - 76, y: c.y - 62, width: 152, height: 152), 38, ink)
    fillRounded(ctx, CGRect(x: c.x + 34, y: c.y - 92, width: 58, height: 58), 17, dark)
  case 15:  // quad grid, one cell inked
    for (dx, dy) in [(-46.0, -46.0), (46.0, -46.0), (-46.0, 46.0), (46.0, 46.0)] {
      let lit = dx > 0 && dy < 0
      fillRounded(ctx, CGRect(x: c.x + dx - 33, y: c.y + dy - 33, width: 66, height: 66), 18,
        lit ? dark : ink)
    }
  case 16:  // block planet: white ring, inked core
    fillCircle(ctx, c, 86, ink)
    fillCircle(ctx, c, 54, accent.color)
    fillCircle(ctx, c, 26, dark)
  case 17:  // half-inked block
    fillRounded(ctx, CGRect(x: c.x - 76, y: c.y - 76, width: 152, height: 152), 38, ink)
    ctx.saveGState()
    ctx.addRect(CGRect(x: c.x, y: c.y - 80, width: 84, height: 160))
    ctx.clip()
    fillRounded(ctx, CGRect(x: c.x - 76, y: c.y - 76, width: 152, height: 152), 38, dark)
    ctx.restoreGState()
  case 18:  // block brackets + inked pixel
    for side in [-1.0, 1.0] {
      let x = c.x + side * 96
      let vx = side < 0 ? x : x - 30
      fillRounded(ctx, CGRect(x: vx, y: c.y - 72, width: 30, height: 144), 14, ink)
      let sx = side < 0 ? x : x - 56
      fillRounded(ctx, CGRect(x: sx, y: c.y - 72, width: 56, height: 30), 14, ink)
      fillRounded(ctx, CGRect(x: sx, y: c.y + 42, width: 56, height: 30), 14, ink)
    }
    fillRounded(ctx, CGRect(x: c.x - 19, y: c.y - 19, width: 38, height: 38), 11, dark)
  case 20:  // terminal prompt: filled chevron + inked cursor block
    fillRotatedBar(ctx, center: CGPoint(x: c.x - 20, y: c.y + 42), width: 42, height: 150, angle: 0.98, color: ink)
    fillRotatedBar(ctx, center: CGPoint(x: c.x - 20, y: c.y - 42), width: 42, height: 150, angle: -0.98, color: ink)
    fillRounded(ctx, CGRect(x: c.x + 36, y: c.y - 84, width: 72, height: 34), 10, dark)
  default:  // signal blocks, tallest inked
    let bars: [(CGFloat, CGFloat)] = [(-70, 74), (0, 114), (70, 154)]
    for (i, bar) in bars.enumerated() {
      fillRounded(ctx, CGRect(x: c.x + bar.0 - 21, y: c.y + 77 - bar.1, width: 42, height: bar.1), 20,
        i == 2 ? dark : ink)
    }
  }
}

/// Draws one avatar tile: a solid brand-accent block carrying the filled mark.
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

  // Solid accent tile — flat filled block, no gradient wash.
  fillRounded(ctx, tile, radius, accent.color)

  // Hairline border keeps the tile crisp on light and dark backgrounds.
  strokeRounded(ctx, CGRect(x: 2, y: 2, width: s - 4, height: s - 4), radius,
    CGColor(srgbRed: 1, green: 1, blue: 1, alpha: 0.14), 3)

  drawMark(ctx, index: index, accent: accent)
  return ctx.makeImage()!
}

func writePNG(_ image: CGImage, to url: URL) throws {
  let dest = CGImageDestinationCreateWithURL(url as CFURL, UTType.png.identifier as CFString, 1, nil)!
  CGImageDestinationAddImage(dest, image, nil)
  guard CGImageDestinationFinalize(dest) else { throw NSError(domain: "avatars", code: 1) }
}

for index in 0..<21 {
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
print("done: 21 bot avatars")
