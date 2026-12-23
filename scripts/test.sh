#!/bin/bash
set -eu
root=$(cd "$(dirname "$0")/.." && pwd)
export LUNG_RUNTIME="${LUNG_RUNTIME:-$root/dist/macos/Lung3D.app/Contents/Resources}"
export PYTHONPATH="$root/engine/lung3d"
python="$LUNG_RUNTIME/python/bin/python3.12"
if [ "$(uname -s)" = Darwin ]; then
  (
    build=$(mktemp -d "${TMPDIR:-/tmp}/lung-updates.XXXXXXXX")
    trap 'rm -f "$build/updates"; rmdir "$build"' EXIT
    swiftc -module-cache-path "${TMPDIR:-/tmp}/lung-swift" "$root/apps/macos/Sources/Updates.swift" \
      "$root/tests/macos/UpdatesTest.swift" -o "$build/updates"
    "$build/updates"
  )
fi
if [ "$#" -eq 0 ]; then
  exec "$python" -B -m unittest discover -s "$root/tests/engine"
fi
dir=$(mktemp -d "${TMPDIR:-/tmp}/lung-test.XXXXXXXX")
trap 'rm -f "$dir/test.npy" "$dir/check.lung3d"; rmdir "$dir"' EXIT
for test in smoke.py verify.py; do
  "$python" -B "$root/tests/integration/$test" "$1" "$dir"
done
