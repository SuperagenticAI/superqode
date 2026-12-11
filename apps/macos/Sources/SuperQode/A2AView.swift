import AppKit
import SwiftUI

struct A2AAgentCard: Decodable, Equatable {
  struct Interface: Decodable, Equatable, Identifiable {
    var id: String { "\(protocolBinding)-\(protocolVersion)-\(url)" }
    let url: String
    let protocolBinding: String
    let protocolVersion: String
  }

  struct Provider: Decodable, Equatable {
    let url: String?
    let organization: String?
  }

  struct Capabilities: Decodable, Equatable {
    let streaming: Bool?
    let pushNotifications: Bool?
    let extensions: [ExtensionDeclaration]?

    init(streaming: Bool?, pushNotifications: Bool?, extensions: [ExtensionDeclaration]? = nil) {
      self.streaming = streaming
      self.pushNotifications = pushNotifications
      self.extensions = extensions
    }
  }

  struct ExtensionDeclaration: Decodable, Equatable {
    let uri: String
    let description: String?
    let required: Bool?
  }

  struct Skill: Decodable, Equatable, Identifiable {
    let id: String
    let name: String
    let description: String
    let tags: [String]?
    let examples: [String]?
  }

  let name: String
  let description: String
  let version: String
  let documentationUrl: String?
  let provider: Provider?
  let capabilities: Capabilities?
  let supportedInterfaces: [Interface]?
  let skills: [Skill]

  static let fallback = A2AAgentCard(
    name: "SuperQode",
    description: "Design a Software Factory, validate its spec, and audit submitted evidence over A2A. Free keyless trial (10 req/min, single-turn, no repository access, no code execution, no release authorization). Run protected SuperGauge verification locally in Factory Studio or contact hello@super-agentic.ai.",
    version: "1.2",
    documentationUrl: "https://github.com/SuperagenticAI/superqode",
    provider: Provider(url: "https://super-agentic.ai", organization: "Superagentic AI"),
    capabilities: Capabilities(streaming: true, pushNotifications: false),
    supportedInterfaces: [
      Interface(url: "https://a2a.superqode.dev", protocolBinding: "JSONRPC", protocolVersion: "1.0"),
      Interface(url: "https://a2a.superqode.dev", protocolBinding: "JSONRPC", protocolVersion: "0.3"),
      Interface(url: "https://a2a.superqode.dev", protocolBinding: "HTTP+JSON", protocolVersion: "1.0"),
    ],
    skills: [
      Skill(
        id: "factory-blueprint",
        name: "Software Factory Blueprint",
        description: "Design a 7-layer, schema-validated .superqode/factory.yaml Software Factory blueprint (Issue-to-PR default, Amp Ship-to-Main, Parallel Security + QA, or 7-Stage Full Loop) with optional separate review harness, local setup checklist, and template evaluator scaffold ready to open as a draft in Factory Studio.",
        tags: ["software-factory", "workflow", "blueprint", "coding", "ci-cd"],
        examples: [
          "Design an Issue-to-PR software factory for a Python FastAPI repo with a human spec gate and a separate review harness.",
          "Design an Amp-style Ship-to-Main software factory for a Python FastAPI repo with Claude Sonnet 4.6.",
        ]
      ),
      Skill(
        id: "factory-validate",
        name: "Factory Spec Validator & Governance Audit",
        description: "Statically validate a .superqode/factory.yaml definition across the 7 factory layers for schema errors, stage dependency cycles, permission leaks, missing pinned SuperGauge evaluators, and release-authority governance gaps.",
        tags: ["software-factory", "validation", "governance", "security", "supergauge"],
        examples: [
          "Validate this .superqode/factory.yaml for missing protected evaluators and stage cycles.",
        ]
      ),
      Skill(
        id: "supergauge-audit",
        name: "SuperGauge Quality & Diff Integrity Audit",
        description: "Independent non-authorizing static audit using SuperGauge checker-v0.2.0: audit a submitted Agent Quality Record (L1-L4 conformance and RFC 0005 mechanical integrity) or inspect a unified git diff for test tampering, CI check bypasses, credential leaks, migration hazards, and sensitive blast radius.",
        tags: ["supergauge", "verification", "audit", "code-review", "testing"],
        examples: [
          "Audit this unified git diff for deleted or skipped tests, CI bypasses, and merge risk.",
        ]
      ),
      Skill(
        id: "harness-shortlist",
        name: "Harness Shortlist",
        description: "Search the curated Harness Hub for third-party coding agents and harnesses matching stated constraints. Returns a ranked catalogue shortlist with licence and setup details.",
        tags: ["harness", "recommendation", "evaluation", "coding-agent"],
        examples: [
          "Recommend open-source coding harnesses with ACP support for Python and TypeScript.",
        ]
      ),
    ]
  )
}

