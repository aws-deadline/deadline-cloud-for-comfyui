# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
"""
The routes' fixture, which replaces ComfyUI's `server` and `folder_paths` modules with stubs and
imports routes.py fresh. The route tests in test_routes.py and test_update_check.py share it.
"""

import importlib
import json
import sys
import types

import pytest
from aiohttp import web

from deadline.comfyui_submitter import submit


class FakePromptServer:
    instance: "FakePromptServer"

    def __init__(self):
        self.routes = web.RouteTableDef()
        self.events: list[tuple[str, dict]] = []
        # The client each event went to, or None for every client.
        self.sids: list[str | None] = []
        # What ComfyUI calls with each queued prompt's request.
        self.prompt_handlers: list = []

    def add_on_prompt_handler(self, handler):
        self.prompt_handlers.append(handler)

    def send_sync(self, event, data, sid=None):
        self.events.append((event, data))
        self.sids.append(sid)


@pytest.fixture
def comfy(monkeypatch, tmp_path):
    prompt_server = FakePromptServer()
    FakePromptServer.instance = prompt_server
    monkeypatch.setitem(sys.modules, "server", types.SimpleNamespace(PromptServer=FakePromptServer))
    monkeypatch.setitem(
        sys.modules,
        "folder_paths",
        types.SimpleNamespace(
            get_user_directory=lambda: str(tmp_path / "user"),
            get_output_directory=lambda: str(tmp_path / "output"),
            get_input_directory=lambda: str(tmp_path / "input"),
            get_temp_directory=lambda: str(tmp_path / "temp"),
            folder_names_and_paths={
                "checkpoints": ([str(tmp_path / "models" / "checkpoints")], {".safetensors"}),
                "vae": ([str(tmp_path / "models" / "vae")], {".safetensors"}),
                "loras": ([str(tmp_path / "models" / "loras")], {".safetensors"}),
            },
        ),
    )
    # No ComfyUI version, so jobs keep the template's Conda Packages unless a test sets COMFY_SPEC.
    monkeypatch.setitem(sys.modules, "comfyui_version", None)
    monkeypatch.delitem(sys.modules, "deadline.comfyui_submitter.routes", raising=False)
    routes = importlib.import_module("deadline.comfyui_submitter.routes")
    # Tests read the bundle after submitting, so it's kept. test_submitted_bundles_are_deleted
    # covers deleting it.
    remove_bundle = routes._remove_bundle
    monkeypatch.setattr(routes, "_remove_bundle", lambda bundle_dir: None)
    for var in (
        submit.TEMPLATE_ENV_VAR,
        submit.CONDA_CHANNELS_ENV_VAR,
    ):
        monkeypatch.delenv(var, raising=False)
    config = tmp_path / "config.json"
    config.write_text(json.dumps({"conda_channels": "s3://bucket/Conda/Default conda-forge"}))
    monkeypatch.setenv(submit.CONFIG_ENV_VAR, str(config))
    return types.SimpleNamespace(
        routes=routes, server=prompt_server, tmp_path=tmp_path, remove_bundle=remove_bundle
    )
