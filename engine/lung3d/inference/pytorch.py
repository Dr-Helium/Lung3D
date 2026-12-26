"""One patch in, writable float32 class scores out."""
import os

import numpy as np


class Predictor:
    def __init__(self, folder, config, device=None):
        os.environ["PYTORCH_ENABLE_MPS_FALLBACK"] = "1"
        import torch
        from nnunetv2.utilities.get_network_from_plans import get_network_from_plans

        torch.set_num_threads(min(7, os.cpu_count() or 1))
        arch = config["architecture"]
        self.net = get_network_from_plans(
            arch["network_class_name"], arch["arch_kwargs"], arch["_kw_requires_import"],
            1, config["classes"], False, False,
        )
        weights = torch.load(folder / "network.pt", map_location="cpu", weights_only=True, mmap=True)
        self.net.load_state_dict(weights)
        self.net.eval()
        self.device = device or ("mps" if torch.backends.mps.is_available() else (
            "cuda" if torch.cuda.is_available() else "cpu"
        ))
        self.fallback = False
        try:
            self.net.to(self.device)
        except RuntimeError:
            if self.device == "cpu":
                raise
            self.net.cpu()
            self.fallback = True
            self.device = "cpu"

    def __call__(self, patch):
        import torch

        with torch.inference_mode():
            t = torch.from_numpy(patch.copy())[None, None]
            try:
                pred = self.net(t.to(self.device))[0].float().cpu().numpy()
                if np.isfinite(pred).all():
                    return pred
                del pred
            except RuntimeError:
                if self.device == "cpu":
                    raise
            if self.device == "cpu":
                raise ValueError("推理数值异常")
            self.fallback = True
            self.device = "cpu"
            pred = self.net.cpu()(t)[0].numpy()
            if not np.isfinite(pred).all():
                raise ValueError("推理数值异常")
            return pred