private enum A2ACallTarget: String, CaseIterable, Identifiable {
  case direct = "Direct (Free Trial)"
  case foundry = "Microsoft Foundry"
  case gemini = "Gemini Enterprise"
  case a2aMarket = "A2A Market"

  var id: String { rawValue }
}

struct A2AView: View {
  @EnvironmentObject var app: Workspace

  private struct BlueprintImport {
    let yaml: String
    let projectID: String
    let confirmation: FactoryStudioLibrary.BlueprintReplacement
  }

  private static let cardURLString = "https://superqode.dev/.well-known/agent-card.json"
  private static let endpointURLString = "https://a2a.superqode.dev"
  private static let a2aMarketURLString = "https://a2amarket.io/agents/superqode"
  private static let a2aMarketGatewayString = "https://a2amarket.io/a2a/superqode"
  private static let foundryGuideURLString = "https://super-agentic.ai/resources/super-posts/superqode-a2a-in-microsoft-foundry"
  private static let geminiGuideURLString = "https://docs.cloud.google.com/gemini/enterprise/docs/register-and-manage-an-a2a-agent"
  private static let superGaugeSpecURLString = "https://github.com/SuperagenticAI/supergauge"

  @State private var card: A2AAgentCard = .fallback
  @State private var rawCardJSON: String = ""
  @State private var cardLoadedLive = false
  @State private var loadingCard = false
  @State private var cardError = ""
  @State private var showRawJSON = false

  @State private var callTarget: A2ACallTarget = .direct
  @State private var testPrompt = "Design an Issue-to-PR software factory for a Python FastAPI repo with a human spec gate and a separate review harness."
  @State private var invoking = false
  @State private var liveResponse = ""
  @State private var liveBlueprintYAML = ""
  @State private var pendingBlueprint: BlueprintImport?
  @State private var importingBlueprint = false
  @State private var liveMeta = ""
  @State private var liveError = ""
  @State private var copiedID = ""

  var body: some View {
    ScrollView {
      VStack(alignment: .leading, spacing: 24) {
        headerSection
        SuperGaugeA2AView()
        platformsSection
        agentCardSection
        skillsSection
        howToCallSection
      }
      .padding(28)
      .frame(maxWidth: 1120, alignment: .leading)
    }
    .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
    .task {
      await fetchAgentCard()
    }
    .onChange(of: app.projectID) { _, _ in pendingBlueprint = nil }
    .confirmationDialog(
      "Replace current Factory Studio draft?",
      isPresented: Binding(
        get: { pendingBlueprint != nil },
        set: { if !$0 { pendingBlueprint = nil } }
      ),
      titleVisibility: .visible,
      presenting: pendingBlueprint
    ) { pending in
      Button("Replace Draft", role: .destructive) {
        openBlueprintDraft(pending.yaml, projectID: pending.projectID, confirmation: pending.confirmation)
      }
      Button("Cancel", role: .cancel) {}
    } message: { _ in
      Text("This project already has a Factory draft or saved definition. The A2A blueprint will open as an unsaved draft for review.")
    }
  }

