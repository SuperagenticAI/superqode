import SwiftUI
import UniformTypeIdentifiers
import WebKit

/// A non-persistent HTML preview. Neither file access nor page scripts are enabled.
struct DeskPreview: View {
  @EnvironmentObject var app: Workspace
  @State private var file = ""
  @State private var html = ""
  @State private var selected = ""
  @State private var before = ""
  @State private var message = ""
  @State private var widths = [390, 1024]
  var body: some View {
    VStack(alignment: .leading, spacing: 12) {
      Text(
        "Choose tracked HTML with inline styles. Click an element to pin it. Scripts and network resources are blocked. Form values are hidden."
      )
      HStack {
        Button("Choose HTML…") {
          let panel = NSOpenPanel()
          panel.allowedContentTypes = [.html]
          if panel.runModal() == .OK, let url = panel.url {
            let prefix = string(app.project, "path") + "/"
            guard url.path.hasPrefix(prefix) else {
              message = "Select a file in this project."
              return
            }
            file = String(url.path.dropFirst(prefix.count))
            selected = ""
            before = ""
            load()
          }
        }
        if !file.isEmpty {
          Button("Compare after edit") {
            before = html
            load()
          }
          Button("Save element check") { check(true) }.disabled(selected.isEmpty)
          Button("Recheck") { check(false) }.disabled(selected.isEmpty)
        }
      }
      Text(message).font(.callout).textSelection(.enabled)
      Text(selected).font(.caption.monospaced()).textSelection(.enabled)
      if !html.isEmpty {
        ForEach(widths, id: \.self) { w in
          Text("\(w) pt").font(.headline)
          ScrollView(.horizontal) {
            HStack(alignment: .top) {
              if !before.isEmpty { pane("Before", before, w) }
              pane(before.isEmpty ? "Current" : "After", html, w)
            }
          }
        }
      }
    }
  }
  func pane(_ title: String, _ content: String, _ width: Int) -> some View {
    VStack(alignment: .leading) {
      Text(title)
      let factor = min(1.0, (before.isEmpty ? 560.0 : 275.0) / Double(width))
      PinnedPage(content: content, selected: $selected)
        .frame(width: CGFloat(width), height: CGFloat(300 / factor))
        .scaleEffect(factor, anchor: .topLeading)
        .frame(width: CGFloat(width) * factor, height: 300, alignment: .topLeading).clipped()
    }
  }
  func load() {
    Task {
      do {
        let row =
          try await app.engine.call("desk.html", ["project": app.projectID, "file": file])
          as? [String: Any] ?? [:]
        html = string(row, "html")
        message = file
      } catch {
        message = error.localizedDescription
        html = ""
      }
    }
  }
  func check(_ save: Bool) {
    Task {
      do {
        let row =
          try await app.engine.call(
            "desk.check",
            ["project": app.projectID, "file": file, "selector": selected, "confirm": save])
          as? [String: Any] ?? [:]
        message =
          (row["matched"] as? Bool == true ? "Found" : "Missing") + " · "
          + String(string(row, "revision").prefix(10))
      } catch { message = error.localizedDescription }
    }
  }
}

private struct PinnedPage: NSViewRepresentable {
  let content: String
  @Binding var selected: String
  final class Coordinator: NSObject, WKScriptMessageHandler, WKNavigationDelegate {
    var binding: Binding<String>
    var content = ""
    init(_ binding: Binding<String>) { self.binding = binding }
    func userContentController(
      _ controller: WKUserContentController, didReceive message: WKScriptMessage
    ) {
      if let selector = message.body as? String, selector.count < 800 {
        binding.wrappedValue = selector
      }
    }
    func webView(
      _ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
      decisionHandler: @escaping (WKNavigationActionPolicy) -> Void
    ) {
      decisionHandler(
        action.request.url?.absoluteString == "about:blank" && action.navigationType == .other
          ? .allow : .cancel)
    }
  }
  func makeCoordinator() -> Coordinator { Coordinator($selected) }
  func makeNSView(context: Context) -> WKWebView {
    let c = WKWebViewConfiguration()
    c.websiteDataStore = .nonPersistent()
    c.defaultWebpagePreferences.allowsContentJavaScript = false
    c.userContentController.add(context.coordinator, contentWorld: .defaultClient, name: "pin")
    let source = """
      document.querySelectorAll("input,textarea,select,[contenteditable]").forEach(e=>{ e.value=""; e.removeAttribute("value"); e.removeAttribute("placeholder"); e.textContent=""; e.disabled=true; });
      document.addEventListener("click",event=>{
        event.stopPropagation();event.preventDefault();
        let path=[];
        for(let node=event.target;node;node=node.parentElement){
          let n=1;
          for(let p=node.previousElementSibling;p;p=p.previousElementSibling)if(p.localName===node.localName)n++;
          path.unshift(node.localName+":nth-of-type("+n+")");
        }
        event.target.style.outline="3px solid #00a890";
        window.webkit.messageHandlers.pin.postMessage(path.join(">"));
      },true);
      """
    c.userContentController.addUserScript(
      WKUserScript(
        source: source, injectionTime: .atDocumentEnd, forMainFrameOnly: true, in: .defaultClient))
    let web = WKWebView(frame: .zero, configuration: c)
    web.navigationDelegate = context.coordinator
    return web
  }
  func updateNSView(_ web: WKWebView, context: Context) {
    guard context.coordinator.content != content else { return }
    context.coordinator.content = content
    web.loadHTMLString(
      "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; style-src 'unsafe-inline'; connect-src 'none'; form-action 'none'; base-uri 'none'\"><style>input,textarea,select,[contenteditable]{visibility:hidden!important}</style>"
        + content, baseURL: nil)
  }
}
