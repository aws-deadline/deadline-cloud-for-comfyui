# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
"""
Tests for the fixes from the code review of the value nodes (M1-M3, L1-L8), and for the warning
that lists run in pairs. The frontend's (M3, L5) are in test_value_nodes_frontend.py.
"""

from __future__ import annotations

import importlib
import json
import os
import stat
import subprocess
import sys
import textwrap
import time
import types
from pathlib import Path

import pytest
import yaml
from aiohttp import web

from deadline.comfyui_submitter import submit, tasks

from .test_template_script import TEMPLATE, environment_values, run_enter

POSIX_ONLY = pytest.mark.skipif(os.name == "nt", reason="The stand-in comfy is a POSIX script")


def int_values(values: str = "", end: int = 4, title: str = "Int Values") -> dict:
    return {
        "class_type": "DeadlineIntValues",
        "inputs": {
            "mode": "List" if values else "Range",
            "start": 1,
            "end": end,
            "step": 1,
            "values": values,
        },
        "_meta": {"title": title},
    }


def float_values(values: str) -> dict:
    return {
        "class_type": "DeadlineFloatValues",
        "inputs": {"mode": "List", "start": 0.0, "end": 1.0, "step": 0.5, "values": values},
        "_meta": {"title": "Float Values"},
    }


def save(images: list, prefix: object = "ComfyUI") -> dict:
    return {
        "class_type": "SaveImage",
        "inputs": {"images": images, "filename_prefix": prefix},
        "_meta": {"title": "Save Image"},
    }


def sampler(**inputs: object) -> dict:
    return {"class_type": "KSampler", "inputs": inputs, "_meta": {"title": "KSampler"}}


def injected(prompt: dict) -> list[dict]:
    """The nodes a local run's naming added to a prompt."""
    return [
        node for node in prompt.values() if (node.get("_meta") or {}).get(tasks.LOCAL_META) is True
    ]


# M1: the worker never writes into InputDir.


@POSIX_ONLY
def test_the_server_reads_a_session_mirror_of_the_input_directory(tmp_path):
    """
    ComfyUI's input directory is a folder in the session: a folder for each of InputDir's folders
    and a link to each of its files, so nothing on the worker writes into InputDir, which can be a
    studio's shared, read-only folder.
    """
    inputs = tmp_path / "shared input"
    (inputs / "products").mkdir(parents=True)
    (inputs / "fox.png").write_bytes(b"fox")
    (inputs / "products" / "shoe.png").write_bytes(b"shoe")
    before = sorted(str(path.relative_to(inputs)) for path in inputs.rglob("*"))
    inputs.chmod(stat.S_IRUSR | stat.S_IXUSR)
    (inputs / "products").chmod(stat.S_IRUSR | stat.S_IXUSR)
    session = tmp_path / "session"
    session.mkdir()
    try:
        result, launch = run_enter(session, InputDir=str(inputs))
    finally:
        (inputs / "products").chmod(stat.S_IRWXU)
        inputs.chmod(stat.S_IRWXU)
    mirror = session / "comfyui" / "input"
    assert launch[launch.index("--input-directory") + 1] == str(mirror), result.stdout
    assert (mirror / "products").is_dir() and not (mirror / "products").is_symlink()
    assert (mirror / "fox.png").is_symlink()
    assert (mirror / "products" / "shoe.png").read_bytes() == b"shoe"
    assert sorted(str(path.relative_to(inputs)) for path in inputs.rglob("*")) == before