  private var headerSection: some View {
    HStack(alignment: .top, spacing: 16) {
      BrandMark().frame(width: 44, height: 44)
      VStack(alignment: .leading, spacing: 6) {
        HStack(spacing: 10) {
          Text("SuperQode A2A")
            .font(.system(size: 28, weight: .semibold))
          statusBadge
        }
        Text(card.description)
          .font(.callout)
          .foregroundStyle(.secondary)
          .fixedSize(horizontal: false, vertical: true)
      }
      Spacer(minLength: 12)
      HStack(spacing: 8) {
        Button {
          copyToClipboard(Self.cardURLString, id: "card-url")
        } label: {
          Label(copiedID == "card-url" ? "Copied URL" : "Copy Card URL", systemImage: copiedID == "card-url" ? "checkmark" : "doc.on.doc")
        }
        .controlSize(.regular)

        if let url = URL(string: Self.cardURLString) {
          Link(destination: url) {
            Label("Open Agent Card", systemImage: "arrow.up.right.square")
          }
          .buttonStyle(.bordered)
        }

        Button {
          Task { await fetchAgentCard() }
        } label: {
          if loadingCard {
            ProgressView().controlSize(.small)
          } else {
            Image(systemName: "arrow.clockwise")
          }
        }
        .help("Refresh live Agent Card from superqode.dev")
        .disabled(loadingCard)
      }
    }
  }

  private var statusBadge: some View {
    HStack(spacing: 6) {
      Circle()
        .fill(cardLoadedLive ? Color.green : Color.orange)
        .frame(width: 7, height: 7)
      Text(cardLoadedLive ? "LIVE CARD v\(card.version)" : "BUILT-IN v\(card.version)")
        .font(.system(size: 11, weight: .semibold, design: .monospaced))
    }
    .padding(.horizontal, 9)
    .padding(.vertical, 4)
    .background((cardLoadedLive ? Color.green : Color.orange).opacity(0.12), in: Capsule())
  }

  private var platformsSection: some View {
    VStack(alignment: .leading, spacing: 12) {
      Text("DIRECTORIES & ENTERPRISE PLATFORMS")
        .font(.system(size: 11, weight: .bold, design: .monospaced))
        .tracking(1.5)
        .foregroundStyle(.secondary)

      LazyVGrid(columns: [GridItem(.adaptive(minimum: 320), spacing: 14)], spacing: 14) {
        platformCard(
          logoName: "Logo-microsoft-foundry",
          title: "Microsoft Foundry",
          badge: "KEYLESS TRIAL · AUTH NONE",
          badgeColor: Color(red: 0.0, green: 0.47, blue: 0.83),
          description: "Connect SuperQode as a remote A2A tool with Authentication set to None. Foundry runs a single text turn across all v\(card.version) Software Factory and SuperGauge skills with no repository access.",
          endpointLabel: "Target A2A URL",
          endpointValue: Self.endpointURLString,
          copyID: "foundry-endpoint",
          primaryLinkTitle: "Foundry Setup Guide",
          primaryLinkURL: Self.foundryGuideURLString
        )

        platformCard(
          logoName: nil,
          systemIcon: "sparkles",
          title: "Gemini Enterprise",
          badge: "PILOT · SKIP & FINISH",
          badgeColor: Color(red: 0.16, green: 0.52, blue: 0.96),
          description: "Register https://a2a.superqode.dev in Gemini Enterprise using Skip & Finish (no static API key required). Pilot path — verify transport binding in your tenant.",
          endpointLabel: "Agent Endpoint",
          endpointValue: Self.endpointURLString,
          copyID: "gemini-endpoint",
          primaryLinkTitle: "Gemini Registration Docs",
          primaryLinkURL: Self.geminiGuideURLString
        )

        platformCard(
          logoName: "Logo-a2amarket",
          title: "A2A Market",
          badge: "OPEN DIRECTORY",
          badgeColor: Color(red: 0.78, green: 0.64, blue: 0.29),
          description: "Try free directly at a2a.superqode.dev first, or inspect the SuperQode Software Factory & SuperGauge listing on A2A Market (no repository access).",
          endpointLabel: "Gateway URL",
          endpointValue: Self.a2aMarketGatewayString,
          copyID: "market-gateway",
          primaryLinkTitle: "Open on A2A Market",
          primaryLinkURL: Self.a2aMarketURLString
        )
      }
    }
  }

