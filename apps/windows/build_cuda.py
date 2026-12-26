"""Optional Windows runtime overlay. No changes to the DirectML installation."""
from hashlib import file_digest
from pathlib import Path
from subprocess import run
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZIP_DEFLATED
import json

version = json.loads(Path("package.json").read_text())["version"]
dest = Path("dist/windows") / version
dest.mkdir(parents=True, exist_ok=True)
output = dest / f"Lung3D-{version}-Windows-x64-R7-CUDA.zip"
with TemporaryDirectory(dir=dest) as temp:
    target = Path(temp) / "Lung3D/cuda"
    run(["uv", "pip", "install", "--target", target, "--python-version", "3.12",
         "--python-platform", "x86_64-pc-windows-msvc", "--only-binary", ":all:",
         "--no-deps", "-r", "apps/windows/requirements-cuda.txt"], check=True)
    archive = Path(temp) / output.name
    with ZipFile(archive, "w", ZIP_DEFLATED, compresslevel=3) as z:
        for path in sorted(target.rglob("*")):
            parts = path.relative_to(target).parts
            if not path.is_file() or "__pycache__" in parts or parts[0] in ("bin", ".lock"):
                continue
            if parts[0] == "nvidia" and path.suffix.lower() != ".dll":
                continue
            z.write(path, path.relative_to(temp))
    with ZipFile(archive) as z:
        if z.testzip() or "Lung3D/cuda/onnxruntime/capi/onnxruntime_providers_cuda.dll" not in z.namelist():
            raise ValueError("Invalid CUDA package")
    archive.replace(output)
with output.open("rb") as f:
    print(output, file_digest(f, "sha256").hexdigest())
