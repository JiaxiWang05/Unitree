#!/bin/bash
# Once on a Mac: puts the icon "G1 robot (practice)" on the desktop. From then on it gets every new version from GitHub by itself (open.sh).
#   bash panel/practice/install.sh
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd); P=${G1_PRACTICE:-$HOME/Library/G1-robot-practice}; FROM=${G1_PRACTICE_FROM:-$(git -C "$HERE" remote get-url origin)}
APP="${G1_PRACTICE_DESKTOP:-$HOME/Desktop}/G1 robot (practice).app"
mkdir -p "$P"; rm -rf "$P/new"
git clone -q --depth 1 --filter=blob:none --no-checkout -b "$(git ls-remote --exit-code --heads "$FROM" open-day-experience >/dev/null && echo open-day-experience || echo main)" "$FROM" "$P/new"
git -C "$P/new" sparse-checkout set --no-cone /panel/ /greeter/ /scripts/ /tests/ '/docs/*.md'
git -C "$P/new" checkout -q --detach
[[ -f $P/new/panel/practice/open.sh ]] || { rm -rf "$P/new"; echo "The version on GitHub has no practice yet."; exit 1; }
rm -rf "$P/src"; mv "$P/new" "$P/src"; rm -f "$P/good" "$P/bad" "$P/wrong"; cp "$P/src/panel/practice/open.sh" "$P/open.sh"   # the icon starts this copy; open.sh replaces it by every version that has worked
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"; cp "$P/src/panel/practice/icon.icns" "$APP/Contents/Resources/"
cat >"$APP/Contents/Info.plist" <<'X'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict><key>CFBundleName</key><string>G1 robot (practice)</string><key>CFBundleIdentifier</key><string>local.g1robot.practice</string><key>CFBundleExecutable</key><string>practice</string><key>CFBundleIconFile</key><string>icon</string><key>CFBundlePackageType</key><string>APPL</string><key>CFBundleShortVersionString</key><string>1.0</string><key>LSUIElement</key><true/></dict></plist>
X
printf '#!/bin/bash\nexec /bin/bash "$HOME/Library/G1-robot-practice/open.sh"\n' >"$APP/Contents/MacOS/practice"; chmod +x "$APP/Contents/MacOS/practice"
echo "Ready: the icon is on the desktop. Version: $(git -C "$P/src" log -1 --format='%h, %cd' --date=format:'%d %b %Y %H:%M')"