  private func platformCard(
    logoName: String?,
    systemIcon: String? = nil,
    title: String,
    badge: String,
    badgeColor: Color,
    description: String,
    endpointLabel: String,
    endpointValue: String,
    copyID: String,
    primaryLinkTitle: String,
    primaryLinkURL: String
  ) -> some View {
    VStack(alignment: .leading, spacing: 14) {
      HStack(alignment: .center, spacing: 12) {
        if let logoName {
          Image(logoName)
            .resizable()
            .scaledToFit()
            .frame(width: 38, height: 38)
            .clipShape(RoundedRectangle(cornerRadius: 8))
        } else if let systemIcon {
          ZStack {
            RoundedRectangle(cornerRadius: 8)
              .fill(badgeColor.opacity(0.14))
              .frame(width: 38, height: 38)
            Image(systemName: systemIcon)
              .font(.system(size: 18, weight: .semibold))
              .foregroundStyle(badgeColor)
          }
        }
        VStack(alignment: .leading, spacing: 3) {
          Text(title)
            .font(.system(size: 17, weight: .semibold))
          Text(badge)
            .font(.system(size: 10, weight: .bold, design: .monospaced))
            .foregroundStyle(badgeColor)
        }
        Spacer(minLength: 0)
      }

      Text(description)
        .font(.callout)
        .foregroundStyle(.secondary)
        .fixedSize(horizontal: false, vertical: true)

      VStack(alignment: .leading, spacing: 4) {
        Text(endpointLabel.uppercased())
          .font(.system(size: 10, weight: .semibold, design: .monospaced))
          .foregroundStyle(.secondary)
        HStack(spacing: 8) {
          Text(endpointValue)
            .font(.system(size: 12, design: .monospaced))
            .textSelection(.enabled)
            .lineLimit(1)
            .truncationMode(.middle)
          Spacer(minLength: 4)
          Button {
            copyToClipboard(endpointValue, id: copyID)
          } label: {
            Image(systemName: copiedID == copyID ? "checkmark" : "doc.on.doc")
              .font(.caption)
          }
          .buttonStyle(.borderless)
          .help("Copy \(endpointLabel)")
        }
        .padding(.horizontal, 10)
        .padding(.vertical, 7)
        .background(.primary.opacity(0.05), in: RoundedRectangle(cornerRadius: 7))
      }

      HStack(spacing: 10) {
        if let url = URL(string: primaryLinkURL) {
          Link(destination: url) {
            Label(primaryLinkTitle, systemImage: "arrow.up.right.square")
              .font(.callout.weight(.medium))
          }
          .buttonStyle(.borderedProminent)
        }
        Spacer(minLength: 0)
      }
    }
    .padding(18)
    .frame(maxWidth: .infinity, alignment: .leading)
    .outlinedSurface(radius: 12)
  }

  private var agentCardSection: some View {
    VStack(alignment: .leading, spacing: 14) {
      HStack {
        Text("AGENT CARD")
          .font(.system(size: 11, weight: .bold, design: .monospaced))
          .tracking(1.5)
          .foregroundStyle(.secondary)
        Spacer()
        if !cardError.isEmpty {
          Text("Offline fallback · \(cardError)")
            .font(.caption)
            .foregroundStyle(.orange)
        }
      }

      VStack(alignment: .leading, spacing: 14) {
        HStack(alignment: .top, spacing: 16) {
          VStack(alignment: .leading, spacing: 6) {
            HStack(spacing: 8) {
              Text(card.name)
                .font(.title3.weight(.semibold))
              Pill(title: "v\(card.version)", color: .qAccent)
              if card.capabilities?.streaming == true {
                Pill(title: "STREAMING", color: .green)
              }
            }
            if let org = card.provider?.organization {
              Text("Published by \(org) · \(Self.cardURLString)")
                .font(.caption)
                .foregroundStyle(.secondary)
                .textSelection(.enabled)
            }
          }
          Spacer()
          if let specURL = URL(string: Self.superGaugeSpecURLString) {
            Link(destination: specURL) {
              Label("SuperGauge Spec", systemImage: "checkmark.seal")
                .font(.caption.weight(.medium))
            }
            .buttonStyle(.bordered)
          }
        }

        if let interfaces = card.supportedInterfaces, !interfaces.isEmpty {
          VStack(alignment: .leading, spacing: 8) {
            Text("SUPPORTED PROTOCOL BINDINGS")
              .font(.system(size: 10, weight: .semibold, design: .monospaced))
              .foregroundStyle(.secondary)
            HStack(spacing: 8) {
              ForEach(interfaces) { iface in
                HStack(spacing: 6) {
                  Text(iface.protocolBinding)
                    .font(.system(size: 11, weight: .bold, design: .monospaced))
                  Text("v\(iface.protocolVersion)")
                    .font(.system(size: 11, design: .monospaced))
                    .foregroundStyle(.secondary)
                }
                .padding(.horizontal, 10)
                .padding(.vertical, 5)
                .background(.primary.opacity(0.06), in: Capsule())
              }
            }
          }
        }

        DisclosureGroup("Inspect Raw agent-card.json", isExpanded: $showRawJSON) {
          VStack(alignment: .trailing, spacing: 8) {
            Button {
              copyToClipboard(displayCardJSON, id: "raw-json")
            } label: {
              Label(copiedID == "raw-json" ? "Copied JSON" : "Copy JSON", systemImage: copiedID == "raw-json" ? "checkmark" : "doc.on.doc")
                .font(.caption)
            }
            .buttonStyle(.bordered)

            CodeBlock(text: displayCardJSON)
              .frame(height: 220)
          }
          .padding(.top, 8)
        }
        .font(.callout.weight(.medium))
      }
      .padding(18)
      .outlinedSurface(radius: 12)
    }
  }

