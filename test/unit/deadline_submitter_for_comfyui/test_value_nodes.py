# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
"""
The value nodes' schemas and what they output, with a stand-in for ComfyUI's node API
(comfy_api.latest.io) that records what each node declares. The integration tests in test/integ
run the nodes in a real ComfyUI.
"""

from __future__ import annotations

import importlib
import importlib.util
import sys
import types
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]


class Declared:
    """An input or output a node declares: its kind, such as Int, and its options."""

    def __init__(self, role: str, kind: str, name: str | None = None, **options: Any):
        self.role, self.kind, self.name, self.options = role, kind, name, options


def _fake_io() -> types.SimpleNamespace:
    def kind(name: str) -> types.SimpleNamespace:
        return types.SimpleNamespace(
            Input=lambda *args, **options: Declared("input", name, *args, **options),
            Output=lambda *args, **options: Declared("output", name, *args, **options),
        )

    class ComfyNode:
        pass

    class NodeOutput:
        def __init__(self, *outputs: Any):
            self.outputs = outputs

    return types.SimpleNamespace(
        ComfyNode=ComfyNode,
        Schema=lambda **fields: types.SimpleNamespace(**fields),
        NodeOutput=NodeOutput,
        **{name: kind(name) for name in ("Combo", "Int", "Float", "String", "AnyType")},
    )


@pytest.fixture
def nodes(monkeypatch):
    io = _fake_io()
    latest = types.SimpleNamespace(io=io)
    monkeypatch.setitem(sys.modules, "comfy_api", types.SimpleNamespace(latest=latest))
    monkeypatch.setitem(sys.modules, "comfy_api.latest", latest)
    monkeypatch.delitem(sys.modules, "deadline.comfyui_submitter.value_nodes", raising=False)
    module = importlib.import_module("deadline.comfyui_submitter.value_nodes")
    yield module
    sys.modules.pop("deadline.comfyui_submitter.value_nodes", None)


def schema(nodes, class_id: str):
    return nodes.NODE_CLASS_MAPPINGS[class_id].define_schema()


def inputs(nodes, class_id: str) -> dict[str, Declared]:
    return {declared.name: declared for declared in schema(nodes, class_id).inputs}


NAMES = {
    "DeadlineIntValues": "Int Values",
    "DeadlineFloatValues": "Float Values",
    "DeadlineTextValues": "Text Values",
    "DeadlineCombineValues": "Combine Values",
}


def test_the_nodes_have_the_shared_ids_names_and_category(nodes):
    assert nodes.NODE_CLASS_MAPPINGS.keys() == NAMES.keys()
    assert nodes.NODE_DISPLAY_NAME_MAPPINGS == NAMES
    for class_id, name in NAMES.items():
        declared = schema(nodes, class_id)
        assert (declared.node_id, declared.display_name) == (class_id, name)
        assert declared.category == "Deadline Cloud"


@pytest.mark.parametrize(
    "class_id, kind", [("DeadlineIntValues", "Int"), ("DeadlineFloatValues", "Float")]
)
def test_number_nodes_have_a_range_and_a_list_mode(nodes, class_id, kind):
    widgets = inputs(nodes, class_id)
    assert list(widgets) == ["mode", "start", "end", "step", "values"]
    assert widgets["mode"].kind == "Combo"
    assert widgets["mode"].options["options"] == ["Range", "List"]
    assert all(widgets[name].kind == kind for name in ("start", "end", "step"))
    assert widgets["values"].kind == "String"
    # Comma-separated on one line.
    assert not widgets["values"].options.get("multiline")
    [output] = schema(nodes, class_id).outputs
    assert (output.kind, output.options["is_output_list"]) == (kind, True)


def test_int_values_cover_64_bit_seeds(nodes):
    """As KSampler's seed does, from 0 to 2**64 - 1."""
    widgets = inputs(nodes, "DeadlineIntValues")
    for name in ("start", "end"):
        assert widgets[name].options["min"] <= 0
        assert widgets[name].options["max"] == 2**64 - 1
    assert widgets["step"].options["min"] >= 1


