import AVFoundation
import SwiftUI
import VisionKit

struct PairMacScreen: View {
  @EnvironmentObject private var store: CompanionStore
  @State private var scanner = false
  @State private var scanIssue = ""
  @State private var manual = false
  private var invitationReady: Bool { !store.pairingCode.isEmpty && !store.address.isEmpty }
  var body: some View {
    ScrollView {
      VStack(spacing: 24) {
        SuperQodeMark(size: 76).padding(.top, 18)
        if store.connecting {
          ProgressView()
          Text(store.waitingForApproval ? "Approve on your Mac" : "Connecting to \(store.macName)…")
            .font(.title2.bold())
          if store.waitingForApproval {
            Text("In Settings → Remote on \(store.macName), approve \(store.deviceName) and share a project. Its sessions will appear here automatically.")
              .foregroundStyle(.secondary).multilineTextAlignment(.center)
          }
          Button("Cancel pairing") { store.cancelPairing() }
        } else {
          VStack(spacing: 12) {
            Text("Connect your Mac").font(.system(.largeTitle, design: .rounded, weight: .bold))
            Text("Sign in to the same Tailscale account on your Mac and this \(CompanionDevice.name). Then open SuperQode on your Mac and choose Settings → Remote → Show QR code.")
              .foregroundStyle(.secondary)
          }.multilineTextAlignment(.center)
          Button { Task { await openScanner() } } label: {
            Label("Scan QR code", systemImage: "qrcode.viewfinder")
          }.buttonStyle(CompanionPrimaryButton()).accessibilityIdentifier("pair.scan")
          Link("Get Tailscale", destination: URL(string: "https://apps.apple.com/app/id1470499037")!)
            .font(.subheadline).foregroundStyle(.secondary).multilineTextAlignment(.center)
          if !scanIssue.isEmpty { Text(scanIssue).font(.subheadline).foregroundStyle(CompanionTheme.warning) }
          if !store.message.isEmpty {
            Label(store.message, systemImage: "info.circle").font(.subheadline).foregroundStyle(.secondary)
          }
          DisclosureGroup("Enter a code instead", isExpanded: $manual) {
            VStack(alignment: .leading, spacing: 12) {
              Text("On the Mac, choose Enter a code instead under the QR code.").font(.caption).foregroundStyle(.secondary)
              TextField("Private Mac address", text: $store.address)
                .textInputAutocapitalization(.never).autocorrectionDisabled().keyboardType(.URL)
                .accessibilityIdentifier("pair.address")
              SecureField("Pairing code", text: $store.pairingCode)
                .textInputAutocapitalization(.never).autocorrectionDisabled()
            }.textFieldStyle(.roundedBorder).padding(.top, 8)
          }.font(.subheadline)
          if invitationReady || manual {
            Button(invitationReady ? "Connect to \(store.macName)" : "Connect") { store.beginPairing() }
              .buttonStyle(.bordered).disabled(!invitationReady)
          }
          Divider()
          NavigationLink { CompanionSetupGuide() } label: { Label("Connection help", systemImage: "questionmark.circle") }
          Button { store.enterExploreMode() } label: { Label("Explore the app with sample data", systemImage: "eye") }
            .accessibilityIdentifier("pair.preview")
        }
      }.padding(24).frame(maxWidth: 460).frame(maxWidth: .infinity)
    }.background(CompanionTheme.background)
      .scrollDismissesKeyboard(.interactively)
      .sheet(isPresented: $scanner) {
        NavigationStack {
          InvitationScanner { value in
            scanner = false
            if let url = URL(string: value) { store.acceptInvitation(url, scanned: true) }
            else { scanIssue = "This QR code is not a valid Mac invitation." }
          } failure: { message in scanner = false; scanIssue = message; manual = true }
          .ignoresSafeArea(edges: .bottom).navigationTitle("Scan your Mac invitation")
          .navigationBarTitleDisplayMode(.inline)
          .toolbar { Button("Cancel") { scanner = false } }
        }
      }
  }
  private func openScanner() async {
    scanIssue = ""
    guard DataScannerViewController.isSupported else {
      scanIssue = "QR scanning is unavailable on this device. Enter the address and pairing code manually."
      manual = true
      return
    }
    let authorized = await AVCaptureDevice.requestAccess(for: .video)
    guard authorized, DataScannerViewController.isAvailable else {
      scanIssue = "Camera access is unavailable. Use manual pairing, or enable camera access in \(CompanionDevice.name) Settings."
      manual = true
      return
    }
    scanner = true
  }
}

