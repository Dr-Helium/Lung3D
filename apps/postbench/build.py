"""Build independent, offline PostBench bundles from the local Lung3D runtimes."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
from zipfile import ZipFile, ZIP_DEFLATED

source = Path(__file__).resolve().parent
repo = source.parents[1]
version = json.loads((repo / "package.json").read_text())["version"]
out = repo / "dist/postbench"
out.mkdir(parents=True, exist_ok=True)


def build(platform):
    windows = platform == "windows"
    name = "PostBench2-Windows-x64" if windows else "PostBench2-macOS-arm64"
    target = out / name
    if target.exists():
        raise FileExistsError("Move the previous test folder including logs before rebuilding: " + name)
    target.mkdir()
    if windows:
        base = repo / "dist/windows" / version / f"Lung3D-{version}-Windows-x64.zip"
        with ZipFile(base) as archive:
            for item in archive.infolist():
                if not item.filename.startswith("Lung3D/"):
                    continue
                path = Path(item.filename).relative_to("Lung3D")
                if ".." in path.parts or path.parts[0] not in ("python", "engine", "weights", "archive-notices.txt"):
                    continue
                dest = target / path
                dest.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(item) as src, dest.open("wb") as dst:
                    shutil.copyfileobj(src, dst)
        launch = target / "Start.cmd"
        launch.write_bytes((source / launch.name).read_text().replace("\n", "\r\n").encode())
    else:
        root = repo / "dist/macos/Lung3D.app/Contents/Resources"
        for folder in ("python", "weights"):
            shutil.copytree(root / folder, target / folder, symlinks=True,
                            ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".DS_Store", "*.dcm"))
        for folder in ("", "inference"):
            dest = target / "engine" / folder
            dest.mkdir(parents=True, exist_ok=True)
            for f in (repo / "engine/lung3d" / folder).glob("*.py"):
                shutil.copy(f, dest)
        # Use the same FP32 ONNX exports as the Windows CPU trial.
        for task in ("Dataset117", "Dataset291"):
            folder = repo / "local/windows/weights" / task
            if json.loads((folder/"inference.json").read_text()) != json.loads((target/"weights"/task/"inference.json").read_text()):
                raise ValueError("ONNX configuration differs from Mac runtime")
            shutil.copy(folder / "network.onnx", target / "weights" / task)
        shutil.copytree(repo / "local/windows/export/onnxruntime", target / "cpu/onnxruntime",
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "datasets"))
        shutil.copy(source / "Start.command", target)
    suffix = ".cmd" if windows else ".command"
    launch = target / ("Start" + suffix)
    cpu_launch = target / ("CPU-only" + suffix)
    cpu_launch.write_bytes(launch.read_bytes()
                           .replace(b' %*', b' --cpu-only %*').replace(b' "$@"', b' --cpu-only "$@"'))
    cpu_launch.chmod(0o755)
    for module in ("runner.py", "hardware.py", "kernels.py", "cpubench.py"):
        (target / "bench").mkdir(exist_ok=True)
        shutil.copy(source / module, target / "bench")
    shutil.copy(source / "README.txt", target)
    shutil.copy(repo / "LICENSE", target)
    for f in target.rglob("*"):
        if f.suffix.lower() in (".dcm", ".lung3d", ".log", ".npy", ".npz", ".pem") and "python" not in f.parts:
            raise ValueError("Unexpected input")
    output = out / (name + ".zip")
    if windows:
        with ZipFile(output, "w", ZIP_DEFLATED, compresslevel=3) as z:
            for path in sorted(target.rglob("*")):
                if path.is_file():
                    z.write(path, path.relative_to(out))
        # A portable script-only companion for an existing R7 installation.
        companion = out / "PostBench2-for-R7.zip"
        with ZipFile(companion, "w", ZIP_DEFLATED) as z:
            for module in sorted((target / "bench").glob("*.py")):
                z.write(module, module.relative_to(target))
            z.write(launch, "PostBench2.cmd")
            z.write(cpu_launch, "PostBench2-CPU-only.cmd")
            z.writestr("PostBench2.txt", "R7 专用。请将本压缩包解压至含 Lung3D.exe 的同一目录。双击 PostBench2.cmd 即可。只需保留并回传 PostBench2-*.log。\n" +
                       (source / "README.txt").read_text().replace("Start.cmd", "PostBench2.cmd"))
    else:
        subprocess.run(["/usr/bin/zip", "-q", "-3", "-r", "-y", str(out / (name + ".tmp.zip")), name],
                       cwd=out, check=True)
        (out / (name + ".tmp.zip")).replace(output)
    with ZipFile(output) as z:
        if z.testzip() or any(n.lower().endswith((".dcm",".lung3d",".log")) for n in z.namelist()):
            raise ValueError("Invalid benchmark package")
    print(output, output.stat().st_size)


if __name__ == "__main__":
    for platform in sys.argv[1:] or ("macos", "windows"):
        if platform not in ("macos", "windows"):
            raise SystemExit("macos | windows")
        build(platform)
