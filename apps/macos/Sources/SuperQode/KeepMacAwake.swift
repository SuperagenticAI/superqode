import Foundation
import IOKit.pwr_mgt

/// Prevents macOS idle system sleep (even while the screen is locked) when remote access is enabled,
/// so iPhone, iPad, and Apple Watch can reach SuperQode over private Tailscale from anywhere.
@MainActor final class KeepMacAwake: ObservableObject {
  static let shared = KeepMacAwake()
  private static let defaultsKey = "superqode.remote.keepMacAwake"

  @Published var enabled: Bool {
    didSet {
      UserDefaults.standard.set(enabled, forKey: Self.defaultsKey)
      applyAssertion()
    }
  }
  @Published private(set) var assertionActive = false
  private var assertionID: IOPMAssertionID = 0
  private var remoteRunning = false

  private init() {
    self.enabled = UserDefaults.standard.bool(forKey: Self.defaultsKey)
  }

  func sync(remoteRunning: Bool) {
    self.remoteRunning = remoteRunning
    applyAssertion()
  }

  private func applyAssertion() {
    let shouldHold = enabled && remoteRunning
    if shouldHold && !assertionActive {
      var id: IOPMAssertionID = 0
      let reason = "SuperQode keeping Mac awake for private Tailscale remote coding and Factory runs" as CFString
      let result = IOPMAssertionCreateWithName(
        kIOPMAssertionTypePreventUserIdleSystemSleep as CFString,
        IOPMAssertionLevel(kIOPMAssertionLevelOn),
        reason,
        &id
      )
      if result == kIOReturnSuccess {
        assertionID = id
        assertionActive = true
      }
    } else if !shouldHold && assertionActive {
      IOPMAssertionRelease(assertionID)
      assertionID = 0
      assertionActive = false
    }
  }

  func releaseNow() {
    if assertionActive {
      IOPMAssertionRelease(assertionID)
      assertionID = 0
      assertionActive = false
    }
  }
}
