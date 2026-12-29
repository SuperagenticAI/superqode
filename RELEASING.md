# Releasing SuperQode

This guide documents the end-to-end release workflow for SuperQode across Python (PyPI), macOS (GitHub Releases and Homebrew), and the Apple Companion app (iOS, watchOS, and Widget). Both human maintainers and coding agents should follow these steps in order.

## Release Rules

1. **Explicit maintainer approval required.** Never bump versions, create tags, build release archives, push tags, or upload artifacts until the maintainer explicitly approves the release and confirms the exact semantic version numbers (`MAJOR.MINOR.PATCH`).
2. **Keep Python and macOS versions in sync.** Python (`pyproject.toml`) and the macOS desktop app (`CFBundleShortVersionString`) share the same `X.Y.Z` release version so every Python release can ship a matching macOS build. Increment macOS `CFBundleVersion` by 1 on each build.
3. **Keep Apple Companion targets in sync.** When shipping a Companion update, set the same `MARKETING_VERSION` (`A.B.C`) and incremented `CURRENT_PROJECT_VERSION` across all three targets (iOS app, watchOS app, and Watch widget) in `apps/ios/SuperQodeCompanion.xcodeproj/project.pbxproj`.
4. **Never commit secrets or local machine paths.** Code signing identities, notarization profiles, and publishing tokens stay in macOS Keychain, `~/.env.macos-release` (0600), or repository Actions secrets.

---

## 1. Version Bump & Metadata Checklist

Update all of the following files before tagging `vX.Y.Z`:

| Target | File | What to update |
| --- | --- | --- |
| Python package | `pyproject.toml` | `project.version = "X.Y.Z"` |
| Python runtime | `src/superqode/__init__.py` | `__version__ = "X.Y.Z"` |
| ACP Registry | `install/acp-registry/superqode/agent.json` | `"version": "X.Y.Z"` and `"package": "superqode==X.Y.Z"` |
| Lockfile | `uv.lock` | Run `uv lock` to update the `superqode` entry |
| Changelog | `CHANGELOG.md` | Add a `## [X.Y.Z] - YYYY-MM-DD` section at the top (GitHub Actions uses `scripts/changelog_notes.py` to generate GitHub Release notes from this section) |
| macOS app | `apps/macos/resources/Info.plist` | `CFBundleShortVersionString` -> `X.Y.Z`, `CFBundleVersion` -> next integer |
| macOS beta notes | `apps/macos/BETA-NOTES.md` | Add a matching `## X.Y.Z (build N)` entry at the top |
| iOS / Watch / Widget *(when updated)* | `apps/ios/SuperQodeCompanion.xcodeproj/project.pbxproj` | `MARKETING_VERSION = A.B.C` and `CURRENT_PROJECT_VERSION = next integer` across all Debug and Release configurations for all three targets |

### Pre-Release Verification

Run metadata and test checks before committing the bump:

```sh
python3 scripts/check_release_metadata.py --tag vX.Y.Z
```

Run the relevant Python (`pytest`), macOS (`swift test --package-path apps/macos --disable-automatic-resolution`), and iOS (`xcodebuild test`) suites, then commit the version bump on `main`:

```sh
git commit -m "release: vX.Y.Z (macOS X.Y.Z, iOS A.B.C)"
```

---

## 2. Tag & Publish Python Package (PyPI)

Create an annotated tag matching `vX.Y.Z` and push `main` and the tag to `SuperagenticAI/superqode`:

```sh
git tag -a vX.Y.Z -m "SuperQode X.Y.Z"
git push origin main vX.Y.Z
```

Pushing `vX.Y.Z` automatically triggers `.github/workflows/publish.yml`, which:
- Builds the wheel and source distribution with `uv build`.
- Publishes `superqode==X.Y.Z` to PyPI.
- Creates GitHub Release `vX.Y.Z` with `dist/*` and notes extracted from `CHANGELOG.md` (`--latest=false` until the notarized macOS installer is attached).

Monitor the workflow and verify PyPI publication:

```sh
gh run list -R SuperagenticAI/superqode --workflow publish.yml --limit 3
curl -fsSL https://pypi.org/pypi/superqode/X.Y.Z/json | python3 -c "import sys, json; d = json.load(sys.stdin); print(d['info']['version'], [u['filename'] for u in d['urls']])"
```

If a GitHub Release needs recovery after PyPI succeeds, `.github/workflows/github-release.yml` can be triggered via `workflow_dispatch` with the published tag.

---

## 3. Build, Sign, Notarize & Upload macOS DMG

Run on an Apple Silicon Mac with:
- A valid `Developer ID Application` certificate in macOS Keychain.
- A configured `xcrun notarytool` Keychain profile (for example via `~/.env.macos-release` or `SIGNING_IDENTITY` and `NOTARY_PROFILE` environment variables).
- Authenticated GitHub CLI (`gh auth status`) with release write access to `SuperagenticAI/superqode`.

