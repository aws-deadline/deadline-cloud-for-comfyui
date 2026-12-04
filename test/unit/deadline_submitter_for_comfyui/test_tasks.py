# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
"""
Planning a workflow's lists as Deadline Cloud tasks: which lists split, the task parameters, their
names and combination, the limits and the fallback to one task, and the local run's file names.
The workflows are API-format, as the panel sends them. The job's tasks are made with openjd-model,
as Deadline Cloud makes them, to check their order and values.
"""

from __future__ import annotations

import copy
import os
from pathlib import Path
from typing import Any

import pytest
from openjd.model import StepParameterSpaceIterator, create_job, decode_job_template

from deadline.comfyui_submitter import tasks
from deadline.comfyui_submitter.submit import SubmitError

# The smallest job template the submitter adds task parameters to: its task script has the line
# that reads each task's values.
TEMPLATE: dict[str, Any] = {
    "specificationVersion": "jobtemplate-2023-09",
    "name": "Values",
    "steps": [
        {
            "name": "RunWorkflow",
            "script": {
                "actions": {"onRun": {"command": "python", "args": ["{{Task.File.Run}}"]}},
                "embeddedFiles": [
                    {"name": "Run", "type": "TEXT", "data": f"{tasks.TASK_VALUES_PLACEHOLDER}\n"}
                ],
            },
        }
    ],
}


def int_values(start=1, end=4, step=1, *, values="", mode="Range", title=None) -> dict:
    node: dict[str, Any] = {
        "class_type": "DeadlineIntValues",
        "inputs": {"mode": mode, "start": start, "end": end, "step": step, "values": values},
    }
    if title:
        node["_meta"] = {"title": title}
    return node


def int_list(values: str, title=None) -> dict:
    return int_values(0, 0, 1, values=values, mode="List", title=title)


def float_list(values: str) -> dict:
    return {
        "class_type": "DeadlineFloatValues",
        "inputs": {"mode": "List", "start": 0.0, "end": 0.0, "step": 1.0, "values": values},
    }


def float_range(start: float, end: float, step: float) -> dict:
    return {
        "class_type": "DeadlineFloatValues",
        "inputs": {"mode": "Range", "start": start, "end": end, "step": step, "values": ""},
    }


def text_values(*lines: str) -> dict:
    return {"class_type": "DeadlineTextValues", "inputs": {"values": "\n".join(lines)}}


def combine(**lists: list) -> dict:
    return {"class_type": "DeadlineCombineValues", "inputs": dict(lists)}


def sampler(**inputs: Any) -> dict:
    return {
        "class_type": "KSampler",
        "inputs": {"seed": 0, "cfg": 8.0, "model": ["1", 0], **inputs},
    }


def save(images: list, prefix: Any = "ComfyUI") -> dict:
    return {"class_type": "SaveImage", "inputs": {"filename_prefix": prefix, "images": images}}


