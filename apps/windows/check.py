"""Offline diagnostic using synthetic inputs only. Run with the bundled Python."""
import json
from pathlib import Path
import sys
import tempfile

import numpy as np

root = Path(__file__).resolve().parent
sys.path.insert(0, str(root / "engine"))
import engine
import regions
import tubes
import fast_simplification
import trimesh
gpu = sys.argv[1] if len(sys.argv) > 1 else "cpu"
if gpu.startswith("cuda:"):
    from inference.cuda import load_runtime
    ort = load_runtime(root)
    provider = "CUDAExecutionProvider"
else:
    import onnxruntime as ort
    provider = "DmlExecutionProvider"
from inference.onnx_backend import Predictor

import dicom_source
dicom_source._libarchive()
print("Providers:", ort.get_available_providers())
for task in (117, 291):
    folder = root / "weights" / f"Dataset{task}"
    config = json.loads((folder / "inference.json").read_text())
    patch = np.random.default_rng(task).standard_normal(config["patch_size"], dtype=np.float32)
    reference = Predictor(folder, config, "cpu")(patch).argmax(0)
    print(task, "CPU OK")
    if gpu != "cpu":
        with tempfile.TemporaryDirectory() as tmp:
            model = Predictor(folder, config, gpu, profile=str(Path(tmp) / "test"))
            result = model(patch).argmax(0)
            if model.device == "cpu":
                raise RuntimeError("GPU unavailable or fell back to CPU")
            events = json.loads(Path(model.session.end_profiling()).read_text(encoding="utf8"))
            count = sum(e.get("args", {}).get("provider") == provider for e in events)
            agreement = np.mean(reference == result)
            print(task, model.device, "GPU kernel events:", count, "CPU agreement:", agreement)
            if not count or agreement < 0.999:
                raise RuntimeError("Check GPU execution and numerical results")
            del model
print("PASS")
