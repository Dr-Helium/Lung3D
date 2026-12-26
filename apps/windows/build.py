"""Cross-build a portable Windows x64 directory and ZIP from the repository root."""
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
from subprocess import run
import sys
import tempfile
from zipfile import ZipFile, ZIP_DEFLATED

here = Path("apps/windows")
cache = Path("local/windows")
cache.mkdir(parents=True, exist_ok=True)
version = json.loads(Path("package.json").read_text())["version"]
dest = Path("dist/windows") / version
dest.mkdir(parents=True, exist_ok=True)


def command(*args, **kwargs):
    run(args, check=True, **kwargs)


def download(name, url, digest):
    path = cache / name
    if not path.exists() or sha256(path.read_bytes()).hexdigest() != digest:
        command("curl", "-fsSL", "--retry", "3", url, "-o", path)
    if sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError(f"Checksum mismatch: {name}")
    return path


def prepare_weights():
    source = Path(os.environ.get("LUNG_RUNTIME", "dist/macos/Lung3D.app/Contents/Resources")) / "weights"
    if not source.is_dir():
        source = cache / "source"
        command(sys.executable, "scripts/models/export.py", "models/source", source)
    command("uv", "pip", "install", "--target", cache / "export", "--python", sys.executable,
            "--no-deps", "onnx==1.18.0", "onnxruntime==1.22.0", "protobuf==7.37.1", "flatbuffers==26.12.11")
    command(sys.executable, here / "export.py", source, cache / "weights",
            env={**os.environ, "PYTHONPATH": str(cache / "export")})


def build(app):
    command("dotnet", "publish", here, "-c", "Release", "-o", app,
            "-p:UseSharedCompilation=false", f"-p:Version={version}",
            *(["--no-restore"] if os.getenv("NO_RESTORE") else []))
    js = run(["node", "-e", """
        const result = require('esbuild').buildSync({
            entryPoints:['packages/workbench/src/desktop.js'], bundle:true, minify:true, write:false
        })
        process.stdout.write(result.outputFiles[0].text)
    """], stdout=-1, check=True).stdout.decode()
    html = Path("packages/workbench/index.html").read_text(encoding="utf8")
    (app / "index.html").write_text(html.replace("/*BUNDLE*/", js), encoding="utf8")
    for folder in ("", "inference"):
        target = app / "engine" / folder
        target.mkdir(parents=True, exist_ok=True)
        for path in (Path("engine/lung3d") / folder).glob("*.py"):
            shutil.copyfile(path, target / path.name)
    for task in (117, 291):
        folder = Path("weights") / f"Dataset{task}"
        (app / folder).mkdir(parents=True)
        for name in ("inference.json", "network.onnx"):
            shutil.copyfile(cache / folder / name, app / folder / name)
    python = app / "python"
    with ZipFile(download("python.zip", "https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip",
                          "4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3")) as z:
        z.extractall(python)
    (python / "python312._pth").write_text("python312.zip\n.\nLib/site-packages\n")
    with ZipFile(download("lib.zip", "https://api.nuget.org/v3-flatcontainer/libarchive.net/0.3.2/libarchive.net.0.3.2.nupkg",
                          "69b99471245553dbddf6922a770dcff9f986b86281ebb0937299f8489e533ed2")) as z:
        (app / "engine/archive.dll").write_bytes(z.read("runtimes/win-x64/native/archive.dll"))
        (app / "archive-notices.txt").write_bytes(z.read("THIRD-PARTY-NOTICES.txt"))
    command("uv", "pip", "install", "--target", python / "Lib/site-packages", "--python-version", "3.12",
            "--python-platform", "x86_64-pc-windows-msvc", "--only-binary", ":all:", "--offline" if os.getenv("NO_RESTORE") else "--no-progress",
            "-r", here / "requirements.txt")
    shutil.copy("LICENSE", app)
    shutil.copy(here / "THIRD-PARTY-NOTICES.txt", app / "model-viewer-notices.txt")
    shutil.copy(here / "check.py", app)
    shutil.copy(here / "benchmark.py", app)
    shutil.copy(here / "README.txt", app)
    for path in app.rglob("*"):
        if path.is_file() and (path.suffix.lower() in {".dcm", ".whl", ".pdb"} or
                               set(path.parts) & {"test_files", "charset_files", "__pycache__"}):
            path.unlink()


if __name__ == "__main__":
    if not os.getenv("REUSE_ONNX"):
        prepare_weights()
    with tempfile.TemporaryDirectory(dir=dest) as stage:
        app = Path(stage) / "Lung3D"
        build(app)
        output = dest / f"Lung3D-{version}-Windows-x64.zip"
        archive = Path(stage) / output.name
        with ZipFile(archive, "w", ZIP_DEFLATED, compresslevel=4) as z:
            for path in sorted(app.rglob("*")):
                if path.is_file():
                    z.write(path, path.relative_to(stage))
        with ZipFile(archive) as z:
            if z.testzip() is not None:
                raise ValueError("Invalid archive")
        archive.replace(output)
        print(output, sha256(output.read_bytes()).hexdigest())
