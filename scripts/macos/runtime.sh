#!/bin/bash
set -eu
cd "$(dirname "$0")/../.."
D=${DEMO:-$HOME/Documents/CodexWorkplace/lung0136}
R=${1:-dist/macos/Lung3D.app/Contents/Resources}
mkdir -p "$R"
if [ -e "$R/python" ] || [ -e "$R/weights" ]; then
  echo "请通过 apps/macos/build.sh 构建新的运行环境" >&2
  exit 1
fi
"$D/.venv/bin/python" -IB scripts/models/export.py "$D/raw/weights" "$R/weights"
cp -Rc "$HOME/.local/share/uv/python/cpython-3.12-macos-aarch64-none/" "$R/python"
# Keep DICOM codecs and VTK intact. Exclusions apply only to the staged copy.
rsync -a --exclude='/torch/include/' --exclude='__pycache__/' \
  --exclude='/SimpleITK*/' --exclude='/simpleitk-*.dist-info/' \
  --exclude='/pyarrow*/' --exclude='/pandas*/' --exclude='/sklearn/' \
  --exclude='/scikit_learn*/' --exclude='/dipy*/' --exclude='/matplotlib*/' \
  --exclude='/fontTools/' --exclude='/fonttools-*.dist-info/' \
  "$D/.venv/lib/python3.12/site-packages/" "$R/python/lib/python3.12/site-packages/"