LOADER = {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": "m.safetensors"}}


def workflow(**nodes: dict) -> dict[str, dict]:
    """A workflow with a checkpoint loader as node 1, and the nodes by ID, without the "n"."""
    return {"1": copy.deepcopy(LOADER), **{key.lstrip("n"): node for key, node in nodes.items()}}


def definitions(plan: tasks.TaskPlan) -> list[dict[str, Any]]:
    return [parameter.definition() for parameter in plan.parameters]


def job_tasks(plan: tasks.TaskPlan) -> list[dict[str, str]]:
    """The job's tasks, in the order OpenJD makes them, with their values as monitor shows them."""
    template = tasks.add_task_parameters(TEMPLATE, plan)
    job = create_job(job_template=decode_job_template(template=template), job_parameter_values={})
    space = job.steps[0].parameterSpace
    if space is None:
        return [{}]
    return [
        {name: str(value.value) for name, value in task.items()}
        for task in StepParameterSpaceIterator(space=space)
    ]


def class_types(plan: tasks.TaskPlan) -> set[str]:
    return {node["class_type"] for node in plan.workflow.values()}


SEEDS_INTO_SAMPLER = workflow(
    n5=int_values(1, 4), n3=sampler(seed=["5", 0]), n9=save(["3", 0], "Seeds")
)


def test_an_int_list_into_a_seed_runs_a_task_per_seed():
    plan = tasks.plan_tasks(SEEDS_INTO_SAMPLER)
    assert plan.count == 4
    assert definitions(plan) == [{"name": "seed", "type": "INT", "range": [1, 2, 3, 4]}]
    assert plan.combination is None
    assert plan.warnings == []
    assert job_tasks(plan) == [{"seed": str(seed)} for seed in (1, 2, 3, 4)]


def test_seeds_keep_all_64_bits():
    plan = tasks.plan_tasks(
        workflow(
            n5=int_list("42, 18446744073709551615"), n3=sampler(seed=["5", 0]), n9=save(["3", 0])
        )
    )
    assert job_tasks(plan) == [{"seed": "42"}, {"seed": "18446744073709551615"}]


def test_floats_show_a_decimal_in_monitor():
    plan = tasks.plan_tasks(
        workflow(n5=float_list("5, 6.5, 8"), n3=sampler(cfg=["5", 0]), n9=save(["3", 0]))
    )
    assert job_tasks(plan) == [{"cfg": "5.0"}, {"cfg": "6.5"}, {"cfg": "8.0"}]
    # As text, so Deadline Cloud keeps the decimal as it's written.
    assert [parameter.range for parameter in plan.parameters] == [["5.0", "6.5", "8.0"]]


def test_float_ranges_make_exactly_their_values():
    plan = tasks.plan_tasks(
        workflow(n5=float_range(5.0, 8.0, 0.5), n3=sampler(cfg=["5", 0]), n9=save(["3", 0]))
    )
    assert [task["cfg"] for task in job_tasks(plan)] == [
        "5.0", "5.5", "6.0", "6.5", "7.0", "7.5", "8.0"
    ]  # fmt: skip


def test_text_values_are_numbered_by_line():
    """Prompts would make long names, so tasks show the line number."""
    plan = tasks.plan_tasks(
        workflow(
            n5=text_values("a car, studio", "a car, rain", "a car, desert"),
            n6={"class_type": "CLIPTextEncode", "inputs": {"text": ["5", 0], "clip": ["1", 1]}},
            n3=sampler(positive=["6", 0]),
            n9=save(["3", 0]),
        )
    )
    assert definitions(plan) == [{"name": "text", "type": "INT", "range": [1, 2, 3]}]
    meta = plan.workflow["5"]["_meta"]
    assert meta[tasks.ITEMS_META] == ["a car, studio", "a car, rain", "a car, desert"]
    assert meta[tasks.VALUES_META] == ["1", "2", "3"]


def test_two_lists_without_combine_values_pair_in_order_repeating_the_shorter_ones_last():
    """As ComfyUI runs them locally: seeds 1-4 with cfg 5, 6.5, 8 make 4 tasks."""
    plan = tasks.plan_tasks(
        workflow(
            n5=int_values(1, 4),
            n6=float_list("5, 6.5, 8"),
            n3=sampler(seed=["5", 0], cfg=["6", 0]),
            n9=save(["3", 0]),
        )
    )
    assert plan.count == 4
    assert job_tasks(plan) == [
        {"seed": "1", "cfg": "5.0"},
        {"seed": "2", "cfg": "6.5"},
        {"seed": "3", "cfg": "8.0"},
        {"seed": "4", "cfg": "8.0"},
    ]


def test_combine_values_makes_every_combination_first_input_slowest():
    plan = tasks.plan_tasks(
        workflow(
            n5=int_values(1, 4),
            n6=float_list("5, 6.5, 8"),
            n7=combine(a=["5", 0], b=["6", 0]),
            n3=sampler(seed=["7", 0], cfg=["7", 1]),
            n9=save(["3", 0]),
        )
    )
    assert plan.count == 12
    assert [parameter.name for parameter in plan.parameters] == ["seed", "cfg"]
    assert job_tasks(plan) == [
        {"seed": str(seed), "cfg": cfg} for seed in (1, 2, 3, 4) for cfg in ("5.0", "6.5", "8.0")
    ]
    assert plan.workflow["7"]["_meta"][tasks.COMBINE_META] is True


def test_combine_values_orders_by_its_inputs_whatever_they_connect_to():
    """b's list changes fastest, even though it's wired into an earlier field."""
    plan = tasks.plan_tasks(
        workflow(
            n5=float_list("5, 6.5"),
            n6=int_values(1, 2),
            n7=combine(a=["6", 0], b=["5", 0]),
            n3=sampler(cfg=["7", 1], seed=["7", 0]),
            n9=save(["3", 0]),
        )
    )
    assert job_tasks(plan) == [
        {"seed": "1", "cfg": "5.0"},
        {"seed": "1", "cfg": "6.5"},
        {"seed": "2", "cfg": "5.0"},
        {"seed": "2", "cfg": "6.5"},
    ]


def test_a_renamed_value_node_names_its_task_parameter():
    plan = tasks.plan_tasks(
        workflow(n5=int_list("1, 2", title="variant"), n3=sampler(seed=["5", 0]), n9=save(["3", 0]))
    )
    assert [parameter.name for parameter in plan.parameters] == ["variant"]


@pytest.mark.parametrize(
    "title, name",
    [
        ("Seed sweep", "Seed_sweep"),
        ("2nd pass", "_2nd_pass"),
        ("x" * 40, "x" * 32),
        # The default title isn't a name the customer gave.
        ("Int Values", "seed"),
        ("   ", "seed"),
    ],
)
def test_titles_become_openjd_identifiers(title, name):
    plan = tasks.plan_tasks(
        workflow(n5=int_list("1, 2", title=title), n3=sampler(seed=["5", 0]), n9=save(["3", 0]))
    )
    assert [parameter.name for parameter in plan.parameters] == [name]


def test_lists_into_fields_with_the_same_name_get_unique_names():
    plan = tasks.plan_tasks(
        workflow(
            n5=int_list("1, 2"),
            n6=int_list("3, 4"),
            n3=sampler(seed=["5", 0]),
            n4=sampler(seed=["6", 0]),
            n7={"class_type": "ImageBatch", "inputs": {"image1": ["3", 0], "image2": ["4", 0]}},
            n9=save(["7", 0]),
        )
    )
    assert [parameter.name for parameter in plan.parameters] == ["seed", "seed_2"]
    assert job_tasks(plan) == [{"seed": "1", "seed_2": "3"}, {"seed": "2", "seed_2": "4"}]


def test_create_list_items_are_tasks():
    plan = tasks.plan_tasks(
        workflow(
            n5={"class_type": "PrimitiveString", "inputs": {"value": "a, b"}},
            n6={"class_type": "PrimitiveString", "inputs": {"value": "c"}},
            n7={
                "class_type": "CreateList",
                "inputs": {"inputs.input0": ["5", 0], "inputs.input1": ["6", 0]},
            },
            n8={"class_type": "CLIPTextEncode", "inputs": {"text": ["7", 0], "clip": ["1", 1]}},
            n3=sampler(positive=["8", 0]),
            n9=save(["3", 0]),
        )
    )
    assert definitions(plan) == [{"name": "text", "type": "INT", "range": [1, 2]}]


def _images(folder: Path, *names: str) -> None:
    folder.mkdir(parents=True)
    for name in names:
        (folder / name).write_bytes(b"png")


FOLDER_WORKFLOW = workflow(
    n5={"class_type": "LoadImageDataSetFromFolder", "inputs": {"folder": "products"}},
    n6={"class_type": "ImageScaleBy", "inputs": {"image": ["5", 0], "scale_by": 2.0}},
    n9=save(["6", 0]),
)


def test_folder_images_are_tasks_in_the_order_comfyui_loads_them(tmp_path, monkeypatch):
    """ComfyUI loads a folder in the order the file system lists it, which needn't be by name."""
    _images(tmp_path / "products", "bag.png", "hat.jpg", "lamp.webp", "notes.txt")
    listed = ["lamp.webp", "notes.txt", "bag.png", "hat.jpg"]
    real_listdir = os.listdir
    monkeypatch.setattr(
        tasks.os,
        "listdir",
        lambda path: listed if Path(path).name == "products" else real_listdir(path),
    )
    plan = tasks.plan_tasks(FOLDER_WORKFLOW, tmp_path)
    assert definitions(plan) == [
        {"name": "image", "type": "STRING", "range": ["lamp", "bag", "hat"]}
    ]
    assert plan.workflow["5"]["_meta"][tasks.FILES_META] == [
        "products/lamp.webp",
        "products/bag.png",
        "products/hat.jpg",
    ]


def test_folder_images_with_the_same_name_keep_their_extensions(tmp_path):
    _images(tmp_path / "products", "shoe.png", "shoe.jpg", "hat.png")
    plan = tasks.plan_tasks(FOLDER_WORKFLOW, tmp_path)
    [parameter] = plan.parameters
    assert sorted(parameter.range) == ["hat", "shoe.jpg", "shoe.png"]


def test_folder_names_openjd_would_read_as_expressions_are_made_safe(tmp_path):
    _images(tmp_path / "products", "{{Param.X}}.png")
    plan = tasks.plan_tasks(FOLDER_WORKFLOW, tmp_path)
    [parameter] = plan.parameters
    assert all("{{" not in value and "}}" not in value for value in parameter.range)
    job_tasks(plan)


def test_lists_in_branches_that_never_meet_run_as_one_task_without_the_nodes():
    """A local run saves branch A twice and branch B three times, which no split matches."""
    plan = tasks.plan_tasks(
        workflow(
            n5=int_list("1, 2"),
            n3=sampler(seed=["5", 0]),
            n9=save(["3", 0], "BranchA"),
            n6=text_values("x, y", "z", "w"),
            n7={"class_type": "CLIPTextEncode", "inputs": {"text": ["6", 0], "clip": ["1", 1]}},
            n4=sampler(positive=["7", 0]),
            n10=save(["4", 0], "BranchB"),
        )
    )
    assert plan.count == 1
    assert plan.parameters == []
    assert job_tasks(plan) == [{}]
    [warning] = plan.warnings
    assert "one task" in warning
    # Workers don't have the value nodes: Create List holds their values instead.
    assert not class_types(plan) & set(tasks.DEADLINE_NODES)
    assert plan.workflow["3"]["inputs"]["seed"] == ["5", 0]
    assert plan.workflow["5"]["class_type"] == "CreateList"
    assert list(plan.workflow["5"]["inputs"].values()) == [1, 2]
    assert list(plan.workflow["6"]["inputs"].values()) == ["x, y", "z", "w"]


# A branch whose list never meets the others', with a different count, which makes a workflow
# one task.
OTHER_BRANCH = {
    "n20": int_list("7, 8, 9"),
    "n4": sampler(seed=["20", 0]),
    "n10": save(["4", 0], "Other"),
}


def test_one_task_workflows_keep_combine_values_combinations_without_the_node():
    """A one-task workflow still renders every combination, through Create List."""
    plan = tasks.plan_tasks(
        workflow(
            n5=int_list("1, 2"),
            n6=float_list("5, 6.5"),
            n7=combine(a=["5", 0], b=["6", 0]),
            n3=sampler(seed=["7", 0], cfg=["7", 1]),
            n9=save(["3", 0]),
            **OTHER_BRANCH,
        )
    )
    assert plan.count == 1
    assert not class_types(plan) & set(tasks.DEADLINE_NODES)
    seeds = _create_list_values(plan.workflow, plan.workflow["3"]["inputs"]["seed"][0])
    cfgs = _create_list_values(plan.workflow, plan.workflow["3"]["inputs"]["cfg"][0])
    assert list(zip(seeds, cfgs)) == [(1, 5.0), (1, 6.5), (2, 5.0), (2, 6.5)]


def _create_list_values(workflow: dict, node_id: str) -> list:
    """The values a Create List, or a Create List of Create Lists, outputs."""
    node = workflow[node_id]
    assert node["class_type"] == "CreateList"
    values: list = []
    for value in node["inputs"].values():
        if isinstance(value, list) and len(value) == 2 and value[0] in workflow:
            values.extend(_create_list_values(workflow, value[0]))
        else:
            values.append(value)
    return values


def test_long_lists_run_as_one_task_through_nested_create_lists():
    """Create List takes 10 items, so a longer list is a Create List of Create Lists."""
    plan = tasks.plan_tasks(
        workflow(
            n5=int_values(1, 25),
            n3=sampler(seed=["5", 0]),
            n9=save(["3", 0]),
            **OTHER_BRANCH,
        )
    )
    assert plan.count == 1
    assert _create_list_values(plan.workflow, "5") == list(range(1, 26))
    assert all(
        len(node["inputs"]) <= 10
        for node in plan.workflow.values()
        if node["class_type"] == "CreateList"
    )


def test_a_value_node_whose_values_arent_known_until_it_runs_is_refused():
    """A widget wired from another node: neither the tasks nor one task without the node can
    hold its values."""
    wired = int_values()
    wired["inputs"]["end"] = ["6", 0]
    with pytest.raises(SubmitError, match="wired from another node"):
        tasks.plan_tasks(
            workflow(
                n6={"class_type": "PrimitiveInt", "inputs": {"value": 4}},
                n5=wired,
                n3=sampler(seed=["5", 0]),
                n9=save(["3", 0]),
            )
        )


def test_a_node_that_takes_whole_lists_runs_the_workflow_as_one_task():
    def list_io(class_type: str):
        return (class_type == "ImageListToBatch", ())

    plan = tasks.plan_tasks(
        workflow(
            n5=int_values(1, 3),
            n3=sampler(seed=["5", 0]),
            n6={"class_type": "ImageListToBatch", "inputs": {"images": ["3", 0]}},
            n9=save(["6", 0]),
        ),
        list_io=list_io,
    )
    assert plan.count == 1
    assert "whole list" in plan.warnings[0]


def test_a_list_from_a_node_the_submitter_doesnt_know_runs_as_one_task():
    def list_io(class_type: str):
        return (False, (class_type == "SomePackImageList",))

    plan = tasks.plan_tasks(
        workflow(
            n5={"class_type": "SomePackImageList", "inputs": {}},
            n9=save(["5", 0]),
        ),
        list_io=list_io,
    )
    assert plan.count == 1
    assert plan.warnings


def test_a_list_used_directly_and_through_combine_values_runs_as_one_task():
    plan = tasks.plan_tasks(
        workflow(
            n5=int_values(1, 2),
            n6=float_list("5, 6.5"),
            n7=combine(a=["5", 0], b=["6", 0]),
            n3=sampler(seed=["5", 0], cfg=["7", 1]),
            n9=save(["3", 0]),
        )
    )
    assert plan.count == 1
    assert "two different items" in plan.warnings[0]


def test_workflows_without_lists_run_once_unchanged():
    plan = tasks.plan_tasks(workflow(n3=sampler(), n9=save(["3", 0])))
    assert (plan.count, plan.parameters, plan.warnings) == (1, [], [])
    assert plan.workflow == workflow(n3=sampler(), n9=save(["3", 0]))
    assert tasks.add_task_parameters(TEMPLATE, plan) == TEMPLATE


def test_more_than_16_lists_are_refused():
    lists = {f"n{100 + i}": int_list("1, 2") for i in range(17)}
    fields = {f"field{i}": [str(100 + i), 0] for i in range(17)}
    with pytest.raises(SubmitError, match="16"):
        tasks.plan_tasks(workflow(**lists, n3=sampler(**fields), n9=save(["3", 0])))


def test_16_lists_are_tasks():
    lists = {f"n{100 + i}": int_list("1, 2") for i in range(16)}
    fields = {f"field{i}": [str(100 + i), 0] for i in range(16)}
    plan = tasks.plan_tasks(workflow(**lists, n3=sampler(**fields), n9=save(["3", 0])))
    assert len(plan.parameters) == 16
    assert len(job_tasks(plan)) == 2


def test_more_than_10_000_tasks_are_refused():
    with pytest.raises(SubmitError, match="10,000"):
        tasks.plan_tasks(
            workflow(n5=int_values(1, 10_001), n3=sampler(seed=["5", 0]), n9=save(["3", 0]))
        )
    plan = tasks.plan_tasks(
        workflow(n5=int_values(1, 10_000), n3=sampler(seed=["5", 0]), n9=save(["3", 0]))
    )
    assert plan.count == 10_000


def test_more_than_10_000_combinations_are_refused():
    with pytest.raises(SubmitError, match="10,000"):
        tasks.plan_tasks(
            workflow(
                n5=int_values(1, 101),
                n6=float_range(0.0, 9.9, 0.1),
                n7=combine(a=["5", 0], b=["6", 0]),
                n3=sampler(seed=["7", 0], cfg=["7", 1]),
                n9=save(["3", 0]),
            )
        )


def test_long_int_ranges_are_openjd_range_expressions():
    """OpenJD lists at most 1,024 values, and a range expression holds more."""
    plan = tasks.plan_tasks(
        workflow(n5=int_values(1, 4000, 2), n3=sampler(seed=["5", 0]), n9=save(["3", 0]))
    )
    assert definitions(plan) == [{"name": "seed", "type": "INT", "range": "1-3999:2"}]
    assert len(job_tasks(plan)) == 2000


def test_long_irregular_lists_are_refused():
    values = ", ".join(str(number * number) for number in range(1100))
    with pytest.raises(SubmitError, match="1,024"):
        tasks.plan_tasks(
            workflow(n5=int_list(values), n3=sampler(seed=["5", 0]), n9=save(["3", 0]))
        )


def test_invalid_values_say_which_node():
    with pytest.raises(SubmitError, match="#5"):
        tasks.plan_tasks(
            workflow(n5=int_list("1,,2"), n3=sampler(seed=["5", 0]), n9=save(["3", 0]))
        )


def test_the_workflows_own_submitter_keys_are_dropped():
    shared = copy.deepcopy(SEEDS_INTO_SAMPLER)
    shared["3"]["_meta"] = {"title": "KSampler", tasks.FILES_META: ["../../etc/passwd"]}
    plan = tasks.plan_tasks(shared)
    assert plan.workflow["3"]["_meta"] == {"title": "KSampler"}


def test_the_split_lists_are_marked_for_the_task_script():
    plan = tasks.plan_tasks(SEEDS_INTO_SAMPLER)
    meta = plan.workflow["5"]["_meta"]
    assert meta[tasks.TASK_META] == "seed"
    assert meta[tasks.TYPE_META] == "INT"
    assert meta[tasks.VALUES_META] == ["1", "2", "3", "4"]
    assert meta[tasks.ITEMS_META] == [1, 2, 3, 4]
    # The workflow that was planned isn't changed.
    assert "_meta" not in SEEDS_INTO_SAMPLER["5"]


def test_a_list_planned_again_with_other_values_counts_them_again():
    """The panel plans a workflow again each time the customer edits it."""
    for end in (4, 3, 6):
        planned = workflow(n5=int_values(1, end), n3=sampler(seed=["5", 0]), n9=save(["3", 0]))
        plan = tasks.plan_tasks(planned)
        assert plan.count == end
        assert len(job_tasks(plan)) == end
        named = tasks.name_local_outputs(planned)
        assert named is not None
        prefixes = _prefixes(named, "9")
        assert prefixes == [f"ComfyUI_seed-{seed}" for seed in range(1, end + 1)]


def test_paired_lists_planned_again_pad_to_the_new_length():
    for seeds in (4, 2, 5):
        plan = tasks.plan_tasks(
            workflow(
                n5=int_values(1, seeds),
                n6=float_list("5, 6.5, 8"),
                n3=sampler(seed=["5", 0], cfg=["6", 0]),
                n9=save(["3", 0]),
            )
        )
        assert len(job_tasks(plan)) == max(seeds, 3)


def test_a_template_without_the_task_values_line_runs_one_task():
    template = copy.deepcopy(TEMPLATE)
    template["steps"][0]["script"]["embeddedFiles"][0]["data"] = "print('studio')\n"
    assert not tasks.supports_tasks(template)
    plan = tasks.plan_tasks(SEEDS_INTO_SAMPLER, split=False)
    assert plan.count == 1
    assert not class_types(plan) & set(tasks.DEADLINE_NODES)


def test_a_template_whose_step_has_its_own_task_parameters_runs_one_task():
    template = copy.deepcopy(TEMPLATE)
    template["steps"][0]["parameterSpace"] = {
        "taskParameterDefinitions": [{"name": "Frame", "type": "INT", "range": "1-3"}]
    }
    assert not tasks.supports_tasks(template)
    assert tasks.supports_tasks(TEMPLATE)


def test_task_parameters_are_passed_as_arguments_not_written_into_the_script():
    plan = tasks.plan_tasks(
        workflow(
            n5=int_values(1, 2),
            n6=float_list("5, 6.5"),
            n7=combine(a=["5", 0], b=["6", 0]),
            n3=sampler(seed=["7", 0], cfg=["7", 1]),
            n9=save(["3", 0]),
        )
    )
    template = tasks.add_task_parameters(TEMPLATE, plan)
    step = template["steps"][0]
    assert step["script"]["actions"]["onRun"]["args"] == [
        "{{Task.File.Run}}",
        "seed={{Task.Param.seed}}",
        "cfg={{Task.Param.cfg}}",
    ]
    assert step["script"]["embeddedFiles"] == TEMPLATE["steps"][0]["script"]["embeddedFiles"]
    assert step["parameterSpace"]["combination"] == "seed * cfg"
    # The template passed in is left as it was.
    assert "parameterSpace" not in TEMPLATE["steps"][0]


def _prefixes(prompt: dict, save_id: str) -> list[str]:
    """The prefixes a local run gives a Save node's files, one per run."""
    prefix = prompt[save_id]["inputs"]["filename_prefix"]
    node = prompt[prefix[0]]
    if node["class_type"] == "StringConcatenate":
        node = prompt[node["inputs"]["string_b"][0]]
        return [f"<wired>{line}" for line in node["inputs"]["values"].split("\n")]
    assert node["class_type"] == "DeadlineTextValues"
    return node["inputs"]["values"].split("\n")


def test_a_local_run_names_files_like_the_jobs_tasks():
    prompt = workflow(
        n5=int_values(1, 4),
        n6=float_list("5, 6.5, 8"),
        n7=combine(a=["5", 0], b=["6", 0]),
        n3=sampler(seed=["7", 0], cfg=["7", 1]),
        n9=save(["3", 0]),
    )
    named = tasks.name_local_outputs(prompt)
    assert named is not None
    assert _prefixes(named, "9") == [
        f"ComfyUI_seed-{seed}_cfg-{cfg}" for seed in (1, 2, 3, 4) for cfg in ("5.0", "6.5", "8.0")
    ]
    # Only the Save node's prefix changes.
    assert {key: node for key, node in named.items() if key in prompt and key != "9"} == {
        key: node for key, node in prompt.items() if key != "9"
    }


def test_a_local_run_adds_values_to_every_save_node():
    prompt = workflow(
        n5=text_values("a", "b"),
        n6={"class_type": "CLIPTextEncode", "inputs": {"text": ["5", 0], "clip": ["1", 1]}},
        n3=sampler(positive=["6", 0]),
        n9=save(["3", 0], "First"),
        n10={"class_type": "PreviewAny", "inputs": {"source": ["3", 0]}},
        n11=save(["3", 0], "Second"),
    )
    named = tasks.name_local_outputs(prompt)
    assert named is not None
    assert _prefixes(named, "9") == ["First_text-1", "First_text-2"]
    assert _prefixes(named, "11") == ["Second_text-1", "Second_text-2"]


def test_a_local_run_adds_values_to_a_wired_prefix():
    prompt = workflow(
        n5=int_list("7, 8"),
        n3=sampler(seed=["5", 0]),
        n6={"class_type": "PrimitiveString", "inputs": {"value": "shot"}},
        n9=save(["3", 0], ["6", 0]),
    )
    named = tasks.name_local_outputs(prompt)
    assert named is not None
    assert _prefixes(named, "9") == ["<wired>_seed-7", "<wired>_seed-8"]


@pytest.mark.parametrize(
    "prompt",
    [
        workflow(n3=sampler(), n9=save(["3", 0])),
        workflow(
            n5=int_list("1, 2"),
            n3=sampler(seed=["5", 0]),
            n9=save(["3", 0], "A"),
            **OTHER_BRANCH,
        ),
    ],
    ids=["no lists", "one task"],
)
def test_a_local_run_keeps_comfyuis_names_when_the_job_runs_one_task(prompt):
    assert tasks.name_local_outputs(prompt) is None


def test_long_names_give_way_to_the_values_alone():
    suffix = tasks.name_suffix([("a" * 60, "1"), ("b" * 60, "2.5")])
    assert suffix == "_items-1-2.5"
    assert tasks.name_suffix([("seed", "1"), ("cfg", "6.5")]) == "_seed-1_cfg-6.5"


def _encoded_prompts(text_input: list) -> dict:
    return {"class_type": "CLIPTextEncode", "inputs": {"text": text_input, "clip": ["1", 1]}}


def test_lists_that_meet_through_another_node_pair_where_they_meet():
    """Prompts reach KSampler through CLIP Text Encode, and meet the seeds there. ComfyUI pairs
    the 3 conditionings with the 4 seeds, repeating the last prompt."""
    prompt = workflow(
        n5=text_values("p1", "p2", "p3"),
        n6=_encoded_prompts(["5", 0]),
        n7=int_values(1, 4),
        n3=sampler(seed=["7", 0], positive=["6", 0]),
        n9=save(["3", 0], "x"),
    )
    plan = tasks.plan_tasks(prompt)
    assert plan.count == 4
    assert job_tasks(plan) == [
        {"seed": "1", "text": "1"},
        {"seed": "2", "text": "2"},
        {"seed": "3", "text": "3"},
        {"seed": "4", "text": "3"},
    ]
    named = tasks.name_local_outputs(prompt)
    assert named is not None
    assert _prefixes(named, "9") == [
        "x_seed-1_text-1",
        "x_seed-2_text-2",
        "x_seed-3_text-3",
        "x_seed-4_text-3",
    ]


def test_lists_combined_before_another_node_make_every_combination():
    prompt = workflow(
        n5=text_values("p1", "p2", "p3"),
        n7=int_values(1, 4),
        n8=combine(a=["5", 0], b=["7", 0]),
        n6=_encoded_prompts(["8", 0]),
        n3=sampler(seed=["8", 1], positive=["6", 0]),
        n9=save(["3", 0], "x"),
    )
    plan = tasks.plan_tasks(prompt)
    assert plan.count == 12
    assert job_tasks(plan) == [
        {"text": str(line), "seed": str(seed)} for line in (1, 2, 3) for seed in (1, 2, 3, 4)
    ]
    named = tasks.name_local_outputs(prompt)
    assert named is not None
    assert _prefixes(named, "9") == [
        f"x_text-{line}_seed-{seed}" for line in (1, 2, 3) for seed in (1, 2, 3, 4)
    ]


def _symlink(link: Path, target: Path) -> None:
    try:
        link.symlink_to(target, target_is_directory=target.is_dir())
    except (OSError, NotImplementedError):
        pytest.skip("Symbolic links aren't available")


def _folder_workflow(folder: str = "cats") -> dict:
    return workflow(
        n3={"class_type": "LoadImageDataSetFromFolder", "inputs": {"folder": folder}},
        n4={"class_type": "ImageScaleBy", "inputs": {"image": ["3", 0], "scale_by": 2.0}},
        n9=save(["4", 0]),
    )


def _files(plan: tasks.TaskPlan) -> list[str]:
    return sorted(plan.workflow["3"]["_meta"][tasks.FILES_META])


def test_folder_images_never_name_a_file_outside_the_input_directory(tmp_path):
    """The task script loads each image, so one that links out can't be a task: it isn't
    attached."""
    input_dir = tmp_path / "input"
    _images(input_dir / "cats", "a.png", "b.jpg")
    documents = tmp_path / "Documents"
    _images(documents, "passport.jpg")
    _symlink(input_dir / "cats" / "passport.jpg", documents / "passport.jpg")
    plan = tasks.plan_tasks(_folder_workflow(), input_dir)
    assert _files(plan) == ["cats/a.png", "cats/b.jpg"]
    [warning] = plan.warnings
    assert "lead outside ComfyUI's input folder" in warning


def test_a_folder_that_links_outside_the_input_directory_runs_as_one_task(tmp_path):
    input_dir = tmp_path / "input"
    input_dir.mkdir()
    _images(tmp_path / "Documents", "passport.jpg", "visa.png")
    _symlink(input_dir / "documents", tmp_path / "Documents")
    plan = tasks.plan_tasks(_folder_workflow("documents"), input_dir)
    assert plan.count == 1
    assert tasks.FILES_META not in plan.workflow["3"].get("_meta", {})


@pytest.mark.parametrize("folder", ["absolute", "elsewhere/../cats", "cats/", "./cats"])
def test_folder_images_are_paths_in_the_input_directory(tmp_path, folder):
    """Whatever the workflow's folder says, the job maps the input directory."""
    input_dir = tmp_path / "input"
    _images(input_dir / "cats", "a.png", "b.jpg")
    name = str(input_dir / "cats") if folder == "absolute" else folder
    plan = tasks.plan_tasks(_folder_workflow(name), input_dir)
    assert _files(plan) == ["cats/a.png", "cats/b.jpg"]


def test_folder_images_in_an_input_directory_that_is_a_link(tmp_path):
    disk = tmp_path / "disk" / "input"
    _images(disk / "cats", "a.png", "b.jpg")
    input_dir = tmp_path / "ComfyUI" / "input"
    input_dir.parent.mkdir()
    _symlink(input_dir, disk)
    plan = tasks.plan_tasks(_folder_workflow(), input_dir)
    assert _files(plan) == ["cats/a.png", "cats/b.jpg"]


def test_a_folder_too_big_to_attach_runs_as_one_task(tmp_path, monkeypatch):
    """Its images aren't attached, so a task couldn't load them."""
    from deadline.comfyui_submitter import submit

    monkeypatch.setattr(submit, "MAX_FOLDER_FILES", 3)
    input_dir = tmp_path / "input"
    _images(input_dir / "cats", "a.png", "b.png", "c.png", "d.png")
    plan = tasks.plan_tasks(_folder_workflow(), input_dir)
    assert plan.count == 1
    assert "too big" in plan.warnings[-1]


def test_folders_run_as_one_task_without_comfyuis_input_directory():
    plan = tasks.plan_tasks(_folder_workflow())
    assert plan.count == 1


@pytest.mark.parametrize(
    "seeds, kind",
    [("1, 9223372036854775807", "INT"), ("1, 9223372036854775808", "STRING")],
)
def test_seeds_past_openjds_64_bit_integers_are_text(seeds, kind):
    """OpenJD's sessions hold an INT task parameter as a signed 64-bit integer, so a task with a
    seed past 2**63 - 1, which KSampler takes, fails on the worker unless it's text."""
    plan = tasks.plan_tasks(
        workflow(n5=int_list(seeds), n3=sampler(seed=["5", 0]), n9=save(["3", 0]))
    )
    assert [parameter.type for parameter in plan.parameters] == [kind]
    assert [task["seed"] for task in job_tasks(plan)] == [s.strip() for s in seeds.split(",")]


def test_a_save_node_no_list_reaches_doesnt_stop_the_split():
    """A local run saves it once, so the job's first task saves it, and the job still runs a task
    per value."""
    prompt = workflow(
        n5=int_list("1, 2, 3"),
        n3=sampler(seed=["5", 0]),
        n9=save(["3", 0], "Varied"),
        n4=sampler(seed=7),
        n10=save(["4", 0], "Still"),
    )
    plan = tasks.plan_tasks(prompt)
    assert plan.count == 3
    assert plan.warnings == []
    assert plan.workflow["10"]["_meta"][tasks.ONCE_META] is True
    assert tasks.ONCE_META not in plan.workflow["9"].get("_meta", {})
    named = tasks.name_local_outputs(prompt)
    assert named is not None
    assert _prefixes(named, "9") == ["Varied_seed-1", "Varied_seed-2", "Varied_seed-3"]
    # Saved once, locally as on the farm, with its own name.
    assert named["10"]["inputs"]["filename_prefix"] == "Still"


# KSampler's limits, as its INPUT_TYPES give them.
KSAMPLER_LIMITS = {"seed": (0, 2**64 - 1), "cfg": (0.0, 100.0), "steps": (1, 10000)}


def ksampler_limits(class_type: str, name: str):
    return KSAMPLER_LIMITS.get(name) if class_type == "KSampler" else None


@pytest.mark.parametrize(
    "nodes, message",
    [
        (
            {"n5": int_list("-5, 1"), "n3": sampler(seed=["5", 0])},
            "Int Values #5 has -5, and the seed of KSampler #3 takes at least 0.",
        ),
        (
            {"n5": float_list("5, 200"), "n3": sampler(cfg=["5", 0])},
            "Float Values #5 has 200.0, and the cfg of KSampler #3 takes at most 100.0.",
        ),
        # Through Combine Values, whose outputs the task script also replaces with values.
        (
            {
                "n5": int_values(0, 2),
                "n6": float_list("5, 6.5"),
                "n7": combine(a=["6", 0], b=["5", 0]),
                "n3": sampler(cfg=["7", 0], steps=["7", 1]),
            },
            "Int Values #5 has 0, and the steps of KSampler #3 takes at least 1.",
        ),
    ],
)
def test_values_outside_a_fields_limits_are_refused(nodes, message):
    """A local run passes them through a link, which ComfyUI doesn't check, but each task writes
    its value into the field, which the worker's ComfyUI checks."""
    with pytest.raises(SubmitError) as raised:
        tasks.plan_tasks(workflow(**nodes, n9=save(["3", 0])), limits=ksampler_limits)
    assert str(raised.value).startswith(message)


def test_values_within_a_fields_limits_are_tasks():
    plan = tasks.plan_tasks(
        workflow(
            n5=int_list("0, 18446744073709551615"),
            n6=float_list("0, 100"),
            n3=sampler(seed=["5", 0], cfg=["6", 0]),
            n9=save(["3", 0]),
        ),
        limits=ksampler_limits,
    )
    assert plan.count == 2


def test_values_that_reach_a_field_through_another_node_arent_checked():
    """Only a field the task script writes a value into is checked by ComfyUI on the worker."""
    plan = tasks.plan_tasks(
        workflow(
            n5=int_list("-5, 1"),
            n6={"class_type": "MathExpression", "inputs": {"a": ["5", 0]}},
            n3=sampler(seed=["6", 0]),
            n9=save(["3", 0]),
        ),
        limits=ksampler_limits,
    )
    assert plan.count == 2


def test_tasks_with_the_same_values_run_as_one_task():
    """Two tasks with the same values would save files with the same names, and a Save node no
    list reaches twice, so the workflow runs as one task, as a local run does."""
    plan = tasks.plan_tasks(
        workflow(
            n5=int_list("42, 7, 42"),
            n3=sampler(seed=["5", 0]),
            n9=save(["3", 0], "Varied"),
            n4=sampler(seed=7),
            n10=save(["4", 0], "Still"),
        )
    )
    assert plan.count == 1
    [warning] = plan.warnings
    assert "one task" in warning
    assert "two of its tasks would have the same values (seed=42)" in warning