def test_text_values_take_one_value_per_line(nodes):
    widgets = inputs(nodes, "DeadlineTextValues")
    assert list(widgets) == ["values"]
    assert widgets["values"].kind == "String"
    assert widgets["values"].options["multiline"] is True
    [output] = schema(nodes, "DeadlineTextValues").outputs
    assert (output.kind, output.options["is_output_list"]) == ("String", True)


def test_combine_values_has_matching_inputs_and_outputs_a_to_p(nodes):
    """Up to 16 lists, the most task parameters an OpenJD step has, each output named like its
    input."""
    declared = schema(nodes, "DeadlineCombineValues")
    names = list("abcdefghijklmnop")
    assert [declared.name for declared in declared.inputs] == names
    assert all(declared.options.get("optional") for declared in declared.inputs)
    assert all(declared.kind == "AnyType" for declared in declared.inputs)
    assert [output.options.get("id") for output in declared.outputs] == names
    assert [output.options.get("display_name") for output in declared.outputs] == names
    assert all(output.options["is_output_list"] for output in declared.outputs)
    # It takes whole lists, to make their combinations.
    assert declared.is_input_list is True


def test_value_nodes_output_their_values(nodes):
    mappings = nodes.NODE_CLASS_MAPPINGS
    assert mappings["DeadlineIntValues"].execute("Range", 1, 4, 1, "").outputs == ([1, 2, 3, 4],)
    assert mappings["DeadlineIntValues"].execute("List", 0, 0, 1, "42, 1234").outputs == (
        [42, 1234],
    )
    assert mappings["DeadlineFloatValues"].execute("List", 0.0, 0.0, 1.0, "5, 6.5, 8").outputs == (
        [5.0, 6.5, 8.0],
    )
    assert mappings["DeadlineTextValues"].execute("a, b\nc").outputs == (["a, b", "c"],)


def test_value_nodes_say_what_is_wrong_with_their_values(nodes):
    with pytest.raises(ValueError, match="Int Values"):
        nodes.NODE_CLASS_MAPPINGS["DeadlineIntValues"].execute("List", 0, 0, 1, "1,,2")


def test_combine_values_outputs_every_combination_first_input_slowest(nodes):
    combine = nodes.NODE_CLASS_MAPPINGS["DeadlineCombineValues"]
    outputs = combine.execute(a=[1, 2, 3, 4], b=[5.0, 6.5, 8.0]).outputs
    assert len(outputs) == 16
    assert outputs[0] == [1, 1, 1, 2, 2, 2, 3, 3, 3, 4, 4, 4]
    assert outputs[1] == [5.0, 6.5, 8.0] * 4
    # Outputs without an input have no values.
    assert all(output == [] for output in outputs[2:])


def test_combine_values_keeps_each_output_with_its_own_input(nodes):
    """An input left empty between two connected ones doesn't shift the outputs."""
    combine = nodes.NODE_CLASS_MAPPINGS["DeadlineCombineValues"]
    outputs = combine.execute(a=["x", "y"], c=[1, 2, 3]).outputs
    assert outputs[0] == ["x", "x", "x", "y", "y", "y"]
    assert outputs[1] == []
    assert outputs[2] == [1, 2, 3, 1, 2, 3]


def test_combine_values_passes_one_list_through(nodes):
    combine = nodes.NODE_CLASS_MAPPINGS["DeadlineCombineValues"]
    assert combine.execute(a=[3, 1, 2]).outputs[0] == [3, 1, 2]


def test_the_extension_registers_the_value_nodes(nodes):
    """The custom-node entry point, which the installer's loader forwards, lists the nodes.
    Its routes can't register outside ComfyUI, which it logs and survives."""
    spec = importlib.util.spec_from_file_location(
        "deadline_entry_point_fixture",
        REPO_ROOT / "__init__.py",
        submodule_search_locations=[str(REPO_ROOT)],
    )
    assert spec is not None and spec.loader is not None
    entry = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(entry)
    assert entry.NODE_CLASS_MAPPINGS.keys() >= NAMES.keys()
    assert {key: entry.NODE_DISPLAY_NAME_MAPPINGS[key] for key in NAMES} == NAMES
    assert entry.NODE_CLASS_MAPPINGS["DeadlineIntValues"].define_schema().node_id == (
        "DeadlineIntValues"
    )
