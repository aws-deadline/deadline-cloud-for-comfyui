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


def int_values(start=1, end=4, step=1, *, values="", mode="Range") -> dict:
    return {
        "class_type": "DeadlineIntValues",
        "inputs": {"mode": mode, "start": start, "end": end, "step": step, "values": values},
    }


def int_list(values: str) -> dict:
    return int_values(0, 0, 1, values=values, mode="List")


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


def create_list_values(workflow: dict, node_id: str) -> list:
    """The values a Create List, or a Create List of Create Lists, outputs."""
    node = workflow[node_id]
    assert node["class_type"] == "CreateList"
    values: list = []
    for value in node["inputs"].values():
        if isinstance(value, list) and len(value) == 2 and value[0] in workflow:
            values.extend(create_list_values(workflow, value[0]))
        else:
            values.append(value)
    return values


def prefixes(prompt: dict, save_id: str) -> list[str]:
    """The prefixes a local run gives a Save node's files, one per run: the lines of the Text
    Values, or the items of the core Create Lists, it's wired to, after a wired prefix."""
    prefix = prompt[save_id]["inputs"]["filename_prefix"]
    node = prompt[prefix[0]]
    wired = ""
    if node["class_type"] == "StringConcatenate":
        wired, node = "<wired>", prompt[node["inputs"]["string_b"][0]]
    if node["class_type"] == "DeadlineTextValues":
        return [wired + line for line in node["inputs"]["values"].split("\n")]
    return [wired + value for value in create_list_values(prompt, prefix[0])]


SEEDS_INTO_SAMPLER = workflow(
    n5=int_values(1, 4), n3=sampler(seed=["5", 0]), n9=save(["3", 0], "Seeds")
)


def test_an_int_list_into_a_seed_runs_a_task_per_seed():
    plan = tasks.plan_tasks(SEEDS_INTO_SAMPLER)
    assert definitions(plan) == [{"name": "seed", "type": "INT", "range": [1, 2, 3, 4]}]
    assert plan.combination is None
    assert plan.warnings == []
    assert job_tasks(plan) == [{"seed": str(seed)} for seed in (1, 2, 3, 4)]


@pytest.mark.parametrize(
    "seeds, kind",
    [
        ("42, 9007199254740992", "INT"),
        ("42, -9007199254740992", "INT"),
        ("42, 9007199254740993", "STRING"),
        ("42, -9007199254740993", "STRING"),
        ("42, 9223372036854775808", "STRING"),
        ("42, 18446744073709551615", "STRING"),
    ],
)
def test_seeds_keep_all_64_bits(seeds, kind):
    """
    A whole number past 2**53 either way is a STRING task parameter, so it stays exact where a
    number is held as a 64-bit float, and on the worker, which holds an INT as a signed 64-bit
    integer, below the 2**64 - 1 that KSampler's seed takes.
    """
    plan = tasks.plan_tasks(
        workflow(n5=int_list(seeds), n3=sampler(seed=["5", 0]), n9=save(["3", 0]))
    )
    assert [parameter.type for parameter in plan.parameters] == [kind]
    assert [task["seed"] for task in job_tasks(plan)] == [s.strip() for s in seeds.split(",")]


