# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
"""Synthetic CPU-only nodes for exercising model attachments and ComfyUI execution.

The checkpoint is a generated JSON sentinel, not trained weights. Only this test
loader understands it; the sampler emits its RGB color without neural inference.
"""

from __future__ import annotations

import json
from typing import Any

import folder_paths


class DeadlineTestModelLoader:
    @classmethod
    def INPUT_TYPES(cls) -> dict[str, Any]:
        return {"required": {"ckpt_name": (folder_paths.get_filename_list("checkpoints"),)}}

    RETURN_TYPES = ("DEADLINE_TEST_MODEL",)
    FUNCTION = "load"
    CATEGORY = "Deadline Cloud tests"

    def load(self, ckpt_name: str) -> tuple[tuple[int, int, int]]:
        path = folder_paths.get_full_path_or_raise("checkpoints", ckpt_name)
        with open(path, encoding="utf-8") as model_file:
            color = json.load(model_file)
        if (
            not isinstance(color, list)
            or len(color) != 3
            or any(type(channel) is not int or not 0 <= channel <= 255 for channel in color)
        ):
            raise ValueError("The mock checkpoint must contain three RGB byte values.")
        return ((color[0], color[1], color[2]),)


class DeadlineTestSampler:
    @classmethod
    def INPUT_TYPES(cls) -> dict[str, Any]:
        return {"required": {"model": ("DEADLINE_TEST_MODEL",)}}

    RETURN_TYPES = ("IMAGE",)
    FUNCTION = "sample"
    CATEGORY = "Deadline Cloud tests"

    def sample(self, model: tuple[int, int, int]) -> tuple[Any]:
        # Imported only when ComfyUI executes this node; unit tests can check the
        # sentinel loader without installing PyTorch in the submitter environment.
        import torch

        color = torch.tensor(model, dtype=torch.float32, device="cpu") / 255.0
        return (color.reshape(1, 1, 1, 3).expand(1, 64, 64, 3).clone(),)


NODE_CLASS_MAPPINGS = {
    "DeadlineTestModelLoader": DeadlineTestModelLoader,
    "DeadlineTestSampler": DeadlineTestSampler,
}