  private var skillsSection: some View {
    VStack(alignment: .leading, spacing: 12) {
      HStack {
        Text("PUBLIC A2A SKILLS (\(card.skills.count))")
          .font(.system(size: 11, weight: .bold, design: .monospaced))
          .tracking(1.5)
          .foregroundStyle(.secondary)
        Spacer()
        Text("Click Try Live on any skill to test against \(Self.endpointURLString)")
          .font(.caption)
          .foregroundStyle(.secondary)
      }

      LazyVGrid(columns: [GridItem(.adaptive(minimum: 320), spacing: 14)], spacing: 14) {
        ForEach(card.skills) { skill in
          VStack(alignment: .leading, spacing: 10) {
            HStack(alignment: .top, spacing: 8) {
              VStack(alignment: .leading, spacing: 4) {
                Text(skill.name)
                  .font(.system(size: 15, weight: .semibold))
                  .fixedSize(horizontal: false, vertical: true)
                Text(skill.id)
                  .font(.system(size: 11, weight: .medium, design: .monospaced))
                  .foregroundStyle(Color.qAccent)
              }
              Spacer(minLength: 4)
              if let example = skill.examples?.first {
                Button {
                  testPrompt = example
                  Task { await invokeLiveA2A(prompt: example) }
                } label: {
                  Label("Try Live", systemImage: "play.fill")
                    .font(.caption.weight(.medium))
                }
                .buttonStyle(.bordered)
                .disabled(invoking)
              }
            }

            Text(skill.description)
              .font(.callout)
              .foregroundStyle(.secondary)
              .fixedSize(horizontal: false, vertical: true)

            if let tags = skill.tags, !tags.isEmpty {
              HStack(spacing: 6) {
                ForEach(tags.prefix(4), id: \.self) { tag in
                  Text("#\(tag)")
                    .font(.system(size: 10, design: .monospaced))
                    .foregroundStyle(.secondary)
                    .padding(.horizontal, 7)
                    .padding(.vertical, 3)
                    .background(.primary.opacity(0.05), in: Capsule())
                }
              }
            }
          }
          .padding(16)
          .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
          .outlinedSurface(radius: 12)
        }
      }
    }
  }

