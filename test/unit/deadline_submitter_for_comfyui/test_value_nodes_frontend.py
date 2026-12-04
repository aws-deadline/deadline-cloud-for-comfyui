# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
"""
Compiles the frontend and runs the value nodes' extension, deadline_values.js, in Node against nodes
that lay themselves out like LiteGraph's, to check that each node is only as tall as the slots and
widgets it shows. It needs the build tools that `npm ci` in frontend/ installs, and is skipped
without them.
"""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

NODE = shutil.which("node")
FRONTEND = Path(__file__).resolve().parents[3] / "frontend"
TSC = FRONTEND / "node_modules" / ".bin" / ("tsc.cmd" if os.name == "nt" else "tsc")
MISSING_TOOLS = NODE is None or not TSC.exists()
if MISSING_TOOLS and os.environ.get("COMFYUI_DEADLINE_REQUIRE_PANEL_TESTS") == "1":
    raise RuntimeError("The frontend tests need Node.js, and npm ci run in frontend/")
pytestmark = pytest.mark.skipif(MISSING_TOOLS, reason="Needs Node.js, and npm ci run in frontend/")

HARNESS = Path(__file__).parent / "value_nodes_frontend"


@pytest.fixture(scope="module")
def measured(tmp_path_factory) -> dict:
    """What the harness measured, with the extension compiled into a temporary folder."""
    root = tmp_path_factory.mktemp("value-nodes-frontend")
    web = root / "extension" / "web"
    built = subprocess.run(
        [str(TSC), "-p", str(FRONTEND), "--outDir", str(web)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert built.returncode == 0, built.stdout + built.stderr
    # deadline_values.js imports ../../scripts/app.js.
    (root / "scripts").mkdir()
    shutil.copy(HARNESS / "app.js", root / "scripts" / "app.js")
    shutil.copy(HARNESS / "harness.mjs", root / "harness.mjs")
    (root / "package.json").write_text('{"type": "module"}')
    completed = subprocess.run(
        [str(NODE), "--no-warnings", str(root / "harness.mjs")],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    return json.loads(completed.stdout.strip().splitlines()[-1])


def test_a_new_combine_values_is_only_as_tall_as_its_one_slot(measured):
    """
    The frontend sizes a new node for all 16 inputs and outputs before nodeCreated shows only a.
    The node is resized then, before it's in a graph, so the Vue node view's layout never records
    the taller size.
    """
    assert measured["combineDefined"]["height"] > measured["combineCreated"]["height"]
    created = measured["combineCreated"]
    assert created["inputs"] == ["a"] and created["outputs"] == ["a:*"]
    assert created["height"] == created["content"]
    assert measured["combineAdded"]["height"] == measured["combineAdded"]["content"]


def test_combine_values_grows_with_each_slot(measured):
    connected = measured["combineConnected"]
    assert connected["inputs"] == ["a", "b"]
    assert connected["outputs"] == ["a:INT", "b:*"]
    assert connected["height"] == connected["content"] > measured["combineCreated"]["height"]


def test_a_combine_values_saved_too_tall_fits_its_slots_when_loaded(measured):
    loaded = measured["combineLoadedTall"]
    assert loaded["height"] == loaded["content"] < 400


def test_value_nodes_fit_the_widgets_they_show(measured):
    created = measured["intCreated"]
    assert created["hidden"] == ["values"]
    assert created["height"] == created["content"]
    assert measured["textCreated"]["height"] == measured["textCreated"]["content"]


def test_a_pasted_value_node_in_list_mode_shows_its_list(measured):
    """
    Pasting, Alt-drag cloning or putting a node into a subgraph restores its mode after
    nodeCreated, which loadedGraphNode doesn't follow, so onConfigure shows the mode's widgets.
    """
    pasted = measured["pastedList"]
    assert pasted["shown"] == ["mode", "values"]
    assert pasted["height"] == pasted["content"]


def test_the_preview_is_worked_out_once_for_its_widget_values(measured):
    """The canvas draws often, and a 100,000-value range takes milliseconds to work out."""
    cache = measured["previewCache"]
    assert cache["firstText"].startswith("100,000 values: 0.0, 0.01, 0.02, …, 999.99")
    assert cache["cached"] < max(1.0, cache["first"] / 10)
    assert cache["changedText"].startswith("101 values: 0.0, 0.01")


def test_every_combine_values_slot_has_the_marker_of_a(measured):
    """
    The frontend draws a's input as an optional one (a hollow circle) and its output as a list (a
    grid), from the node's definition. Every slot the extension adds is drawn the same.
    """
    assert measured["shapesCreated"] == {"inputs": ["a:7"], "outputs": ["a:6"]}
    assert measured["shapesGrown"] == {
        "inputs": ["a:7", "b:7", "c:7"],
        "outputs": ["a:6", "b:6", "c:6"],
    }


def test_slots_saved_without_markers_get_them_when_loaded(measured):
    assert measured["shapesRestored"] == {
        "inputs": ["a:7", "b:7", "c:7"],
        "outputs": ["a:6", "b:6", "c:6"],
    }
