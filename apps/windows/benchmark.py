"""Run one cold and three repeat reconstructions, keeping all CT data local."""
import json
import os
from pathlib import Path
from statistics import median
import subprocess
import sys
import threading
import re

root = Path(__file__).resolve().parent
windows = sys.platform == "win32"
if not windows:
    root = Path(sys.executable).resolve().parents[2]
engine = root / "engine/engine.py" if windows else root / "engine.py"
if len(sys.argv) != 3:
    sys.exit("benchmark.py <CT path> <cpu | DirectML index | cuda:index | mps>")
device = sys.argv[2]
if not windows and device != "mps":
    sys.exit("Use mps on macOS")
# Collect only structured records, never raw stderr or engine messages.
rows = []
digests = []
peak = {}
stop = threading.Event()


def sample_vram():
    # Whole-board memory, including other applications. Never collect process names.
    smi = Path(os.environ["SystemRoot"]) / "System32/nvidia-smi.exe"
    while smi.is_file() and not stop.is_set():
        try:
            result = subprocess.run([smi, "--query-gpu=index,memory.used", "--format=csv,noheader,nounits"],
                                    capture_output=True, timeout=4, check=True, text=True)
            for line in result.stdout.splitlines():
                gpu, used = map(int, line.split(","))
                peak[gpu] = max(peak.get(gpu, 0), used)
        except (OSError, ValueError, subprocess.SubprocessError):
            return
        stop.wait(1)



def collect(stream):
    for line in stream:
        if line.startswith("L3D timing "):
            rows.append(line.strip())
        elif re.fullmatch(r"L3D digest [a-z]+ [0-9a-f]{64}", line.strip()):
            digests.append(line.strip())

with subprocess.Popen([sys.executable, "-I", "-X", "utf8", "-Bu", str(engine)],
                      env={**os.environ, "LUNG_PIPE": "1", "LUNG_RUNTIME": str(root), "LUNG_TIMING": "stderr"},
                      stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                      encoding="utf8", errors="replace") as proc:
    reader = threading.Thread(target=collect, args=(proc.stderr,), daemon=True)
    reader.start()
    if windows:
        sampler = threading.Thread(target=sample_vram, daemon=True)
        sampler.start()
    def request(op, field, **args):
        proc.stdin.write(json.dumps(dict(op=op, **args)) + "\n")
        proc.stdin.flush()
        for line in proc.stdout:
            event = json.loads(line)
            if "error" in event or "buildError" in event:
                raise RuntimeError("Failed: " + op)
            if field in event:
                return event
        raise RuntimeError("Engine stopped")
    try:
        for i in range(4):
            print("Run", i+1, flush=True)
            request("open", "groups", path=str(Path(sys.argv[1]).resolve()))
            request("select", "meta", index=0)
            result = request("build", "model", device=device)
            if not all(result.get(k) for k in ("original", "regions", "lobar")):
                raise RuntimeError("Incomplete geometry")
            del result
    finally:
        stop.set()
        if windows:
            sampler.join()
        proc.stdin.close()
        proc.wait()
        reader.join()
for index, used in peak.items():
    print("NVIDIA-SMI", index, "sampled_board_peak_MiB", used)
for digest in dict.fromkeys(digests):
    print(digest, "runs", digests.count(digest))
for row in rows:
    print(row)
expected = "cuda" if device.startswith("cuda:") else "directml" if device.isdigit() else device
inference = [r for r in rows if r.startswith("L3D timing infer ")]
if len(inference) != 8 or any(f"backend={expected} fallback=0" not in r for r in inference):
    sys.exit("Missing network or backend changed. Discard these runs.")
for stage in dict.fromkeys(r.split(" ms=")[0] for r in rows):
    values = [int(re.search(r"ms=(\d+)", r)[1]) for r in rows if r.startswith(stage+" ")]
    if len(values) == 4:
        print(stage, "first_ms", values[0], "median_ms", median(values[1:]))
