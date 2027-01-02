#!/bin/zsh
# One-command launcher: sets up the virtualenv on first run (and whenever
# requirements.txt changes), then starts the browser.
#
#   ./run.sh           run with your normal profile
#   ./run.sh --fresh   run with a throwaway profile (wiped each launch)
#   ./run.sh --reset   rebuild the virtualenv from scratch, then run
#   ./run.sh --build-app   build Eclipse.app into /Applications (Dock icon, default browser): a launcher that
#                          runs this checkout, signed with the team's certificate if this Mac has one
#   ./run.sh --release     the release app in dist/: everything inside it, signed with the Developer ID;
#                          add --notarize PROFILE to send it to Apple, --install to put it in /Applications.
#                          Built with python.org's Python once tools/release_python.py has set it up (so it
#                          runs on macOS 14.4 and up), else with this venv's.
#                          --rehearse: put it together and check it opens, without signing or publishing it
#                          --publish: only once GitHub's checks (macOS and Windows) have passed on the commit,
#                          waiting for them if they're still running; --ignore-ci publishes anyway
#   ./run.sh --tests       run the unit tests
#   ./run.sh --live-tests  run the live tests too, in three groups at once (browser windows open behind yours, ~2 min)
#   ./run.sh --core        run without the features (browser/features.py): the plain browser
#   ./run.sh --ios         build Eclipse for iPhone (native/EclipseApp) and open it in the Simulator, reading
#                          this Mac's Eclipse Sync folder (or ECLIPSE_SYNC_DIR; ECLIPSE_SIMULATOR picks the device)
#   ./run.sh --ios-tests   test the iPhone app in the Simulator
#   ./run.sh --ios-device  build it for your own iPhone or iPad and open it there: plugged in, or paired before and on
#                          the same Wi-Fi; unlocked, with Developer Mode on (ECLIPSE_DEVICE picks one by name; ECLIPSE_TEAM an Apple team other than your certificate's)
#   ./run.sh --send-to <computer>   your Spaces, tabs, settings and the rest to Eclipse on another computer you can
#                          ssh to (tools/send_to.py)
#   ./run.sh --make-update-key      once: the key Linux updates are signed with (tools/sign_linux.py)
#   ./run.sh <url>     open a link (in the already-running browser, if there is one)

set -e
SCRIPT_DIR="${0:A:h}"

# The venv lives outside the repo on purpose: Qt 6 refuses to load its macOS
# plugin from any path containing a hidden folder (.venv, .claude/worktrees, …)
BUILD="$HOME/Library/Application Support/Eclipse Build"
VENV="$BUILD/venv"
RELEASE_VENV="$BUILD/release-python/venv"  # (tools/release_python.py)
OLD_BUILD="$HOME/Library/Application Support/PythonBrowser"  # (before the rename)
if [[ -d "$OLD_BUILD" && ! -e "$BUILD" ]]; then
  mv "$OLD_BUILD" "$BUILD"
fi
PYTHON="${PYTHON:-python3}"
BUILD_APP=0
RELEASE=0
IOS=0
SEND=0
UPDATE_KEY=0
TESTS=""
PASS=()

for arg in "$@"; do
  case "$arg" in
    --fresh)
      export ECLIPSE_DATA_DIR="${TMPDIR:-/tmp}eclipse-fresh"
      rm -rf "$ECLIPSE_DATA_DIR"
      ;;
    --reset)
      rm -rf "$VENV"
      ;;
    --build-app)
      BUILD_APP=1
      ;;
    --release)
      RELEASE=1
      ;;
    --tests)
      TESTS="unit"
      ;;
    --live-tests)
      TESTS="live"
      ;;
    --send-to)
      SEND=1
      ;;
    --make-update-key)
      UPDATE_KEY=1
      ;;
    --core)
      export ECLIPSE_CORE_ONLY=1
      ;;
    --ios)
      IOS=1
      ;;
    --ios-tests)
      IOS=2
      ;;
    --ios-device)
      IOS=3
      ;;
    *)
      PASS+=("$arg")
      ;;
  esac
done

if (( IOS )); then
  # The iPhone app needs only Xcode (and XcodeGen, for its project): no Python
  command -v xcodegen >/dev/null || { echo "Needs XcodeGen: brew install xcodegen" >&2; exit 1; }
  APP_DIR="$SCRIPT_DIR/native/EclipseApp"
  (cd "$APP_DIR" && xcodegen -q)
  if (( IOS == 3 )); then
    FOUND="$(mktemp)"
    xcrun devicectl list devices --quiet --json-output "$FOUND" >/dev/null
    DEVICE="$(python3 - "$FOUND" "${ECLIPSE_DEVICE:-}" <<'PY'
import json, sys
found, wanted = [], sys.argv[2].lower()
for one in json.load(open(sys.argv[1]))["result"]["devices"]:
    hardware, name = one.get("hardwareProperties", {}), one.get("deviceProperties", {}).get("name", "")
    if (hardware.get("reality") == "physical" and hardware.get("platform") == "iOS" and wanted in name.lower()
            and one.get("connectionProperties", {}).get("tunnelState") != "unavailable"):
        found.append((hardware["udid"], name))
found = [one for one in found if one[1].lower() == wanted] or found  # ("Mason", not "Mason iPad" too)
if len(found) > 1:  # (never a guess: one of them may be somebody else's)
    sys.exit("Which one? Put its name first, as in ECLIPSE_DEVICE=\"" + found[0][1] + "\" ./run.sh --ios-device: "
             + ", ".join(name for _, name in found))
if found:
    print(*found[0])
