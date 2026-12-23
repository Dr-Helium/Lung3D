#!/bin/bash
set -eu
cd "$(dirname "$0")/../.."
venv=local/.venv
if [ ! -x "$venv/bin/python" ] || [ ! -d models/source ]; then
  echo "请按 README 配置 local/.venv 和 models/source 后再构建" >&2
  exit 1
fi
R=${1:-dist/macos/Lung3D.app/Contents/Resources}
mkdir -p "$R"
if [ -e "$R/python" ] || [ -e "$R/weights" ]; then
  echo "请通过 apps/macos/build.sh 构建新的运行环境" >&2
  exit 1
fi
"$venv/bin/python" -IB scripts/models/export.py "$PWD/models/source" "$R/weights"
base=$("$venv/bin/python" -IB -c 'import sys; print(sys.base_prefix)')
cp -Rc "$base/" "$R/python"
# Keep DICOM codecs and VTK intact. Exclusions apply only to the staged copy.
rsync -a --exclude='/torch/include/' --exclude='__pycache__/' \
  --exclude='/SimpleITK*/' --exclude='/simpleitk-*.dist-info/' \
  --exclude='/pyarrow*/' --exclude='/pandas*/' --exclude='/sklearn/' \
  --exclude='/scikit_learn*/' --exclude='/dipy*/' --exclude='/matplotlib*/' \
  --exclude='/fontTools/' --exclude='/fonttools-*.dist-info/' \
  "$venv/lib/python3.12/site-packages/" "$R/python/lib/python3.12/site-packages/"