Build, sign, notarize, staple, verify, and upload in one command:

```sh
UPLOAD=1 apps/macos/scripts/release.sh
```

What `release.sh` and `apps/macos/scripts/upload-release.py` perform automatically:
1. Rebuilds the locked Python 3.13 engine payload so `superqode==X.Y.Z` is bundled inside `SuperQode.app`.
2. Builds and signs `SuperQode.app`, then verifies signatures (`codesign --verify --deep --strict`).
3. Packages, signs, submits to Apple Notary Service (`--wait`), staples, and validates `apps/macos/release/SuperQode-X.Y.Z-arm64.dmg` with `stapler` and `spctl` (`Notarized Developer ID`).
4. Writes `SuperQode-X.Y.Z-arm64.dmg.sha256` and uploads four assets to GitHub Release `vX.Y.Z`:
   - `SuperQode-X.Y.Z-arm64.dmg` and `SuperQode-X.Y.Z-arm64.dmg.sha256`
   - `SuperQode-arm64.dmg` and `SuperQode-arm64.dmg.sha256` (unversioned stable filenames)
5. Downloads both DMGs from GitHub to verify their live SHA-256 digests match, then promotes GitHub Release `vX.Y.Z` to **Latest**.

Because permanent links use `https://github.com/SuperagenticAI/superqode/releases/latest/download/SuperQode-arm64.dmg` (and `.sha256`), promoting `vX.Y.Z` to Latest automatically updates downloads in `README.md`, `docs/`, and any external download buttons without changing URLs per release.

---

## 4. Update Homebrew Tap (`SuperagenticAI/homebrew-tap`)

After Step 3 prints the notarized DMG SHA-256, update `Casks/superqode.rb` in a checkout of the public Homebrew tap repository (`https://github.com/SuperagenticAI/homebrew-tap`):

- Set `version "X.Y.Z"`
- Set `sha256 "<notarized-dmg-sha256>"`
- Ensure `url` points to `"https://github.com/SuperagenticAI/superqode/releases/download/v#{version}/SuperQode-#{version}-#{arch}.dmg"`

(You can also use `update_homebrew_cask` in `apps/macos/scripts/upload-release.py`.)

Validate, commit, and push the tap:

```sh
ruby -c Casks/superqode.rb
git add Casks/superqode.rb
git commit -m "superqode X.Y.Z"
git push origin main
```

---

## 5. Archive iOS, watchOS & Widget Companion (When Updating Companion)

Build a signed Release archive into Xcode's standard Organizer directory:

```sh
ARCHIVE_DIR="$HOME/Library/Developer/Xcode/Archives/$(date +%Y-%m-%d)"
mkdir -p "$ARCHIVE_DIR"
xcodebuild \
  -project apps/ios/SuperQodeCompanion.xcodeproj \
  -scheme SuperQodeCompanion \
  -configuration Release \
  -destination generic/platform=iOS \
  -archivePath "$ARCHIVE_DIR/SuperQodeCompanion-A.B.C.xcarchive" \
  -allowProvisioningUpdates \
  archive
```

Verify all three embedded bundles report the exact target version and build number:

```sh
ARCHIVE="$ARCHIVE_DIR/SuperQodeCompanion-A.B.C.xcarchive/Products/Applications/SuperQodeCompanion.app"
for plist in \
  "$ARCHIVE/Info.plist" \
  "$ARCHIVE/Watch/SuperQodeWatch.app/Info.plist" \
  "$ARCHIVE/Watch/SuperQodeWatch.app/PlugIns/SuperQodeWatchWidget.appex/Info.plist"; do
  /usr/libexec/PlistBuddy -c "Print :CFBundleShortVersionString" -c "Print :CFBundleVersion" "$plist"
done
```

Open the verified archive in Xcode Organizer for maintainer upload to App Store Connect / TestFlight:

```sh
open "$ARCHIVE_DIR/SuperQodeCompanion-A.B.C.xcarchive"
```

Prepare concise "What's New in This Version" copy for App Store Connect and confirm whether permissions, `PrivacyInfo.xcprivacy` manifests, or export compliance answers changed.

---

## 6. Post-Release Verification & Docs

1. Confirm `releases/latest` redirects to the new tag:
   ```sh
   curl -fsSI https://github.com/SuperagenticAI/superqode/releases/latest/download/SuperQode-arm64.dmg | grep -i "^location:"
   ```
2. Confirm PyPI lists both the wheel and sdist for `X.Y.Z`.
3. Confirm `SuperagenticAI/homebrew-tap` `Casks/superqode.rb` matches `X.Y.Z` and the notarized DMG SHA-256.
4. Update `README.md`, `apps/macos/README.md`, and `docs/` when user-facing capabilities or installation steps change, and remove outdated UI screenshots instead of leaving stale visuals.
5. External download pages that point to GitHub Releases `latest` require zero URL updates; only refresh marketing highlights when introducing major user-facing features.