  private var howToCallSection: some View {
    VStack(alignment: .leading, spacing: 14) {
      HStack(alignment: .center) {
        Text("HOW TO CALL SUPERQODE OVER A2A")
          .font(.system(size: 11, weight: .bold, design: .monospaced))
          .tracking(1.5)
          .foregroundStyle(.secondary)
        Spacer()
        Picker("Target", selection: $callTarget) {
          ForEach(A2ACallTarget.allCases) { target in
            Text(target.rawValue).tag(target)
          }
        }
        .pickerStyle(.segmented)
        .labelsHidden()
        .frame(maxWidth: 460)
      }

      VStack(alignment: .leading, spacing: 14) {
        HStack {
          Text(snippetHeaderTitle)
            .font(.callout.weight(.semibold))
          Spacer()
          Button {
            copyToClipboard(currentSnippet, id: "snippet")
          } label: {
            Label(copiedID == "snippet" ? "Copied" : "Copy Snippet", systemImage: copiedID == "snippet" ? "checkmark" : "doc.on.doc")
              .font(.caption)
          }
          .buttonStyle(.bordered)
        }

        CodeBlock(text: currentSnippet)
          .frame(height: 155)

        Divider()

        VStack(alignment: .leading, spacing: 10) {
          HStack {
            Label("Live A2A Playground", systemImage: "bolt.horizontal.circle")
              .font(.callout.weight(.semibold))
            Spacer()
            if !liveMeta.isEmpty {
              Text(liveMeta)
                .font(.system(size: 11, design: .monospaced))
                .foregroundStyle(.secondary)
            }
          }

          HStack(spacing: 10) {
            TextField("Ask SuperQode A2A to design a factory blueprint or audit a diff…", text: $testPrompt)
              .textFieldStyle(.roundedBorder)
              .onSubmit {
                Task { await invokeLiveA2A(prompt: testPrompt) }
              }

            Button {
              Task { await invokeLiveA2A(prompt: testPrompt) }
            } label: {
              if invoking {
                ProgressView().controlSize(.small)
              } else {
                Label("Send Live Call", systemImage: "paperplane.fill")
              }
            }
            .buttonStyle(.borderedProminent)
            .disabled(invoking || testPrompt.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
          }

          if !liveError.isEmpty {
            Text(liveError)
              .font(.caption)
              .foregroundStyle(.red)
              .textSelection(.enabled)
          }

          if !liveResponse.isEmpty {
            VStack(alignment: .trailing, spacing: 6) {
              HStack(spacing: 10) {
                if !liveBlueprintYAML.isEmpty {
                  Button {
                    openBlueprintDraft(liveBlueprintYAML, projectID: app.projectID)
                  } label: {
                    Label("Open Draft in Factory Studio", systemImage: "square.and.pencil")
                      .font(.caption.weight(.semibold))
                  }
                  .buttonStyle(.borderedProminent)
                  .disabled(app.projectID.isEmpty || invoking || importingBlueprint)
                  .help(
                    app.projectID.isEmpty
                      ? "Select a project first to open this blueprint in Factory Studio."
                      : "Import this blueprint as an unsaved Factory Studio draft for validation, review, and local evaluator pinning."
                  )
                }
                Spacer()
                Button {
                  copyToClipboard(liveResponse, id: "live-response")
                } label: {
                  Label(copiedID == "live-response" ? "Copied Output" : "Copy Output", systemImage: copiedID == "live-response" ? "checkmark" : "doc.on.doc")
                    .font(.caption)
                }
                .buttonStyle(.borderless)
              }
              CodeBlock(text: liveResponse)
                .frame(height: 240)
            }
          }
        }
      }
      .padding(18)
      .outlinedSurface(radius: 12)
    }
  }

  private var snippetHeaderTitle: String {
    switch callTarget {
    case .direct:
      return "JSON-RPC 2.0 (Free keyless trial) -> \(Self.endpointURLString)"
    case .a2aMarket:
      return "A2A Market Gateway -> \(Self.a2aMarketGatewayString)"
    case .foundry:
      return "Microsoft Foundry -> Add Tool -> Custom -> Agent2Agent (A2A)"
    case .gemini:
      return "Gemini Enterprise -> Register A2A Agent -> Skip & Finish"
    }
  }

  private var currentSnippet: String {
    let escapedPrompt = testPrompt
      .replacingOccurrences(of: "\\", with: "\\\\")
      .replacingOccurrences(of: "\"", with: "\\\"")
    switch callTarget {
    case .direct:
      return """
      curl -sS -X POST \(Self.endpointURLString)/ \\
        -H "Content-Type: application/json" \\
        -d '{
          "jsonrpc": "2.0",
          "id": "1",
          "method": "message/send",
          "params": {
            "message": {
              "messageId": "m-1",
              "role": "user",
              "parts": [{"kind": "text", "text": "\(escapedPrompt)"}]
            }
          }
        }'
      """
    case .a2aMarket:
      return """
      curl -sS -X POST \(Self.a2aMarketGatewayString) \\
        -H "Content-Type: application/json" \\
        -H "Authorization: Bearer $A2AMARKET_API_KEY" \\
        -d '{
          "jsonrpc": "2.0",
          "id": "1",
          "method": "message/send",
          "params": {
            "message": {
              "messageId": "m-1",
              "role": "user",
              "parts": [{"kind": "text", "text": "\(escapedPrompt)"}]
            }
          }
        }'
      """
    case .foundry:
      return """
      # In Microsoft Foundry (ai.azure.com):
      # 1. Open your Agent -> Tools -> + Add -> Custom -> Agent2Agent (A2A)
      # 2. Target URL:     \(Self.endpointURLString)
      # 3. Agent Card URL: \(Self.endpointURLString)/.well-known/agent-card.json
      # 4. Authentication: None (free keyless trial; single text turn)
      #
      # Foundry discovers all v\(card.version) skills:
      #   factory-blueprint | factory-validate | supergauge-audit | harness-shortlist
      """
    case .gemini:
      return """
      # In Gemini Enterprise (pilot — verify transport binding in your tenant):
      # 1. Open Agent Gallery / Register A2A Agent
      # 2. Agent Endpoint: \(Self.endpointURLString)
      # 3. Auth step:      Choose "Skip & Finish" (no static API key needed)
      #
      # Static, stateless skills with no repository access.
      # Run protected SuperGauge checks locally in Factory Studio.
      """
    }
  }

  private var displayCardJSON: String {
    if !rawCardJSON.isEmpty { return rawCardJSON }
    return """
    {
      "name": "\(card.name)",
      "version": "\(card.version)",
      "description": "\(card.description)",
      "cardUrl": "\(Self.cardURLString)",
      "endpoint": "\(Self.endpointURLString)",
      "skills": [\(card.skills.map { "\"\($0.id)\"" }.joined(separator: ", "))]
    }
    """
  }

  private func copyToClipboard(_ value: String, id: String) {
    NSPasteboard.general.clearContents()
    NSPasteboard.general.setString(value, forType: .string)
    copiedID = id
    DispatchQueue.main.asyncAfter(deadline: .now() + 1.8) {
      if copiedID == id { copiedID = "" }
    }
  }

  @MainActor
  private func fetchAgentCard() async {
    guard !loadingCard else { return }
    loadingCard = true
    cardError = ""
    defer { loadingCard = false }

    guard let url = URL(string: Self.cardURLString) else { return }
    do {
      var request = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 10)
      request.setValue("application/json", forHTTPHeaderField: "Accept")
      let (data, response) = try await URLSession.shared.data(for: request)
      guard let http = response as? HTTPURLResponse, (200..<300).contains(http.statusCode) else {
        cardError = "HTTP \((response as? HTTPURLResponse)?.statusCode ?? 0)"
        return
      }
      let decoded = try JSONDecoder().decode(A2AAgentCard.self, from: data)
      card = decoded
      if let obj = try? JSONSerialization.jsonObject(with: data),
         let pretty = try? JSONSerialization.data(withJSONObject: obj, options: [.prettyPrinted, .sortedKeys]),
         let text = String(data: pretty, encoding: .utf8)
      {
        rawCardJSON = text
      } else if let text = String(data: data, encoding: .utf8) {
        rawCardJSON = text
      }
      cardLoadedLive = true
    } catch {
      cardError = error.localizedDescription
    }
  }

