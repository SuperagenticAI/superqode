import AppKit
import SwiftUI

/// Inline preview card for validated image artifacts produced during a Mac coding turn.
struct InlineArtifactImageView: View {
  @EnvironmentObject var app: Workspace
  let data: [String: Any]
  @State private var image: NSImage?
  @State private var rawData: Data?
  @State private var loading = false
  @State private var error = ""
  @State private var showFull = false

  private var artifactID: String { string(data, "id") }
  private var filename: String { string(data, "filename", "image.png") }
  private var title: String { string(data, "title", filename) }
  private var width: Int { data["width"] as? Int ?? 0 }
  private var height: Int { data["height"] as? Int ?? 0 }
  private var byteSize: Int { data["byte_size"] as? Int ?? 0 }

  private var aspectRatio: CGFloat {
    guard width > 0, height > 0 else { return 4.0 / 3.0 }
    return min(max(CGFloat(width) / CGFloat(height), 0.5), 2.4)
  }

  private func loadImage() async {
    guard !artifactID.isEmpty, app.connected, !loading else { return }
    loading = true
    error = ""
    defer { loading = false }
    do {
      let res = try await app.engine.call("artifacts.read", ["id": artifactID]) as? [String: Any] ?? [:]
      let b64 = string(res, "data_base64")
      guard let decoded = Data(base64Encoded: b64), let loaded = NSImage(data: decoded) else {
        error = "Preview unavailable"
        return
      }
      rawData = decoded
      image = loaded
    } catch {
      self.error = error.localizedDescription
    }
  }

  private func saveImage() {
    guard let rawData else { return }
    let panel = NSSavePanel()
    panel.nameFieldStringValue = filename
    if panel.runModal() == .OK, let url = panel.url {
      try? rawData.write(to: url, options: .atomic)
    }
  }

  private func copyImage() {
    guard let image else { return }
    let pb = NSPasteboard.general
    pb.clearContents()
    pb.writeObjects([image])
    app.notice = "Copied \(filename) to clipboard."
  }

  private func useInNextMessage() {
    guard let rawData else { return }
    let tempURL = FileManager.default.temporaryDirectory
      .appendingPathComponent("sq-artifact-\(artifactID)-\(filename)")
    do {
      try rawData.write(to: tempURL, options: .atomic)
      app.perform {
        let staged = try await app.engine.call("images.stage", ["path": tempURL.path]) as? [String: Any] ?? [:]
        if !string(staged, "id").isEmpty {
          app.imageAttachments.append(staged)
          app.notice = "Attached \(filename) to the next message."
        }
      }
    } catch {
      app.notice = "Could not attach image: \(error.localizedDescription)"
    }
  }

  var body: some View {
    VStack(alignment: .leading, spacing: 8) {
      ZStack {
        RoundedRectangle(cornerRadius: 8)
          .fill(Color.primary.opacity(0.04))
          .aspectRatio(aspectRatio, contentMode: .fit)
          .frame(maxWidth: 420, maxHeight: 300)
        if let image {
          Image(nsImage: image)
            .resizable()
            .scaledToFit()
            .frame(maxWidth: 420, maxHeight: 300)
            .clipShape(RoundedRectangle(cornerRadius: 8))
            .onTapGesture { showFull = true }
            .help("Click to preview full size")
        } else if loading {
          ProgressView("Loading preview…").controlSize(.small)
        } else {
          VStack(spacing: 6) {
            Image(systemName: "photo").font(.title2).foregroundStyle(.secondary)
            Text(error.isEmpty ? "Preview unavailable" : error)
              .font(.caption).foregroundStyle(.secondary).multilineTextAlignment(.center)
            Button("Retry") { Task { await loadImage() } }
              .buttonStyle(.bordered).controlSize(.mini)
          }.padding(12)
        }
      }
      HStack(spacing: 10) {
        VStack(alignment: .leading, spacing: 2) {
          Text(title).font(.caption.weight(.medium)).lineLimit(1)
          if width > 0 && height > 0 {
            Text("\(width) × \(height) · \(ByteCountFormatter.string(fromByteCount: Int64(byteSize), countStyle: .file))")
              .font(.caption2).foregroundStyle(.secondary)
          }
        }
        Spacer(minLength: 8)
        Button("Save…") { saveImage() }.disabled(rawData == nil).controlSize(.small)
        Button("Copy") { copyImage() }.disabled(image == nil).controlSize(.small)
        Button("Use in next message") { useInNextMessage() }.disabled(rawData == nil).controlSize(.small)
      }
    }
    .padding(10)
    .frame(maxWidth: 460, alignment: .leading)
    .outlinedSurface(radius: 10)
    .task(id: artifactID) { await loadImage() }
    .sheet(isPresented: $showFull) {
      VStack(spacing: 12) {
        HStack {
          Text(title).font(.headline)
          Spacer()
          Button("Save…") { saveImage() }
          Button("Done") { showFull = false }.keyboardShortcut(.cancelAction)
        }
        if let image {
          Image(nsImage: image)
            .resizable()
            .scaledToFit()
            .frame(maxWidth: 900, maxHeight: 680)
        }
      }
      .padding(16)
    }
  }
}
