"""ComfyUI nodes for render-farm jobs. Copy this file into custom_nodes on every PC.

They let one PC do the text and picture encoding while other PCs do only the heavy sampling.
"""
import os

import folder_paths
import numpy as np
import torch


def _in(name):
    return os.path.join(folder_paths.get_input_directory(), "fanedit", os.path.basename(name))


class FanEditFrames:
    """Loads the prepared frames and masks of one job."""

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"name": ("STRING", {"default": ""})}}

    RETURN_TYPES, FUNCTION, CATEGORY = ("IMAGE", "MASK", "IMAGE"), "go", "fanedit"

    @classmethod
    def IS_CHANGED(cls, name):
        return os.path.getmtime(_in(name))

    def go(self, name):
        z = np.load(_in(name))
        ctl = torch.from_numpy(z["ctl"]).float() / 255
        return ctl, torch.from_numpy(z["msk"]).float(), torch.from_numpy(z["ini"]).float() / 255 if "ini" in z.files else ctl


class FanEditSave:
    """Stores conditioning and latent in one file."""

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"latent": ("LATENT",), "name": ("STRING", {"default": ""})}, "optional": {"positive": ("CONDITIONING",), "negative": ("CONDITIONING",)}}

    RETURN_TYPES, FUNCTION, CATEGORY, OUTPUT_NODE = (), "go", "fanedit", True

    def go(self, latent, name, positive=None, negative=None):
        d = os.path.join(folder_paths.get_output_directory(), "fanedit")
        os.makedirs(d, exist_ok=True)
        f = os.path.join(d, os.path.basename(name))
        torch.save({"latent": latent, "positive": positive, "negative": negative}, f + ".tmp")
        os.replace(f + ".tmp", f)
        return {}


class FanEditLoad:
    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"name": ("STRING", {"default": ""})}}

    RETURN_TYPES, FUNCTION, CATEGORY = ("CONDITIONING", "CONDITIONING", "LATENT"), "go", "fanedit"

    @classmethod
    def IS_CHANGED(cls, name):
        return os.path.getmtime(_in(name))

    def go(self, name):
        p = torch.load(_in(name), map_location="cpu", weights_only=True)
        return p["positive"], p["negative"], p["latent"]


class FanEditTest:
    """Empty input for Wan VACE, to measure a PC that has neither the text model nor a film."""

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {k: ("INT", {"default": d, "min": 1, "max": 4096}) for k, d in (("width", 832), ("height", 480), ("frames", 17))}}

    RETURN_TYPES, FUNCTION, CATEGORY = ("CONDITIONING", "LATENT"), "go", "fanedit"

    def go(self, width, height, frames):
        t, h, w = (frames - 1) // 4 + 1, height // 8, width // 8
        extra = {"vace_frames": [torch.zeros(1, 32, t, h, w)], "vace_mask": [torch.ones(1, 64, t, h, w)], "vace_strength": [1.0]}
        return [[torch.zeros(1, 512, 4096), extra]], {"samples": torch.zeros(1, 16, t, h, w)}


NODE_CLASS_MAPPINGS = {c.__name__: c for c in (FanEditFrames, FanEditSave, FanEditLoad, FanEditTest)}
