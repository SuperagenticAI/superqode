import SwiftUI

/// An installed command can still need a login, an update, or a separate ACP adapter.
struct CodingCLI: Identifiable {
  let row: [String: Any]
  let route: [String: Any]
  let id: String
  let name: String
  let installed: Bool
  var signedIn: Bool { installed && row["cli_signed_in"] as? Bool == true }

  init(_ row: [String: Any]) {
    self.row = row
    route = row["route"] as? [String: Any] ?? [:]
    id = string(row, "id")
    name = id == "muse" ? "Muse Code" : string(row, "name", id)
    installed = row["cli_installed"] as? Bool ?? ConnectionHome.installed(row)
  }

  var isACP: Bool { string(route, "desktop_kind") == "acp" }
  private var adapter: String { string(row, "cli_adapter") }
  var transport: String { !adapter.isEmpty ? "Via ACP adapter" : isACP ? "Via ACP" : "Direct CLI" }
  var needsSetup: Bool { installed && route["available"] as? Bool != true }
  var status: String {
    if needsSetup {
      if !adapter.isEmpty { return "Adapter needed" }
      if ["grok-cli", "muse"].contains(id) { return "Check sign-in" }
      return "Check setup"
    }
    if id == "antigravity" && installed && !signedIn { return "Installed · Sign-in checked on use" }
    if isACP && installed { return "Installed · " + transport }
    return transport
  }
  var action: String {
    if !installed {
      return (route["install"] ?? row["install"]) is [String: Any] ? "Review install" : "Setup guide"
    }
    if needsSetup { return "Set up" }
    return isACP ? "ACP setup" : "Connect"
  }
  func matches(_ terms: [Substring]) -> Bool {
    let text = [name, id, string(row, "cli_command"), adapter, transport, status].joined(separator: " ")
    return terms.allSatisfy { text.localizedStandardContains(String($0)) }
  }
}

/// Sign-in is the only CLI state that earns an accent outline.
struct SignedInCLIOutline: ViewModifier {
  let signedIn: Bool
  @Environment(\.colorSchemeContrast) private var contrast

  func body(content: Content) -> some View {
    content.overlay {
      if signedIn {
        RoundedRectangle(cornerRadius: 8, style: .continuous)
          .strokeBorder(Brand.gradient, lineWidth: contrast == .increased ? 1.5 : 0.85)
          .opacity(contrast == .increased ? 1 : 0.72)
          .allowsHitTesting(false)
      }
    }
  }
}

private struct CodingCLIMark: View {
  let item: CodingCLI
  let size: CGFloat

  var body: some View {
    let identity = HarnessIdentity(item.route)
    if identity.assetName != nil || identity.iconKey == "muse" {
      HarnessIcon(identity: identity, size: size, framed: false)
    } else {
      Text(String(item.name.prefix(1)).uppercased()).font(.system(size: size * 0.4, weight: .semibold))
        .frame(width: size * 0.78, height: size * 0.78)
        .background(.primary.opacity(0.06), in: RoundedRectangle(cornerRadius: 6))
        .frame(width: size)
    }
  }
}

struct CodingCLIHeader: View {
  let item: CodingCLI
  @Environment(\.colorScheme) private var scheme

  var body: some View {
    HStack(spacing: 12) {
      CodingCLIMark(item: item, size: 56)
        .background(Color.qPanel, in: RoundedRectangle(cornerRadius: 13))
      VStack(alignment: .leading, spacing: 5) {
        Text(item.name).font(.title2.weight(.semibold)).accessibilityAddTraits(.isHeader)
        HStack(spacing: 8) {
          Label(item.transport, systemImage: item.isACP ? "link" : "terminal")
            .font(.callout.weight(.semibold)).foregroundStyle(Brand.textGradient(scheme))
          if !string(item.row, "cli_command").isEmpty {
            Text(string(item.row, "cli_command")).font(.callout.monospaced()).foregroundStyle(.secondary)
          }
        }
      }
      Spacer(minLength: 0)
    }
    .padding(14)
    .background(Brand.gradient.opacity(0.09), in: RoundedRectangle(cornerRadius: 14))
  }
}

struct CodingCLISections {
  let signedIn, installed, other: [CodingCLI]
  let searching: Bool

  init(menu: [String: Any], search: String) {
    let terms = search.split(whereSeparator: \.isWhitespace)
    let direct = menu["rows"] as? [[String: Any]] ?? []
    let agents = menu["acp_cli_rows"] as? [[String: Any]] ?? []
    func matches(_ rows: [[String: Any]]) -> [CodingCLI] {
      rows.map(CodingCLI.init).filter { $0.matches(terms) }.sorted {
        $0.name.localizedStandardCompare($1.name) == .orderedAscending
      }
    }
    let native = matches(direct)
    signedIn = native.filter(\.signedIn)
    installed = native.filter { $0.installed && !$0.signedIn }
    other = native.filter { !$0.installed } + matches(agents)
    searching = !terms.isEmpty
  }
}

struct CodingCLICatalog: View {
  struct Browsing {
    var search = ""
    var showInstalled = true
    var showOther = false
  }

