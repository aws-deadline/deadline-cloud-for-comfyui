# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
"""Installer-owned ComfyUI loader. The payload stays in the installer's prefix."""

import hashlib
import importlib.util
import sys
from pathlib import Path

_payload = Path((Path(__file__).parent / "deadline_payload_path.txt").read_text(encoding="utf-8"))
_entry = _payload / "__init__.py"
if not _entry.is_file():
    raise ImportError(f"Deadline Cloud payload is missing at {_payload}. Run its installer again.")

# A repeated loader import must not register the HTTP routes a second time.
_name = "_deadline_cloud_comfyui_" + hashlib.sha256(str(_payload).encode("utf-8")).hexdigest()[:16]
_module = sys.modules.get(_name)
if _module is None:
    _spec = importlib.util.spec_from_file_location(
        _name, _entry, submodule_search_locations=[str(_payload)]
    )
    if _spec is None or _spec.loader is None:
        raise ImportError(f"Cannot load Deadline Cloud from {_entry}")
    _module = importlib.util.module_from_spec(_spec)
    sys.modules[_name] = _module
    try:
        _spec.loader.exec_module(_module)
    except BaseException:
        sys.modules.pop(_name, None)
        raise

NODE_CLASS_MAPPINGS = _module.NODE_CLASS_MAPPINGS
NODE_DISPLAY_NAME_MAPPINGS = _module.NODE_DISPLAY_NAME_MAPPINGS
WEB_DIRECTORY = str((_payload / _module.WEB_DIRECTORY).resolve())
__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS", "WEB_DIRECTORY"]