PY
)"
    rm -f "$FOUND"
    [[ -n "$DEVICE" ]] || { echo "No iPhone or iPad found: unlock it, and plug it in or (if this Mac knows it already) join the same Wi-Fi." >&2; exit 1; }
    TEAM="${ECLIPSE_TEAM:-$(security find-certificate -c "Apple Development" -p | openssl x509 -noout -subject -nameopt multiline \
      | sed -n 's/ *organizationalUnitName *= *//p')}"
    [[ -n "$TEAM" ]] || { echo "No Apple Development certificate: in Xcode, Settings → Accounts, sign in and make one." >&2; exit 1; }
    echo "Building Eclipse for ${DEVICE#* } …"
    xcodebuild -project "$APP_DIR/EclipseApp.xcodeproj" -scheme Eclipse -destination "id=${DEVICE%% *}" \
      -derivedDataPath "$APP_DIR/build" -allowProvisioningUpdates -quiet DEVELOPMENT_TEAM="$TEAM" build
    xcrun devicectl device install app --quiet --device "${DEVICE%% *}" "$APP_DIR/build/Build/Products/Debug-iphoneos/Eclipse.app"
    exec xcrun devicectl device process launch --quiet --terminate-existing --device "${DEVICE%% *}" com.masonkimball.eclipse.mobile
  fi
  DEVICE="${ECLIPSE_SIMULATOR:-$(xcrun simctl list devices available | grep -m1 -oE 'iPhone[^(]*' | sed 's/ *$//')}"
  if (( IOS == 2 )); then
    exec xcodebuild -project "$APP_DIR/EclipseApp.xcodeproj" -scheme Eclipse -destination "platform=iOS Simulator,name=$DEVICE" \
      -derivedDataPath "$APP_DIR/build" -quiet test
  fi
  echo "Building Eclipse for iPhone ($DEVICE) …"
  xcodebuild -project "$APP_DIR/EclipseApp.xcodeproj" -scheme Eclipse -destination "platform=iOS Simulator,name=$DEVICE" \
    -derivedDataPath "$APP_DIR/build" -quiet build
  xcrun simctl boot "$DEVICE" 2>/dev/null || true
  pgrep -xq Simulator || open -b com.apple.iphonesimulator 2>/dev/null || true  # (its window, where Xcode has one)
  xcrun simctl install "$DEVICE" "$APP_DIR/build/Build/Products/Debug-iphonesimulator/Eclipse.app"
  # (the Simulator's apps can read this Mac's files: it opens with your own Spaces, read-only)
  SYNC="${ECLIPSE_SYNC_DIR:-$HOME/Library/Mobile Documents/com~apple~CloudDocs/Eclipse Sync}"
  [[ -d "$SYNC" ]] && export SIMCTL_CHILD_ECLIPSE_SYNC_DIR="$SYNC"
  exec xcrun simctl launch --terminate-running-process "$DEVICE" com.masonkimball.eclipse.mobile
fi

if [[ ! -x "$VENV/bin/python" ]]; then
  echo "Setting up virtualenv in $VENV …"
  mkdir -p "${VENV:h}"
  "$PYTHON" -m venv "$VENV"
fi

REQ_HASH="$(shasum "$SCRIPT_DIR/requirements.txt" | cut -d' ' -f1)"
if [[ "$(cat "$VENV/.requirements-hash" 2>/dev/null)" != "$REQ_HASH" ]]; then
  echo "Installing requirements …"
  "$VENV/bin/python" -m pip install --quiet --disable-pip-version-check -r "$SCRIPT_DIR/requirements.txt"
  echo "$REQ_HASH" > "$VENV/.requirements-hash"
fi

cd "$SCRIPT_DIR"
if (( UPDATE_KEY )); then
  exec "$VENV/bin/python" tools/sign_linux.py --make-key
fi
if (( SEND )); then
  exec "$VENV/bin/python" tools/send_to.py "${PASS[@]}"
fi
# The native pages (Swift), when a source changed: quiet otherwise, and Qt's pages if they can't be built
"$VENV/bin/python" tools/build_native.py >&2 || true
if [[ -n "$TESTS" ]]; then
  "$VENV/bin/python" -m pip install --quiet --disable-pip-version-check -r requirements-dev.txt
  # EclipseKit (Swift: Sync's format, as sync.py has it) where Xcode's tools are: its own tests, then the Python ones
  if command -v swift >/dev/null; then
    (cd native/EclipseKit && set -o pipefail && swift test -q 2>&1 | tail -3) || exit 1
  fi
  if [[ "$TESTS" == "live" ]]; then
    "$VENV/bin/python" -m pytest tests -q
    exec "$VENV/bin/python" tools/live_tests.py
  fi
  exec "$VENV/bin/python" -m pytest tests -q
fi
if (( RELEASE )); then
  if [[ -x "$RELEASE_VENV/bin/python" ]]; then
    # Its packages kept to requirements.txt as the dev one is (else a version bump was tested on the new Qt and
    # shipped on the old)
    if [[ "$(cat "$RELEASE_VENV/.requirements-hash" 2>/dev/null)" != "$REQ_HASH" ]]; then
      echo "Installing requirements into the release Python …"
      "$RELEASE_VENV/bin/python" -m pip install --quiet --disable-pip-version-check -r "$SCRIPT_DIR/requirements.txt" || exit 1
      echo "$REQ_HASH" > "$RELEASE_VENV/.requirements-hash"
    fi
    exec "$RELEASE_VENV/bin/python" tools/release.py "${PASS[@]}"  # e.g. --notarize PROFILE --install
  fi
  exec "$VENV/bin/python" tools/release.py "${PASS[@]}"
fi
if (( BUILD_APP )); then
  exec "$VENV/bin/python" tools/build_app.py "${PASS[@]}"  # e.g. --sign "Developer ID Application: …"
fi
exec "$VENV/bin/python" main.py "${PASS[@]}"