  let menu: [String: Any]
  @Binding var browsing: Browsing
  let open: ([String: Any]) -> Void
  @State private var hovered: String?

  var body: some View {
    let sections = CodingCLISections(menu: menu, search: browsing.search)
    let noInstalled = sections.signedIn.isEmpty && sections.installed.isEmpty
    VStack(alignment: .leading, spacing: 16) {
      if sections.searching && noInstalled && sections.other.isEmpty {
        Text("No matching CLIs. Try another name or command.").foregroundStyle(.secondary)
      } else {
        if !sections.searching && noInstalled {
          Text("No direct CLI detected on this Mac. Tools that connect through ACP are listed separately below.")
            .font(.callout).foregroundStyle(.secondary)
        }
        group("Signed in", symbol: "person.crop.circle.badge.checkmark", rows: sections.signedIn)
        group("Installed on this Mac", symbol: "terminal", rows: sections.installed,
              disclosure: sections.searching ? nil : $browsing.showInstalled, id: "installed")
        group("Other CLIs", symbol: "arrow.down.circle", rows: sections.other,
              disclosure: sections.searching || noInstalled ? nil : $browsing.showOther, id: "other")
        Label("Installation and sign-in require your confirmation.", systemImage: "lock")
          .font(.callout).foregroundStyle(.secondary)
      }
    }
  }

  @ViewBuilder private func group(_ title: String, symbol: String, rows: [CodingCLI],
                                 disclosure: Binding<Bool>? = nil, id: String = "") -> some View {
    if !rows.isEmpty {
      let heading = HStack(spacing: 8) {
        Image(systemName: symbol).foregroundStyle(Brand.gradient)
        Text(title).font(.headline).accessibilityAddTraits(.isHeader)
        Text("\(rows.count)").monospacedDigit().foregroundStyle(.secondary)
        Spacer()
        if let disclosure {
          Image(systemName: disclosure.wrappedValue ? "chevron.down" : "chevron.right")
            .font(.callout).foregroundStyle(.secondary)
        }
      }.frame(minHeight: 30)
      VStack(alignment: .leading, spacing: 7) {
        if let disclosure {
          nativeButton("connect.cli." + id, action: { disclosure.wrappedValue.toggle() }, padded: false,
                       title: "\(title), \(rows.count), \(disclosure.wrappedValue ? "expanded" : "collapsed")") {
            heading
          }
        } else {
          heading
        }
        if disclosure?.wrappedValue != false {
          if id == "other" || rows.contains(where: \.isACP) {
            let direct = rows.filter { !$0.isACP }
            if !direct.isEmpty { grid(direct) }
            let acp = rows.filter(\.isACP)
            if !acp.isEmpty {
              Text("Via ACP").font(.subheadline.weight(.semibold)).padding(.top, 6)
              Text("These tools use Agent Client Protocol. Some also need a separate adapter.")
                .font(.callout).foregroundStyle(.secondary)
              grid(acp)
            }
          } else {
            grid(rows)
          }
        } else {
          Text(rows.prefix(4).map(\.name).joined(separator: ", ") + (rows.count > 4 ? " and more" : "")
            + (rows.contains(where: \.isACP) ? " · Includes ACP" : ""))
            .font(.callout).foregroundStyle(.secondary)
        }
      }
    }
  }

  private func grid(_ rows: [CodingCLI]) -> some View {
    // Key each grid by its members so a move between sections retires the old AppKit controls.
    LazyVGrid(columns: [GridItem(.adaptive(minimum: 315), spacing: 18)], spacing: rows.first?.signedIn == true ? 8 : 2) {
      ForEach(rows) { item in
        nativeButton("connect.row." + item.id, action: { open(item.row) }, padded: false,
                     title: [item.name, item.status, item.action].joined(separator: ", ")) {
          HStack(spacing: 9) {
            CodingCLIMark(item: item, size: 36)
            VStack(alignment: .leading, spacing: 3) {
              Text(item.name).font(.body.weight(.semibold)).fixedSize(horizontal: false, vertical: true)
              HStack(spacing: 5) {
                if item.installed {
                  Circle().fill(item.needsSetup ? Color.orange : item.signedIn ? .green : .secondary)
                    .frame(width: 6, height: 6)
                }
                Text(item.status).font(.callout).foregroundStyle(.secondary)
              }
            }
            Spacer(minLength: 0)
            Text(item.action).font(.callout).foregroundStyle(.secondary)
            Image(systemName: "chevron.right").font(.caption).foregroundStyle(.secondary)
          }
          .padding(.leading, 6).padding(.trailing, item.signedIn ? 12 : 6).padding(.vertical, 10)
          .background(.primary.opacity(hovered == item.id ? 0.06 : 0), in: RoundedRectangle(cornerRadius: 8))
          .modifier(SignedInCLIOutline(signedIn: item.signedIn))
        }.onHover { inside in
          if inside { hovered = item.id } else if hovered == item.id { hovered = nil }
        }
      }
    }.id(rows.map(\.id))
  }
}