  @MainActor
  private func openBlueprintDraft(
    _ yaml: String,
    projectID: String,
    confirmation: FactoryStudioLibrary.BlueprintReplacement? = nil
  ) {
    guard !importingBlueprint, !projectID.isEmpty, app.projectID == projectID else { return }
    importingBlueprint = true
    liveError = ""
    Task {
      defer { importingBlueprint = false }
      let result = await app.factoryStudio.importBlueprintDraft(
        yaml, projectID: projectID, engine: app.engine, confirmation: confirmation,
        isCurrentProject: { app.projectID == projectID }
      )
      guard app.projectID == projectID else { return }
      switch result {
      case .imported:
        app.section = "Factory Studio"
      case .needsConfirmation(let replacement):
        pendingBlueprint = BlueprintImport(yaml: yaml, projectID: projectID, confirmation: replacement)
      case .unavailable(let reason):
        liveError = reason
      }
    }
  }

  @MainActor
  private func invokeLiveA2A(prompt: String) async {
    let trimmed = prompt.trimmingCharacters(in: .whitespacesAndNewlines)
    guard !trimmed.isEmpty, !invoking else { return }
    invoking = true
    liveError = ""
    liveMeta = ""
    liveBlueprintYAML = ""
    defer { invoking = false }

    guard let url = URL(string: Self.endpointURLString + "/") else { return }
    let payload: [String: Any] = [
      "jsonrpc": "2.0",
      "id": UUID().uuidString,
      "method": "message/send",
      "params": [
        "message": [
          "messageId": "macos-\(UUID().uuidString.prefix(8))",
          "role": "user",
          "parts": [
            ["kind": "text", "text": trimmed]
          ],
        ]
      ],
    ]

    let started = Date()
    do {
      var request = URLRequest(url: url, timeoutInterval: 25)
      request.httpMethod = "POST"
      request.setValue("application/json", forHTTPHeaderField: "Content-Type")
      request.httpBody = try JSONSerialization.data(withJSONObject: payload)

      let (data, response) = try await URLSession.shared.data(for: request)
      let elapsedMs = Int(Date().timeIntervalSince(started) * 1000)
      let statusCode = (response as? HTTPURLResponse)?.statusCode ?? 0
      liveMeta = "HTTP \(statusCode) · \(elapsedMs) ms"

      guard (200..<300).contains(statusCode) else {
        liveError = String(data: data, encoding: .utf8) ?? "Request failed with HTTP \(statusCode)"
        return
      }

      liveResponse = Self.extractResponseText(from: data)
      liveBlueprintYAML = Self.extractBlueprintYAML(from: data, fallbackMarkdown: liveResponse)
    } catch {
      liveError = error.localizedDescription
    }
  }

