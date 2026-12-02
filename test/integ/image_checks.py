# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
"""Compare candidate PNGs with the checked-in, specification-derived synthetic golden."""

from pathlib import Path

from PIL import Image


def check_png_against_golden(actual_path: Path, golden_path: Path) -> None:
    """Require PNGs with matching dimensions, color modes and decoded pixel bytes."""
    with Image.open(golden_path) as golden, Image.open(actual_path) as actual:
        assert golden.format == "PNG", golden_path
        assert actual.format == "PNG", actual_path
        assert actual.size == golden.size, actual_path
        assert actual.mode == golden.mode, actual_path
        assert actual.tobytes() == golden.tobytes(), actual_path