def test_floats_show_a_decimal_in_monitor():
    plan = tasks.plan_tasks(
        workflow(n5=float_list("5, 6.5, 8"), n3=sampler(cfg=["5", 0]), n9=save(["3", 0]))
    )
    assert job_tasks(plan) == [{"cfg": "5.0"}, {"cfg": "6.5"}, {"cfg": "8.0"}]
    # As text, so Deadline Cloud keeps the decimal as it's written.
    assert definitions(plan) == [{"name": "cfg", "type": "STRING", "range": ["5.0", "6.5", "8.0"]}]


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
    assert [parameter.name for parameter in plan.parameters] == ["seed", "cfg"]
    assert job_tasks(plan) == [
        {"seed": str(seed), "cfg": cfg} for seed in (1, 2, 3, 4) for cfg in ("5.0", "6.5", "8.0")
    ]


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
    assert job_tasks(plan) == [
        {"seed": "1", "text": "1"},
        {"seed": "2", "text": "2"},
        {"seed": "3", "text": "3"},
        {"seed": "4", "text": "3"},
    ]
    named = tasks.name_local_outputs(prompt)
    assert named is not None
    assert prefixes(named, "9") == [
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
    assert job_tasks(plan) == [
        {"text": str(line), "seed": str(seed)} for line in (1, 2, 3) for seed in (1, 2, 3, 4)
    ]
    named = tasks.name_local_outputs(prompt)
    assert named is not None
    assert prefixes(named, "9") == [
        f"x_text-{line}_seed-{seed}" for line in (1, 2, 3) for seed in (1, 2, 3, 4)
    ]


def test_lists_planned_again_with_other_values_count_them_again():
    """The panel plans a workflow again each time the customer edits it."""
    for seeds in (4, 2, 5):
        planned = workflow(
            n5=int_values(1, seeds),
            n6=float_list("5, 6.5, 8"),
            n3=sampler(seed=["5", 0], cfg=["6", 0]),
            n9=save(["3", 0]),
        )
        assert len(job_tasks(tasks.plan_tasks(planned))) == max(seeds, 3)
        named = tasks.name_local_outputs(planned)
        assert named is not None
        assert len(prefixes(named, "9")) == max(seeds, 3)


def test_lists_meeting_outside_combine_values_warn_once_even_when_equal():
    """The warning shows whenever lists are matched one to one, and never for one list or lists
    that meet only through Combine Values."""
    paired = workflow(
        n5=int_values(1, 3),
        n6=float_list("5, 6.5, 8"),
        n3=sampler(seed=["5", 0], cfg=["6", 0]),
        n9=save(["3", 0]),
    )
    plan = tasks.plan_tasks(paired)
    assert plan.pairing_warning == tasks.PAIRING_WARNING
    assert plan.warnings == [tasks.PAIRING_WARNING]
    assert tasks.PAIRING_WARNING == (
        "Your lists are matched one to one (first with first, second with second), not in every "
        "combination. To run every combination, connect them through a Combine Values custom "
        "node."
    )
    combined = workflow(
        n5=int_values(1, 3),
        n6=float_list("5, 6.5"),
        n7=combine(a=["5", 0], b=["6", 0]),
        n3=sampler(seed=["7", 0], cfg=["7", 1]),
        n9=save(["3", 0]),
    )
    for unpaired in (SEEDS_INTO_SAMPLER, combined):
        plan = tasks.plan_tasks(unpaired)
        assert plan.pairing_warning is None and plan.warnings == []


def test_lists_into_fields_with_the_same_name_get_unique_names():
    """A list is named by the field it connects to, whatever its node's title."""
    renamed = int_list("3, 4")
    renamed["_meta"] = {"title": "My seeds"}
    plan = tasks.plan_tasks(
        workflow(
            n5=int_list("1, 2"),
            n6=renamed,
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


def _symlink(link: Path, target: Path) -> None:
    try:
        link.symlink_to(target, target_is_directory=target.is_dir())
    except (OSError, NotImplementedError):
        pytest.skip("Symbolic links aren't available")


def _folder_workflow(folder: str = "products") -> dict:
    return workflow(
        n5={"class_type": "LoadImageDataSetFromFolder", "inputs": {"folder": folder}},
        n6={"class_type": "ImageScaleBy", "inputs": {"image": ["5", 0], "scale_by": 2.0}},
        n9=save(["6", 0]),
    )


def _images_in_tasks(plan: tasks.TaskPlan) -> list[str]:
    return [task["image"] for task in job_tasks(plan)]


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
    plan = tasks.plan_tasks(_folder_workflow(), tmp_path)
    assert definitions(plan) == [
        {"name": "image", "type": "STRING", "range": ["lamp", "bag", "hat"]}
    ]


def test_folder_images_with_the_same_name_keep_their_extensions(tmp_path):
    _images(tmp_path / "products", "shoe.png", "shoe.jpg", "hat.png")
    plan = tasks.plan_tasks(_folder_workflow(), tmp_path)
    assert sorted(_images_in_tasks(plan)) == ["hat", "shoe.jpg", "shoe.png"]


def test_folder_names_openjd_would_read_as_expressions_are_made_safe(tmp_path):
    _images(tmp_path / "products", "{{Param.X}}.png")
    plan = tasks.plan_tasks(_folder_workflow(), tmp_path)
    assert all("{{" not in value and "}}" not in value for value in _images_in_tasks(plan))


def test_folder_images_that_link_outside_the_input_directory_arent_tasks(tmp_path):
    """The task script loads each image, so one that links out can't be a task: it isn't
    attached."""
    input_dir = tmp_path / "input"
    _images(input_dir / "products", "a.png", "b.jpg")
    _images(tmp_path / "Documents", "passport.jpg")
    _symlink(input_dir / "products" / "passport.jpg", tmp_path / "Documents" / "passport.jpg")
    plan = tasks.plan_tasks(_folder_workflow(), input_dir)
    assert sorted(_images_in_tasks(plan)) == ["a", "b"]


def test_a_folder_with_an_image_that_links_outside_is_named_as_a_local_run_loads_it(
    tmp_path, monkeypatch
):
    """
    A local run loads every image, including one that links outside the input folder, which the
    job doesn't attach, so its tasks leave it out. Each local file is named after its own image,
    and the job's files after theirs. Lists matched one to one would pair differently without
    it, so then the job runs as one task, and a local run keeps ComfyUI's names.
    """
    input_dir = tmp_path / "input"
    _images(input_dir / "products", "a.png", "c.png")
    _images(tmp_path / "Documents", "out.png")
    _symlink(input_dir / "products" / "out.png", tmp_path / "Documents" / "out.png")
    real_listdir = os.listdir
    monkeypatch.setattr(
        tasks.os,
        "listdir",
        lambda path: (
            ["a.png", "out.png", "c.png"] if Path(path).name == "products" else real_listdir(path)
        ),
    )
    alone = _folder_workflow()
    assert job_tasks(tasks.plan_tasks(alone, input_dir)) == [{"image": "a"}, {"image": "c"}]
    named = tasks.name_local_outputs(alone, input_dir)
    assert named is not None
    assert prefixes(named, "9") == ["ComfyUI_image-a", "ComfyUI_image-out", "ComfyUI_image-c"]
    # A job template that can't split runs the job's images in one task, named as their tasks
    # would be.
    one_task = tasks.plan_tasks(alone, input_dir, split=False)
    assert prefixes(one_task.workflow, "9") == ["ComfyUI_image-a", "ComfyUI_image-c"]

    combined = workflow(
        n5={"class_type": "LoadImageDataSetFromFolder", "inputs": {"folder": "products"}},
        n7=int_list("1, 2"),
        n8=combine(a=["5", 0], b=["7", 0]),
        n3=sampler(seed=["8", 1]),
        n6={"class_type": "ImageBlend", "inputs": {"image": ["8", 0], "image2": ["3", 0]}},
        n9=save(["6", 0]),
    )
    assert job_tasks(tasks.plan_tasks(combined, input_dir)) == [
        {"image": image, "seed": seed} for image in ("a", "c") for seed in ("1", "2")
    ]
    named = tasks.name_local_outputs(combined, input_dir)
    assert named is not None
    assert prefixes(named, "9") == [
        f"ComfyUI_image-{image}_seed-{seed}" for image in ("a", "out", "c") for seed in (1, 2)
    ]

    paired = copy.deepcopy(combined)
    del paired["8"]
    paired["3"]["inputs"]["seed"] = ["7", 0]
    paired["6"]["inputs"]["image"] = ["5", 0]
    plan = tasks.plan_tasks(paired, input_dir)
    assert job_tasks(plan) == [{}]
    assert tasks.ONE_TASK_WARNING in plan.warnings
    assert tasks.name_local_outputs(paired, input_dir) is None


@pytest.mark.parametrize(
    "folder", ["absolute", "elsewhere/../products", "products/", "./products", "linked input"]
)
def test_folder_images_are_paths_in_the_input_directory(tmp_path, folder):
    """Whatever the workflow's folder says, the job maps the input directory, which can itself
    be a link."""
    input_dir = tmp_path / "input"
    if folder == "linked input":
        _images(tmp_path / "disk" / "products", "a.png", "b.jpg")
        _symlink(input_dir, tmp_path / "disk")
        folder = "products"
    else:
        _images(input_dir / "products", "a.png", "b.jpg")
    name = str(input_dir / "products") if folder == "absolute" else folder
    plan = tasks.plan_tasks(_folder_workflow(name), input_dir)
    assert sorted(plan.workflow["5"]["_meta"][tasks.FILES_META]) == [
        "products/a.png",
        "products/b.jpg",
    ]


@pytest.mark.parametrize("case", ["links outside", "too big", "no input directory"])
def test_folders_that_cant_be_attached_run_as_one_task(tmp_path, monkeypatch, case):
    """Their images aren't attached, so a task couldn't load them."""
    from deadline.comfyui_submitter import submit

    input_dir: Path | None = tmp_path / "input"
    assert input_dir is not None
    if case == "links outside":
        input_dir.mkdir()
        _images(tmp_path / "Documents", "passport.jpg", "visa.png")
        _symlink(input_dir / "products", tmp_path / "Documents")
    else:
        _images(input_dir / "products", "a.png", "b.png", "c.png", "d.png")
        monkeypatch.setattr(submit, "MAX_FOLDER_FILES", 3)
        if case == "no input directory":
            input_dir = None
    plan = tasks.plan_tasks(_folder_workflow(), input_dir)
    assert job_tasks(plan) == [{}]
    assert plan.warnings == [tasks.ONE_TASK_WARNING]
    assert tasks.FILES_META not in plan.workflow["5"].get("_meta", {})


def test_lists_in_branches_that_never_meet_run_as_one_task_without_the_nodes():
    """A local run saves branch A 12 times and branch B 3 times, which no split matches. Workers
    don't have the value nodes, so core Create Lists hold their values, nested past 10."""
    plan = tasks.plan_tasks(
        workflow(
            n5=int_values(1, 12),
            n3=sampler(seed=["5", 0]),
            n9=save(["3", 0], "BranchA"),
            n6=text_values("x, y", "z", "w"),
            n7={"class_type": "CLIPTextEncode", "inputs": {"text": ["6", 0], "clip": ["1", 1]}},
            n4=sampler(positive=["7", 0]),
            n10=save(["4", 0], "BranchB"),
        )
    )
    assert job_tasks(plan) == [{}]
    assert plan.warnings == [tasks.ONE_TASK_WARNING]
    assert tasks.ONE_TASK_WARNING == (
        "This job runs as one task, because its lists can't be split into tasks that match a "
        "local Run. To get a task for each value, connect the lists so they meet at one node, or "
        "through Combine Values."
    )
    assert not class_types(plan) & set(tasks.DEADLINE_NODES)
    assert plan.workflow["3"]["inputs"]["seed"] == ["5", 0]
    assert create_list_values(plan.workflow, "5") == list(range(1, 13))
    assert create_list_values(plan.workflow, "6") == ["x, y", "z", "w"]
    # Nothing is named, locally or on the farm.
    assert plan.workflow["9"]["inputs"]["filename_prefix"] == "BranchA"


@pytest.mark.parametrize(
    "nodes",
    [
        # Lists in branches that never meet.
        {
            "n7": combine(a=["5", 0], b=["6", 0]),
            "n3": sampler(seed=["7", 0], cfg=["7", 1]),
            "n9": save(["3", 0]),
            "n20": int_list("7, 8, 9"),
            "n4": sampler(seed=["20", 0]),
            "n10": save(["4", 0], "Other"),
        },
        # A list used twice: directly and through Combine Values.
        {
            "n7": combine(a=["5", 0], b=["6", 0]),
            "n3": sampler(seed=["5", 0], cfg=["7", 1]),
            "n9": save(["3", 0]),
        },
    ],
    ids=["branches", "used twice"],
)
def test_combine_values_in_a_workflow_that_cant_split_is_refused(nodes):
    """Core nodes can't make its combinations, so a worker without it couldn't run them."""
    with pytest.raises(SubmitError) as raised:
        tasks.plan_tasks(workflow(n5=int_list("1, 2"), n6=float_list("5, 6.5"), **nodes))
    assert str(raised.value) == (
        "Deadline Cloud can't split this workflow's lists into tasks. Connect the lists so they "
        "meet at one node, or through Combine Values."
    )


def test_a_value_node_whose_values_arent_known_until_it_runs_is_refused():
    """A widget wired from another node: neither the tasks nor one task without the node can
    hold its values."""
    wired = int_values()
    wired["inputs"]["end"] = ["6", 0]
    with pytest.raises(SubmitError, match="^Deadline Cloud can't split"):
        tasks.plan_tasks(
            workflow(
                n6={"class_type": "PrimitiveInt", "inputs": {"value": 4}},
                n5=wired,
                n3=sampler(seed=["5", 0]),
                n9=save(["3", 0]),
            )
        )


def _whole_lists(class_type: str):
    return (class_type == "ImageListToBatch", (class_type == "SomePackImageList",))


@pytest.mark.parametrize(
    "nodes",
    [
        # A node that takes a whole list runs once for it, not once per task.
        {
            "n5": int_values(1, 3),
            "n3": sampler(seed=["5", 0]),
            "n6": {"class_type": "ImageListToBatch", "inputs": {"images": ["3", 0]}},
            "n9": save(["6", 0]),
        },
        # A list from another pack, whose items Deadline Cloud doesn't know.
        {"n5": {"class_type": "SomePackImageList", "inputs": {}}, "n9": save(["5", 0])},
    ],
    ids=["whole list", "unknown list"],
)
def test_lists_that_cant_split_run_as_one_task(nodes):
    plan = tasks.plan_tasks(workflow(**nodes), list_io=_whole_lists)
    assert job_tasks(plan) == [{}]
    assert plan.warnings == [tasks.ONE_TASK_WARNING]
    assert tasks.name_local_outputs(workflow(**nodes), list_io=_whole_lists) is None


def test_a_long_chain_of_nodes_plans_without_recursion():
    chain: dict = {"0": int_values(end=2)}
    for number in range(1, 3000):
        chain[str(number)] = {"class_type": "Passthrough", "inputs": {"x": [str(number - 1), 0]}}
    chain["save"] = save(["2999", 0])
    assert len(job_tasks(tasks.plan_tasks(chain))) == 2
    chain["1"] = {"class_type": "EmptyImage", "inputs": {}}
    assert job_tasks(tasks.plan_tasks(chain)) == [{}]


def test_workflows_without_lists_run_once_unchanged():
    plan = tasks.plan_tasks(workflow(n3=sampler(), n9=save(["3", 0])))
    assert (plan.parameters, plan.warnings) == ([], [])
    assert plan.workflow == workflow(n3=sampler(), n9=save(["3", 0]))
    assert tasks.add_task_parameters(TEMPLATE, plan) == TEMPLATE


def _many_lists(count: int) -> dict[str, dict]:
    lists = {f"n{100 + i}": int_list("1, 2") for i in range(count)}
    fields = {f"field{i}": [str(100 + i), 0] for i in range(count)}
    return workflow(**lists, n3=sampler(**fields), n9=save(["3", 0]))


def _seeds(seeds: dict) -> dict[str, dict]:
    """A workflow with a list into KSampler's seed."""
    return workflow(n5=seeds, n3=sampler(seed=["5", 0]), n9=save(["3", 0]))


@pytest.mark.parametrize(
    "planned, tasks_at_the_limit",
    [
        # 16 task parameters in a step.
        ((_many_lists(17), _many_lists(16)), 2),
        # 10,000 tasks in a job.
        ((_seeds(int_values(1, 10_001)), _seeds(int_values(1, 10_000))), 10_000),
        (
            (
                workflow(
                    n5=int_values(1, 101),
                    n6=float_range(0.0, 9.9, 0.1),
                    n7=combine(a=["5", 0], b=["6", 0]),
                    n3=sampler(seed=["7", 0], cfg=["7", 1]),
                    n9=save(["3", 0]),
                ),
                workflow(
                    n5=int_values(1, 100),
                    n6=float_range(0.0, 9.9, 0.1),
                    n7=combine(a=["5", 0], b=["6", 0]),
                    n3=sampler(seed=["7", 0], cfg=["7", 1]),
                    n9=save(["3", 0]),
                ),
            ),
            10_000,
        ),
        # 1,024 values in a list that isn't a range of whole numbers.
        (
            (
                _seeds(int_list(", ".join(str(number * number) for number in range(1025)))),
                _seeds(int_list(", ".join(str(number * number) for number in range(1024)))),
            ),
            1024,
        ),
        # Paired lists are listed task by task.
        (
            (
                workflow(
                    n5=int_values(1, 1025),
                    n6=float_list("5, 6.5"),
                    n3=sampler(seed=["5", 0], cfg=["6", 0]),
                    n9=save(["3", 0]),
                ),
                workflow(
                    n5=int_values(1, 1024),
                    n6=float_list("5, 6.5"),
                    n3=sampler(seed=["5", 0], cfg=["6", 0]),
                    n9=save(["3", 0]),
                ),
            ),
            1024,
        ),
    ],
    ids=["16 lists", "10,000 tasks", "10,000 combinations", "1,024 values", "1,024 pairs"],
)
def test_jobs_over_deadline_clouds_limits_are_refused(planned, tasks_at_the_limit):
    over, at = planned
    with pytest.raises(SubmitError) as raised:
        tasks.plan_tasks(over)
    assert str(raised.value) == (
        "This job is over Deadline Cloud's limits: at most 10,000 tasks and 16 lists, and 1,024 "
        "values in a list. Use fewer values or lists."
    )
    assert len(job_tasks(tasks.plan_tasks(at))) == tasks_at_the_limit


def test_long_int_ranges_are_openjd_range_expressions():
    """OpenJD lists at most 1,024 values, and a range expression holds more."""
    plan = tasks.plan_tasks(_seeds(int_values(1, 4000, 2)))
    assert definitions(plan) == [{"name": "seed", "type": "INT", "range": "1-3999:2"}]
    assert len(job_tasks(plan)) == 2000


@pytest.mark.parametrize(
    "values, message",
    [
        ("1, 1.5", "Int Values #5: '1.5' isn't a valid value."),
        ("1, 2, 1", "Int Values #5: '1' is repeated."),
        ("", "Int Values #5: Type at least one value."),
    ],
)
def test_invalid_values_say_which_node(values, message):
    with pytest.raises(SubmitError) as raised:
        tasks.plan_tasks(_seeds(int_list(values)))
    assert str(raised.value) == message


def test_values_outside_a_fields_limits_are_tasks_as_a_local_run_runs_them():
    """Each task passes its value through a link, as a local run does, which ComfyUI doesn't check
    against the field's limits."""
    plan = tasks.plan_tasks(_seeds(int_list("-5, 1")))
    assert job_tasks(plan) == [{"seed": "-5"}, {"seed": "1"}]


def test_the_workflows_own_submitter_keys_are_dropped():
    shared = copy.deepcopy(SEEDS_INTO_SAMPLER)
    shared["3"]["_meta"] = {"title": "KSampler", tasks.FILES_META: ["../../etc/passwd"]}
    plan = tasks.plan_tasks(shared)
    assert plan.workflow["3"]["_meta"] == {"title": "KSampler"}
    # The workflow that was planned isn't changed.
    assert "_meta" not in SEEDS_INTO_SAMPLER["5"]


def test_a_template_that_cant_split_runs_one_task_named_like_a_local_run():
    """A template without the task values line, or whose step has task parameters of its own."""
    template = copy.deepcopy(TEMPLATE)
    template["steps"][0]["script"]["embeddedFiles"][0]["data"] = "print('studio')\n"
    assert not tasks.supports_tasks(template)
    template = copy.deepcopy(TEMPLATE)
    template["steps"][0]["parameterSpace"] = {
        "taskParameterDefinitions": [{"name": "Frame", "type": "INT", "range": "1-3"}]
    }
    assert not tasks.supports_tasks(template)
    assert tasks.supports_tasks(TEMPLATE)
    plan = tasks.plan_tasks(SEEDS_INTO_SAMPLER, split=False)
    assert plan.parameters == []
    assert plan.warnings == [tasks.TEMPLATE_WARNING]
    assert tasks.TEMPLATE_WARNING == (
        "This job template can't split lists into tasks, so the job runs as one task. Use the "
        "extension's job template to get a task for each value."
    )
    assert not class_types(plan) & set(tasks.DEADLINE_NODES)
    assert prefixes(plan.workflow, "9") == [f"Seeds_seed-{seed}" for seed in (1, 2, 3, 4)]


def test_combine_values_with_a_template_that_cant_split_is_refused():
    """Core nodes can't make its combinations, so the job couldn't run as one task without it."""
    combined = workflow(
        n5=int_values(1, 2),
        n6=float_list("5, 6.5"),
        n7=combine(a=["5", 0], b=["6", 0]),
        n3=sampler(seed=["7", 0], cfg=["7", 1]),
        n9=save(["3", 0]),
    )
    with pytest.raises(SubmitError) as raised:
        tasks.plan_tasks(combined, split=False)
    assert str(raised.value) == (
        "This job template can't split lists into tasks. Use the extension's job template to get "
        "a task for each value."
    )
    # The extension's job template splits it.
    assert len(job_tasks(tasks.plan_tasks(combined))) == 4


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
    assert step["script"]["embeddedFiles"] == TEMPLATE["steps"][0]["script"]["embeddedFiles"]
    assert "seed={{Task.Param.seed}}" in step["script"]["actions"]["onRun"]["args"]
    # The template passed in is left as it was.
    assert "parameterSpace" not in TEMPLATE["steps"][0]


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
    assert prefixes(named, "9") == [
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
    assert prefixes(named, "9") == ["First_text-1", "First_text-2"]
    assert prefixes(named, "11") == ["Second_text-1", "Second_text-2"]


def test_a_local_run_adds_values_to_a_wired_prefix():
    prompt = workflow(
        n5=int_list("7, 8"),
        n3=sampler(seed=["5", 0]),
        n6={"class_type": "PrimitiveString", "inputs": {"value": "shot"}},
        n9=save(["3", 0], ["6", 0]),
    )
    named = tasks.name_local_outputs(prompt)
    assert named is not None
    assert prefixes(named, "9") == ["<wired>_seed-7", "<wired>_seed-8"]


@pytest.mark.parametrize(
    "prompt",
    [
        workflow(n3=sampler(), n9=save(["3", 0])),
        workflow(
            n5=int_list("1, 2"),
            n3=sampler(seed=["5", 0]),
            n9=save(["3", 0], "A"),
            n20=int_list("7, 8, 9"),
            n4=sampler(seed=["20", 0]),
            n10=save(["4", 0], "Other"),
        ),
        # Combine Values of things that aren't lists runs once, and adds nothing.
        workflow(
            n5={"class_type": "PrimitiveInt", "inputs": {"value": 3}},
            n7=combine(a=["5", 0]),
            n3=sampler(seed=["7", 0]),
            n6={"class_type": "PrimitiveString", "inputs": {"value": "wired"}},
            n9=save(["3", 0], ["6", 0]),
        ),
    ],
    ids=["no lists", "one task", "no lists through combine values"],
)
def test_a_local_run_keeps_comfyuis_names_when_the_job_runs_one_task(prompt):
    assert tasks.name_local_outputs(prompt) is None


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
    assert len(job_tasks(plan)) == 3
    assert plan.warnings == []
    named = tasks.name_local_outputs(prompt)
    assert named is not None
    assert prefixes(named, "9") == ["Varied_seed-1", "Varied_seed-2", "Varied_seed-3"]
    # Saved once, locally as on the farm, with its own name.
    assert named["10"]["inputs"]["filename_prefix"] == "Still"
