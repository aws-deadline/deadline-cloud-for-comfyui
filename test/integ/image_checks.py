# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
"""Compare candidate PNGs with the checked-in, specification-derived synthetic golden."""

from pathlib import Path

from PIL import Image


def check_png_against_golden(actual_path: Path, golden_path: Path) -> None:
    """Validate the golden's fixed pixel contract and compare every candidate pixel."""
    with Image.open(golden_path) as golden, Image.open(actual_path) as actual:
        assert golden.format == "PNG"
        assert golden.size == (64, 64)
        assert golden.mode == "RGB"
        assert golden.tobytes() == bytes((17, 34, 51)) * (64 * 64)
        assert actual.format == golden.format, actual_path
        assert actual.size == golden.size, actual_path
        assert actual.mode == golden.mode, actual_path
        assert actual.tobytes() == golden.tobytes(), actual_path