struct CompanionSetupGuide: View {
  var body: some View {
    List {
      Section {
        SuperQodeWordmark().padding(.vertical, 12)
        Text("Private by design").font(.title2.bold())
        Text("This \(CompanionDevice.name) connects straight to your own Mac over your own Tailscale network. SuperQode runs no cloud relay for your prompts, files or results, and your projects and API keys stay on your Mac.")
        Text("Cloud models still receive prompts from the providers you configure.")
      }
      Section("On the Mac") {
        Text("Install Tailscale on the Mac and sign in. In SuperQode, open Settings → Remote and choose Show QR code. Keep the Mac awake, online and signed in; closing the lid can make it unavailable.")
        Link("Get Tailscale for Mac", destination: URL(string: "https://tailscale.com/download")!)
      }
      Section(CompanionDevice.onThisDeviceTitle) {
        Text("Install Tailscale on this \(CompanionDevice.name) and sign in to the same account as the Mac. Then scan the QR code and approve this \(CompanionDevice.name) on the Mac. Camera permission is only requested when you tap Scan.")
        Link("Get Tailscale", destination: URL(string: "https://apps.apple.com/app/tailscale/id1470499037")!)
        Text("If an invitation expires or a camera is unavailable, enter a fresh invitation manually. New sessions use the shared Mac connection by default.")
      }
      Section("Accounts and credentials") {
        Text("The companion works with your Tailscale account. Personal noncommercial use can qualify for its free plan; business use follows Tailscale's terms.")
        Link("Tailscale plans", destination: URL(string: "https://tailscale.com/pricing")!)
        Text("Model and agent credentials stay configured on the Mac. The companion stores its own device authorization in the system Keychain on this \(CompanionDevice.name).")
      }
      Section("Privacy") {
        Text("Tailscale supplies the private network and may relay encrypted traffic. SuperQode runs no cloud relay for your prompts, files or results. Cloud models still receive prompts from the providers you configure. Choose a verified Local only connection when you want local inference.")
        Text("Device access can be revoked on the Mac. Unsent drafts are protected on this \(CompanionDevice.name) and excluded from backups. Work continues on the Mac when the companion app closes; live updates resume when you reopen it.")
        Link("Privacy policy", destination: URL(string: "https://superqode.dev/privacy")!)
          .accessibilityIdentifier("guide.privacy")
        Link("Support", destination: URL(string: "https://superqode.dev/support")!)
          .accessibilityIdentifier("guide.support")
      }
    }.navigationTitle("Get started").navigationBarTitleDisplayMode(.inline)
      .scrollContentBackground(.hidden).background(CompanionTheme.background)
  }
}
private struct InvitationScanner: UIViewControllerRepresentable {
  let receive: (String) -> Void
  let failure: (String) -> Void
  func makeCoordinator() -> Coordinator { Coordinator(receive: receive) }
  func makeUIViewController(context: Context) -> DataScannerViewController {
    let scanner = DataScannerViewController(recognizedDataTypes: [.barcode(symbologies: [.qr])],
      qualityLevel: .balanced, recognizesMultipleItems: false, isHighFrameRateTrackingEnabled: false,
      isPinchToZoomEnabled: true, isGuidanceEnabled: true, isHighlightingEnabled: true)
    scanner.delegate = context.coordinator
    do { try scanner.startScanning() }
    catch { Task { @MainActor in failure("The camera could not start. Enter the pairing code manually.") } }
    return scanner
  }
  func updateUIViewController(_ controller: DataScannerViewController, context: Context) {}
  static func dismantleUIViewController(_ controller: DataScannerViewController, coordinator: Coordinator) { controller.stopScanning() }
  final class Coordinator: NSObject, DataScannerViewControllerDelegate {
    let receive: (String) -> Void
    private var completed = false
    init(receive: @escaping (String) -> Void) { self.receive = receive }
    func dataScanner(_ dataScanner: DataScannerViewController, didAdd addedItems: [RecognizedItem], allItems: [RecognizedItem]) {
      guard !completed else { return }
      for item in addedItems {
        if case .barcode(let barcode) = item, let value = barcode.payloadStringValue {
          completed = true
          dataScanner.stopScanning()
          receive(value)
          return
        }
      }
    }
  }
}
