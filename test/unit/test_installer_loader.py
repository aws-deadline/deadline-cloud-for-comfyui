# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
"""Unit fixtures for the installer-owned loader, without a ComfyUI installation."""

import importlib.util
import sys
from pathlib import Path

import pytest

LOADER = Path(__file__).resolve().parents[2] / "installer" / "comfyui_loader.py"


def load(loader):
    spec = importlib.util.spec_from_file_location("comfyui_loader_fixture", loader)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_loader_preserves_payload_relative_paths_and_registers_once(tmp_path):
    payload = tmp_path / "Owned payload ' ü" / "custom_nodes" / "deadline-cloud-for-comfyui"
    payload.mkdir(parents=True)
    (payload / "__init__.py").write_text(
        "from pathlib import Path\n"
        'WEB_DIRECTORY = "./src/web"\n'
        'NODE_CLASS_MAPPINGS = {"payload": Path(__file__).parent}\n'
        "NODE_DISPLAY_NAME_MAPPINGS = {}\n"
        'marker = Path(__file__).parent / "imported"\n'
        'marker.write_text(marker.read_text() + "x" if marker.exists() else "x")\n'
    )
    registration = tmp_path / "ComfyUI" / "custom_nodes" / "deadline-cloud-for-comfyui"
    registration.mkdir(parents=True)
    loader = registration / "__init__.py"
    loader.write_bytes(LOADER.read_bytes())
    (registration / "deadline_payload_path.txt").write_text(str(payload), encoding="utf-8")
    before = set(sys.modules)
    try:
        first = load(loader)
        second = load(loader)
        assert first.WEB_DIRECTORY == str((payload / "src/web").resolve())
        assert first.NODE_CLASS_MAPPINGS == {"payload": payload}
        assert first.NODE_CLASS_MAPPINGS is second.NODE_CLASS_MAPPINGS
        assert (payload / "imported").read_text() == "x"
        assert (registration / "deadline_payload_path.txt").read_text(encoding="utf-8") == str(
            payload
        )
    finally:
        for name in set(sys.modules) - before:
            if name.startswith("_deadline_cloud_comfyui_"):
                sys.modules.pop(name)


def test_loader_reports_missing_payload(tmp_path):
    loader = tmp_path / "__init__.py"
    loader.write_bytes(LOADER.read_bytes())
    (tmp_path / "deadline_payload_path.txt").write_text(str(tmp_path / "missing"))
    with pytest.raises(ImportError, match="payload is missing"):
        load(loader)
