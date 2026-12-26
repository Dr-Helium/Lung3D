#!/bin/bash
set -eu
cd "$(dirname "$0")/../.."
R=dist/macos/Lung3D.app/Contents/Resources
mkdir -p "$R" dist/macos/Lung3D.app/Contents/MacOS
# Stage both components together. Never mix raw training checkpoints and
# inference-only models or copy the new packages over an old site-packages.
if [ "${REBUILD_RUNTIME:-0}" = 1 ] || [ ! -x "$R/python/bin/python3.12" ] ||
   [ ! -f "$R/weights/Dataset117/network.pt" ] || [ ! -f "$R/weights/Dataset291/network.pt" ] ||
   [ ! -f "$R/weights/Dataset117/inference.json" ] || [ ! -f "$R/weights/Dataset291/inference.json" ]; then
  mkdir -p local
  stage=$(mktemp -d local/runtime.XXXXXXXX)
  bash scripts/macos/runtime.sh "$stage"
  if [ -e "$R/python" ] || [ -e "$R/weights" ]; then
    backup=$(mktemp -d local/previous-runtime.XXXXXXXX)
    echo "Previous runtime: $backup"
    for part in python weights; do
      if [ -e "$R/$part" ]; then mv "$R/$part" "$backup/"; fi
    done
  fi
  mv "$stage/python" "$stage/weights" "$R/"
  rmdir "$stage"
fi
cp apps/macos/Resources/Info.plist dist/macos/Lung3D.app/Contents/
test -f "$R/Lung3D.icns" || bash scripts/macos/icon.sh
# Retire ONNX assets left by earlier Mac test builds, including partial builds.
retired=""
for part in cpu weights/Dataset{117,291}/network.onnx inference/{cpu,isolated,onnx_backend}.py; do
  if [ -e "$R/$part" ]; then
    if [ -z "${retired:-}" ]; then
      mkdir -p local
      retired=$(mktemp -d local/previous-cpu.XXXXXXXX)
    fi
    mkdir -p "$retired/$(dirname "$part")"
    mv "$R/$part" "$retired/$part"
  fi
done
rsync -a --exclude='/inference/cpu.py' --exclude='/inference/isolated.py' --exclude='/inference/onnx_backend.py' --include='*/' --include='*.py' --exclude='*' engine/lung3d/ "$R/"
node - <<'JS'
const fs=require('fs'),esbuild=require('esbuild')
const js=esbuild.buildSync({entryPoints:['packages/workbench/src/desktop.js'],bundle:true,minify:true,write:false}).outputFiles[0].text
fs.writeFileSync('dist/macos/Lung3D.app/Contents/Resources/index.html',fs.readFileSync('packages/workbench/index.html','utf8').replace('/*BUNDLE*/',()=>js))
JS
swiftc -module-cache-path "${TMPDIR:-/tmp}/lung-swift" apps/macos/Sources/*.swift -o dist/macos/Lung3D.app/Contents/MacOS/Lung3D
