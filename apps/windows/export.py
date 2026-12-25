"""Convert the same inference-only FP32 weights used by the Mac app."""
import json
from pathlib import Path
import shutil
import sys

import numpy as np
import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "engine/lung3d"))
from inference.pytorch import Predictor
from inference.onnx_backend import Predictor as WindowsPredictor


def convert(source, dest):
    dest.mkdir(exist_ok=True, parents=True)
    cfg = json.loads((source / "inference.json").read_text())
    net = Predictor(source, cfg, device="cpu").net
    patch = torch.randn(1, 1, *cfg["patch_size"], generator=torch.Generator().manual_seed(117))
    with torch.inference_mode():
        expected = net(patch)[0].numpy()
        torch.onnx.export(net, patch, str(dest / "network.onnx"), dynamo=False,
                          opset_version=17, input_names=["patch"], output_names=["scores"])
    actual = WindowsPredictor(dest, cfg, "cpu")(patch[0, 0].numpy())
    agreement = np.mean(actual.argmax(0) == expected.argmax(0))
    print(source.name, "agreement", agreement, "mean abs error", np.abs(actual-expected).mean())
    if agreement < 0.999 or np.abs(actual-expected).mean() > 0.001:
        raise ValueError("ONNX 输出与原网络差异过大")
    shutil.copyfile(source / "inference.json", dest / "inference.json")


if __name__ == "__main__":
    for name in ("Dataset117", "Dataset291"):
        convert(Path(sys.argv[1]) / name, Path(sys.argv[2]) / name)