  private static func extractBlueprintYAML(from data: Data, fallbackMarkdown: String) -> String {
    if let json = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
       let result = json["result"] as? [String: Any]
    {
      if let artifacts = result["artifacts"] as? [[String: Any]] {
        for artifact in artifacts {
          if let parts = artifact["parts"] as? [[String: Any]] {
            for part in parts {
              if let payload = part["data"] as? [String: Any],
                 let yaml = payload["factoryYaml"] as? String,
                 !yaml.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
              {
                return yaml
              }
            }
          }
        }
      }
      if let status = result["status"] as? [String: Any],
         let message = status["message"] as? [String: Any],
         let metadata = message["metadata"] as? [String: Any],
         let payload = metadata["superqodeResult"] as? [String: Any],
         let yaml = payload["factoryYaml"] as? String,
         !yaml.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
      {
        return yaml
      }
    }
    if let range = fallbackMarkdown.range(of: "```yaml\n"),
       let end = fallbackMarkdown[range.upperBound...].range(of: "\n```")
    {
      let candidate = String(fallbackMarkdown[range.upperBound..<end.lowerBound])
      if candidate.contains("apiVersion:") {
        return candidate
      }
    }
    return ""
  }

  private static func extractResponseText(from data: Data) -> String {
    guard let json = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else {
      return String(data: data, encoding: .utf8) ?? ""
    }
    if let err = json["error"] as? [String: Any] {
      let msg = err["message"] as? String ?? "A2A error"
      return "Error: \(msg)"
    }
    var chunks: [String] = []
    if let result = json["result"] as? [String: Any] {
      if let artifacts = result["artifacts"] as? [[String: Any]] {
        for artifact in artifacts {
          if let parts = artifact["parts"] as? [[String: Any]] {
            for part in parts {
              if let text = part["text"] as? String, !text.isEmpty {
                chunks.append(text)
              }
            }
          }
        }
      }
      if chunks.isEmpty,
         let status = result["status"] as? [String: Any],
         let message = status["message"] as? [String: Any],
         let parts = message["parts"] as? [[String: Any]]
      {
        for part in parts {
          if let text = part["text"] as? String, !text.isEmpty {
            chunks.append(text)
          }
        }
      }
      if chunks.isEmpty, let parts = result["parts"] as? [[String: Any]] {
        for part in parts {
          if let text = part["text"] as? String, !text.isEmpty {
            chunks.append(text)
          }
        }
      }
    }
    if !chunks.isEmpty {
      return chunks.joined(separator: "\n\n---\n\n")
    }
    if let pretty = try? JSONSerialization.data(withJSONObject: json, options: [.prettyPrinted, .sortedKeys]),
       let text = String(data: pretty, encoding: .utf8)
    {
      return text
    }
    return String(data: data, encoding: .utf8) ?? ""
  }
}
