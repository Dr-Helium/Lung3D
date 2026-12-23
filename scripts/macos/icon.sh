#!/bin/bash
set -eu
cd "$(dirname "$0")/../.."
dir=$(mktemp -d /private/tmp/lungicon.XXXXXXXX)
dest="$dir/Lung3D.iconset"
mkdir "$dest"
swiftc -module-cache-path "${TMPDIR:-/tmp}/lung-swift" scripts/macos/icon.swift -o "$dir/icon"
"$dir/icon" "$dir/base.png"
for n in 16 32 128 256 512; do
 sips -z "$n" "$n" "$dir/base.png" --out "$dest/icon_${n}x${n}.png" >/dev/null
 sips -z "$((n*2))" "$((n*2))" "$dir/base.png" --out "$dest/icon_${n}x${n}@2x.png" >/dev/null
done
iconutil -c icns "$dest" -o dist/macos/Lung3D.app/Contents/Resources/Lung3D.icns
