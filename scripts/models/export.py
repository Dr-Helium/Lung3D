"""Convert trusted nnU-Net training artifacts to inference-only assets at build time."""
import json
import os
import sys
from pathlib import Path

import torch


def export(source, dest):
    for key in ("nnUNet_results", "nnUNet_raw", "nnUNet_preprocessed"):
        os.environ[key] = str(source)
    from nnunetv2.utilities.plans_handling.plans_handler import PlansManager

    for task in (117, 291):
        plans_file, = source.glob(f"Dataset{task}_*/**/plans.json")
        folder = plans_file.parent
        plans = json.loads(plans_file.read_text())
        config = PlansManager(plans).get_configuration("3d_fullres").configuration
        labels = json.loads((folder / "dataset.json").read_text())["labels"]
        model = dict(architecture=config["architecture"], classes=len(labels),
                     spacing=config["spacing"], patch_size=config["patch_size"],
                     intensity=plans["foreground_intensity_properties_per_channel"]["0"])
        # Only this build tool opens the original pickled training checkpoint.
        state = torch.load(folder / "fold_0/checkpoint_final.pth", map_location="cpu",
                           weights_only=False)["network_weights"]
        target = dest / f"Dataset{task}"
        target.mkdir(parents=True, exist_ok=True)
        torch.save(state, target / "network.pt")
        restored = torch.load(target / "network.pt", weights_only=True, mmap=True)
        if state.keys() != restored.keys() or any(
            state[k].dtype != restored[k].dtype or not torch.equal(state[k], restored[k])
            for k in state
        ):
            raise ValueError(f"Dataset{task} 权重校验失败")
        (target / "inference.json").write_text(json.dumps(model, indent=2))
        print(f"Dataset{task}: {len(state)} tensors verified")


if __name__ == "__main__":
    export(Path(sys.argv[1]), Path(sys.argv[2]))