def _run_folder_task(tmp_path: Path, input_dir: Path, image: str) -> tuple[int, str, list[str]]:
    """
    Runs the task script for one folder task, with a stand-in comfy that lists the folder its
    Load Image (from Folder) loads, in the session's input directory.
    """
    session = tmp_path / "session"
    mirror = session / "comfyui" / "input"
    mirror.mkdir(parents=True, exist_ok=True)
    (tmp_path / "bin").mkdir(exist_ok=True)
    (tmp_path / "out").mkdir(exist_ok=True)
    listed = tmp_path / "listed.json"
    stand_in = tmp_path / "comfy.py"
    stand_in.write_text(textwrap.dedent(f"""\
        import json, os, sys
        args = sys.argv
        workflow = json.load(open(args[args.index("--workflow") + 1]))
        if "--print-prompt" not in args:
            folder = workflow["2"]["inputs"]["folder"]
            json.dump(sorted(os.listdir(os.path.join({str(mirror)!r}, folder))), open({str(listed)!r}, "w"))
            open(os.path.join({str(tmp_path / "out")!r}, "image.png"), "w").write("x")
        print(json.dumps({{"type": "envelope", "ok": True, "data": {{"prompt": workflow}}}}))
        """))
    comfy = tmp_path / "bin" / "comfy"
    comfy.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{stand_in}" "$@"\n')
    comfy.chmod(0o755)
    workflow = {
        "2": {
            "class_type": "LoadImageDataSetFromFolder",
            "inputs": {"folder": "products"},
            "_meta": {
                tasks.TASK_META: "image",
                tasks.TYPE_META: "STRING",
                tasks.VALUES_META: ["bag", "shoe"],
                tasks.NAMES_META: ["bag", "shoe"],
                tasks.FILES_META: ["products/bag.png", "products/shoe.png"],
            },
        },
        "3": save(["2", 0]),
    }
    workflow_file = tmp_path / "workflow_api.json"
    workflow_file.write_text(json.dumps(workflow))
    script = tmp_path / "run.py"
    script.write_text(TEMPLATE["steps"][0]["script"]["embeddedFiles"][0]["data"])
    env = {
        **os.environ,
        "PATH": f"{tmp_path / 'bin'}{os.pathsep}{os.environ['PATH']}",
        "COMFYUI_PORT": "1",
        **environment_values(
            session,
            OutputDir=str(tmp_path / "out"),
            InputDir=str(input_dir),
            WorkflowFile=str(workflow_file),
            WorkflowTimeout="60",
        ),
        "COMFYUI_SESSION_INPUT_DIR": str(mirror),
    }
    (tmp_path / "run").mkdir(exist_ok=True)
    result = subprocess.run(
        [sys.executable, str(script), f"image={image}"],
        cwd=tmp_path / "run",
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    seen = json.loads(listed.read_text()) if listed.exists() else []
    return result.returncode, result.stdout + result.stderr, seen


@POSIX_ONLY
def test_a_folder_task_loads_its_image_from_a_folder_in_the_session(tmp_path):
    """
    The folder that holds only the task's image is in the session's input directory, removed when
    the task ends, with a read-only InputDir untouched. Folders a killed task left are removed.
    """
    inputs = tmp_path / "shared input"
    (inputs / "products").mkdir(parents=True)
    for name in ("bag.png", "shoe.png"):
        (inputs / "products" / name).write_bytes(name.encode())
    stale = tmp_path / "session" / "comfyui" / "input" / ".deadline-task-killed"
    stale.mkdir(parents=True)
    for folder in (inputs / "products", inputs):
        folder.chmod(stat.S_IRUSR | stat.S_IXUSR)
    try:
        code, output, listed = _run_folder_task(tmp_path, inputs, "shoe")
    finally:
        for folder in (inputs, inputs / "products"):
            folder.chmod(stat.S_IRWXU)
    assert code == 0, output
    assert listed == ["shoe.png"]
    assert sorted(path.name for path in inputs.iterdir()) == ["products"]
    assert sorted(path.name for path in (inputs / "products").iterdir()) == ["bag.png", "shoe.png"]
    assert list((tmp_path / "session" / "comfyui" / "input").iterdir()) == []


def test_a_canceled_task_is_asked_to_stop_first():
    """Canceling notifies the task, which stops its workflow and cleans up, before killing it."""
    [step] = TEMPLATE["steps"]
    cancelation = step["script"]["actions"]["onRun"]["cancelation"]
    assert cancelation["mode"] == "NOTIFY_THEN_TERMINATE"
    assert 0 < cancelation["notifyPeriodInSeconds"] <= 120
    assert "signal.signal(signal.SIGTERM" in step["script"]["embeddedFiles"][0]["data"]


# M2: the first-task check is linear.


def test_naming_a_long_list_with_a_save_node_no_list_reaches_is_quick():
    workflow = {
        "1": int_values(end=100_000),
        "2": sampler(seed=["1", 0]),
        "3": save(["2", 0]),
        "4": {"class_type": "EmptyImage", "inputs": {}},
        "5": save(["4", 0], "constant"),
    }
    started = time.monotonic()
    named = tasks.name_local_outputs(workflow)
    assert time.monotonic() - started < 10
    assert named is not None
    assert named["5"]["inputs"]["filename_prefix"] == "constant"


# L1: two tasks with the same values run as one task.


@pytest.mark.parametrize(
    "values",
    [
        {"1": int_values("1, 2, 1")},
        {"1": float_values("5, 5.0")},
    ],
)
def test_repeated_values_run_as_one_task(values):
    """Two tasks with the same values would write files with the same names on the farm."""
    workflow = {**values, "2": sampler(seed=["1", 0]), "3": save(["2", 0])}
    plan = tasks.plan_tasks(workflow)
    assert plan.count == 1 and not plan.parameters
    [warning] = [w for w in plan.warnings if "same values" in w]
    assert "two of its tasks would have the same values" in warning
    assert tasks.name_local_outputs(workflow) is None


# L2: nothing to add makes no names.


def test_combine_values_of_things_that_arent_lists_leaves_the_names_alone():
    workflow = {
        "1": {"class_type": "PrimitiveInt", "inputs": {"value": 3}},
        "2": {"class_type": "DeadlineCombineValues", "inputs": {"a": ["1", 0]}},
        "3": sampler(seed=["2", 0]),
        "4": {"class_type": "PrimitiveString", "inputs": {"value": "wired"}},
        "5": save(["3", 0], ["4", 0]),
    }
    assert tasks.name_local_outputs(workflow) is None


# L3: long chains of nodes.


def test_a_long_chain_of_nodes_plans_without_recursion():
    workflow: dict = {"0": int_values(end=2)}
    for number in range(1, 3000):
        workflow[str(number)] = {"class_type": "Passthrough", "inputs": {"x": [str(number - 1), 0]}}
    workflow["save"] = save(["2999", 0])
    plan = tasks.plan_tasks(workflow)
    assert plan.count == 2
    no_lists = {key: node for key, node in workflow.items() if key != "0"}
    no_lists["1"] = {"class_type": "EmptyImage", "inputs": {}}
    assert tasks.plan_tasks(no_lists).count == 1


# L4: folder planning is linear.


def test_image_names_are_linear():
    names = [f"image{number}.png" for number in range(30_000)] + ["image7.jpg"]
    started = time.monotonic()
    shown = tasks._image_names(names)
    assert time.monotonic() - started < 2
    assert shown[7] == "image7.png" and shown[-1] == "image7.jpg" and shown[8] == "image8"


def test_listing_a_folder_resolves_only_links(tmp_path, monkeypatch):
    root = tmp_path / "input"
    (root / "big").mkdir(parents=True)
    for number in range(50):
        (root / "big" / f"{number}.png").write_bytes(b"x")
    (root / "big" / "link.png").symlink_to(root / "big" / "1.png")
    resolved: list[Path] = []
    real_path = submit.real_path

    def counted(path):
        resolved.append(Path(path))
        return real_path(path)

    monkeypatch.setattr(submit, "real_path", counted)
    listing = submit._list_folder(root / "big", real_path(root), submit._Budget(1000))
    assert len(listing.files) == 51
    assert resolved == [root / "big" / "link.png"]


# L6: a localized frontend's titles aren't renames.


def test_a_localized_title_isnt_a_rename():
    """The UI workflow keeps a title only when the customer changed it."""
    workflow = {
        "4": {
            "class_type": "CreateList",
            "inputs": {"inputs.input0": "a", "inputs.input1": "b"},
            "_meta": {"title": "Crear lista"},
        },
        "5": {"class_type": "CLIPTextEncode", "inputs": {"text": ["4", 0]}},
        "6": save(["5", 0]),
    }
    localized = {"nodes": [{"id": 4, "type": "CreateList"}, {"id": 5}, {"id": 6}]}
    plan = tasks.plan_tasks(workflow, ui_workflow=localized)
    assert [parameter.name for parameter in plan.parameters] == ["text"]
    renamed = {"nodes": [{"id": 4, "type": "CreateList", "title": "Subject"}, {"id": 5}, {"id": 6}]}
    workflow["4"]["_meta"]["title"] = "Subject"
    plan = tasks.plan_tasks(workflow, ui_workflow=renamed)
    assert [parameter.name for parameter in plan.parameters] == ["Subject"]


# L7: the right reason for a folder that leads outside.


@POSIX_ONLY
def test_a_folder_that_leads_outside_the_input_folder_says_so(tmp_path):
    root = tmp_path / "input"
    root.mkdir()
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    (outside / "a.png").write_bytes(b"x")
    (outside / "b.png").write_bytes(b"x")
    (root / "linked").symlink_to(outside, target_is_directory=True)
    workflow = {
        "2": {"class_type": "LoadImageDataSetFromFolder", "inputs": {"folder": "linked"}},
        "3": save(["2", 0]),
    }
    plan = tasks.plan_tasks(workflow, root)
    assert plan.count == 1
    assert any("leads outside ComfyUI's input folder" in warning for warning in plan.warnings)
    assert not any("too big" in warning for warning in plan.warnings)


# L8: a local run's names don't need the value nodes.


class _PromptServer:
    instance: _PromptServer

    def __init__(self):
        self.routes = web.RouteTableDef()
        self.prompt_handlers: list = []

    def add_on_prompt_handler(self, handler):
        self.prompt_handlers.append(handler)

    def send_sync(self, *args):
        pass


@pytest.fixture
def routes(monkeypatch, tmp_path):
    server = _PromptServer()
    _PromptServer.instance = server
    monkeypatch.setitem(sys.modules, "server", types.SimpleNamespace(PromptServer=_PromptServer))
    monkeypatch.setitem(
        sys.modules,
        "folder_paths",
        types.SimpleNamespace(
            get_user_directory=lambda: str(tmp_path / "user"),
            get_output_directory=lambda: str(tmp_path / "output"),
            get_input_directory=lambda: str(tmp_path / "input"),
            get_temp_directory=lambda: str(tmp_path / "temp"),
            folder_names_and_paths={},
        ),
    )
    monkeypatch.setitem(sys.modules, "comfyui_version", None)
    monkeypatch.delitem(sys.modules, "deadline.comfyui_submitter.routes", raising=False)
    module = importlib.import_module("deadline.comfyui_submitter.routes")
    return types.SimpleNamespace(module=module, handler=server.prompt_handlers[-1])


def _create_list_prompt() -> dict:
    return {
        "4": {"class_type": "CreateList", "inputs": {"inputs.input0": "a", "inputs.input1": "b"}},
        "5": {"class_type": "CLIPTextEncode", "inputs": {"text": ["4", 0]}},
        "6": save(["5", 0]),
    }


@pytest.mark.parametrize("loaded", [True, False])
def test_a_local_run_is_named_with_the_nodes_this_comfyui_has(routes, monkeypatch, loaded):
    """Without the value nodes, which load separately, the prefixes are core Create Lists."""
    mappings = {"DeadlineTextValues": object} if loaded else {}
    monkeypatch.setitem(sys.modules, "nodes", types.SimpleNamespace(NODE_CLASS_MAPPINGS=mappings))
    named = routes.handler({"prompt": _create_list_prompt()})["prompt"]
    added = {node["class_type"] for node in injected(named)}
    assert added == ({"DeadlineTextValues"} if loaded else {"CreateList"})


# The warning that lists run in pairs.


def test_lists_meeting_outside_combine_values_warn_once_even_when_equal():
    workflow = {
        "1": int_values(end=3),
        "2": float_values("5, 6.5, 8"),
        "3": sampler(seed=["1", 0], cfg=["2", 0]),
        "4": save(["3", 0]),
    }
    plan = tasks.plan_tasks(workflow)
    assert plan.pairing_warning == tasks.PAIRING_WARNING
    assert plan.warnings.count(tasks.PAIRING_WARNING) == 1
    assert tasks.PAIRING_WARNING == (
        "Your lists are matched one to one (first with first, second with second), not in every "
        "combination. To run every combination, connect them through a Combine Values custom "
        "node."
    )


def test_one_list_or_combine_values_alone_doesnt_warn():
    one = {"1": int_values(), "3": sampler(seed=["1", 0]), "4": save(["3", 0])}
    combined = {
        "1": int_values(),
        "2": float_values("5, 6.5"),
        "9": {"class_type": "DeadlineCombineValues", "inputs": {"a": ["1", 0], "b": ["2", 0]}},
        "3": sampler(seed=["9", 0], cfg=["9", 1]),
        "4": save(["3", 0]),
    }
    for workflow in (one, combined):
        plan = tasks.plan_tasks(workflow)
        assert plan.pairing_warning is None and tasks.PAIRING_WARNING not in plan.warnings


def test_the_job_template_still_validates():
    """The cancelation and session input folder keep the template valid OpenJD."""
    from openjd.model import decode_job_template

    decode_job_template(
        template=yaml.safe_load(submit.JOB_TEMPLATE.read_text()), supported_extensions=["EXPR"]
    )
