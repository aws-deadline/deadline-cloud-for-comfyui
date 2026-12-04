# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
"""
Varies workflow values with this extension's value nodes, core Create List and core Load Image
(from Folder), runs each workflow locally with Run, submits it, and executes the captured bundle
with OpenJD: the farm must render exactly what the local Run rendered, split into tasks, with the
same output file names.

The workflows use the test node pack's DeadlineTestValueSampler, whose fields are named like
KSampler's seed and cfg and CLIP Text Encode's text. The color of its image is derived from its
values, so each image, locally and on the worker, shows which values made it. The folder cases
write their own images into ComfyUI's input folder: solid-color PNGs, and a JPEG with an EXIF
rotation, whose worker output must have the local Run's pixels.

The worker's ComfyUI is a copy of the checkout without custom nodes, and the bundle attaches only
the test node pack, so a task can only run if the task script replaced every value node with the
task's values.
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import pytest
import yaml
from bundle_checks import (
    Submission,
    check_asset_references,
    check_parameters,
    expected_parameters,
    find_submission,
    task_parameters,
)
from conftest import (
    MOCK_MODEL_NAME,
    TEST_NODE_PACK,
    ComfyUI,
    open_comfyui,
    open_panel,
    open_popover,
)
from graphs import (
    Link,
    Node,
    build_graph,
    node_layout,
    node_preview,
    output_names,
    run_locally,
    saved_images,
    set_widget,
)
from image_checks import (
    check_png_against_golden,
    check_png_color,
    value_color,
    write_exif_rotated_jpeg,
    write_solid_png,
)
from local_job import run_captured_job
from playwright.sync_api import Locator, Page, expect

Color = tuple[int, int, int]

# The value sampler's fields that a workflow doesn't vary. The seed doesn't change after a Run,
# so the job gets the seed the local Run used.
SEED, CFG, TEXT = 0, 8.0, ""
# ComfyUI numbers each Save node's files from 1 for a prefix it hasn't saved before.
FIRST = "_00001_.png"

# The prompts of the approved mock's Text Values: three lines, each with commas.
PROMPTS = [
    "a red sports car, studio lighting, 35mm photo",
    "a red sports car, rainy street at night, neon reflections",
    "a red sports car, desert road, golden hour, wide shot",
]


def int_range(start: int, end: int, step: int = 1, title: str | None = None) -> Node:
    return Node(
        "DeadlineIntValues", {"mode": "Range", "start": start, "end": end, "step": step}, title
    )


def int_list(values: str, title: str | None = None) -> Node:
    return Node("DeadlineIntValues", {"mode": "List", "values": values}, title)


def float_range(start: float, end: float, step: float) -> Node:
    return Node("DeadlineFloatValues", {"mode": "Range", "start": start, "end": end, "step": step})


def float_list(values: str) -> Node:
    return Node("DeadlineFloatValues", {"mode": "List", "values": values})


def text_values(lines: list[str]) -> Node:
    return Node("DeadlineTextValues", {"values": "\n".join(lines)})


def sampler(**fields: object) -> Node:
    widgets = {"seed": SEED, "control_after_generate": "fixed", "cfg": CFG, "text": TEXT}
    return Node("DeadlineTestValueSampler", {**widgets, **fields})


def sampler_graph(
    prefix: str, sources: dict[str, Node], links: list[Link]
) -> tuple[dict[str, Node], list[Link]]:
    """The mock model loader, the value sampler and a Save Image with prefix, with sources
    connected to the sampler's fields by links."""
    nodes = {
        "loader": Node("DeadlineTestModelLoader", {"ckpt_name": MOCK_MODEL_NAME}),
        "sampler": sampler(),
        **sources,
        "save": Node("SaveImage", {"filename_prefix": prefix}),
    }
    return nodes, [("loader", 0, "sampler", "model"), ("sampler", 0, "save", "images"), *links]


def number(value: float) -> str:
    """A float as file names and Deadline Cloud monitor show it: with at least one decimal."""
    return repr(float(value))


def png(prefix: str, *values: str) -> str:
    """The first file a Save node writes for a prefix with each task's values added."""
    return "_".join([prefix, *values]) + FIRST


@dataclass
class Case:
    """A workflow of the value sampler, and what a local Run and the job must make of it."""

    id: str
    nodes: dict[str, Node]
    links: list[Link]
    # Each task's values, as its task parameters hold them and Deadline Cloud monitor shows
    # them, in the order the job's tasks are made.
    tasks: list[dict[str, str]]
    # Each image the workflow saves, as its path in the output folder and its color, in the
    # order a local Run saves them. An image without a color, such as a JPEG's, must have the
    # local Run's pixels.
    images: list[tuple[str, Color | None]]
    # The files the workflow loads from ComfyUI's input folder, relative to it.
    inputs: list[str] = field(default_factory=list)
    # Whether lists meet outside Combine Values, so the panel and quick submit warn that they
    # run one to one.
    paired: bool = False
    # Another warning the panel must show, such as why the job runs as one task.
    warning: str | None = None

    @property
    def test_pack(self) -> bool:
        """Whether the workflow uses the test node pack, and so its mock model."""
        return any(node.type.startswith("DeadlineTest") for node in self.nodes.values())


SEEDS = [1, 2, 3, 4]
BIG_SEEDS = [42, 1234, 2**64 - 1]
# Float Values' Range 5.0 to 6.0 in steps of 0.5, each shown with a decimal.
HALVES = [5.0, 5.5, 6.0]

CASES = [
    # Int Values, List: comma-separated, with a seed only 64 bits hold, as KSampler's can.
    Case(
        "int-list",
        *sampler_graph(
            "IntList",
            {"seeds": int_list(", ".join(str(seed) for seed in BIG_SEEDS))},
            [("seeds", 0, "sampler", "seed")],
        ),
        tasks=[{"seed": str(seed)} for seed in BIG_SEEDS],
        images=[
            (png("IntList", f"seed-{seed}"), value_color(seed, CFG, TEXT)) for seed in BIG_SEEDS
        ],
    ),
    # Two lists without Combine Values: ComfyUI pairs them in order, and the shorter list
    # repeats its last value.
    Case(
        "pairing",
        *sampler_graph(
            "Pairing",
            {"seeds": int_range(1, 4), "cfgs": float_list("5, 6.5, 8")},
            [("seeds", 0, "sampler", "seed"), ("cfgs", 0, "sampler", "cfg")],
        ),
        paired=True,
        tasks=[
            {"seed": str(seed), "cfg": number(cfg)}
            for seed, cfg in zip(SEEDS, [5.0, 6.5, 8.0, 8.0])
        ],
        images=[
            (png("Pairing", f"seed-{seed}", f"cfg-{number(cfg)}"), value_color(seed, cfg, TEXT))
            for seed, cfg in zip(SEEDS, [5.0, 6.5, 8.0, 8.0])
        ],
    ),
    # Combine Values: every combination, with the first input changing slowest. The Int Values
    # node is renamed, so its title names its task parameter and files, and the cfg values are a
    # Float Values range, worked out without floating-point drift.
    Case(
        "combine",
        *sampler_graph(
            "Combine",
            {
                "variants": int_range(1, 3, title="variant"),
                "cfgs": float_range(5.0, 6.0, 0.5),
                "combine": Node("DeadlineCombineValues"),
            },
            [
                ("variants", 0, "combine", "a"),
                ("cfgs", 0, "combine", "b"),
                ("combine", "a", "sampler", "seed"),
                ("combine", "b", "sampler", "cfg"),
            ],
        ),
        tasks=[{"variant": str(seed), "cfg": number(cfg)} for seed in (1, 2, 3) for cfg in HALVES],
        images=[
            (
                png("Combine", f"variant-{seed}", f"cfg-{number(cfg)}"),
                value_color(seed, cfg, TEXT),
            )
            for seed in (1, 2, 3)
            for cfg in HALVES
        ],
    ),
    # Lists that meet indirectly: the prompts reach the sampler through a text encoder, as
    # CLIP Text Encode's conditioning reaches KSampler's positive, and meet the seeds there.
    # ComfyUI pairs them in order, the 3 prompts repeating the last for the 4th seed.
    Case(
        "indirect",
        *sampler_graph(
            "Indirect",
            {
                "seeds": int_range(1, 4),
                "prompts": text_values(PROMPTS),
                "encode": Node("DeadlineTestTextEncode"),
            },
            [
                ("seeds", 0, "sampler", "seed"),
                ("prompts", 0, "encode", "text"),
                ("encode", 0, "sampler", "positive"),
            ],
        ),
        paired=True,
        tasks=[{"seed": str(seed), "text": str(line)} for seed, line in zip(SEEDS, [1, 2, 3, 3])],
        images=[
            (
                png("Indirect", f"seed-{seed}", f"text-{line}"),
                value_color(seed, CFG, PROMPTS[line - 1]),
            )
            for seed, line in zip(SEEDS, [1, 2, 3, 3])
        ],
    ),
    # The same lists through Combine Values: every combination, the prompts changing slowest.
    Case(
        "indirect-combine",
        *sampler_graph(
            "IndirectCombine",
            {
                "prompts": text_values(PROMPTS),
                "seeds": int_range(1, 4),
                "combine": Node("DeadlineCombineValues"),
                "encode": Node("DeadlineTestTextEncode"),
            },
            [
                ("prompts", 0, "combine", "a"),
                ("seeds", 0, "combine", "b"),
                ("combine", "a", "encode", "text"),
                ("encode", 0, "sampler", "positive"),
                ("combine", "b", "sampler", "seed"),
            ],
        ),
        tasks=[{"text": str(line), "seed": str(seed)} for line in (1, 2, 3) for seed in SEEDS],
        images=[
            (
                png("IndirectCombine", f"text-{line}", f"seed-{seed}"),
                value_color(seed, CFG, PROMPTS[line - 1]),
            )
            for line in (1, 2, 3)
            for seed in SEEDS
        ],
    ),
    # Core Create List: one task per item, like the value nodes.
    Case(
        "create-list",
        *sampler_graph(
            "CreateList",
            {
                **{
                    f"prompt{index}": Node("PrimitiveString", {"value": prompt})
                    for index, prompt in enumerate(PROMPTS)
                },
                "list": Node("CreateList"),
            },
            [
                *[
                    (f"prompt{index}", 0, "list", f"inputs.input{index}")
                    for index in range(len(PROMPTS))
                ],
                ("list", 0, "sampler", "text"),
            ],
        ),
        tasks=[{"text": str(item)} for item in range(1, len(PROMPTS) + 1)],
        images=[
            (png("CreateList", f"text-{item}"), value_color(SEED, CFG, prompt))
            for item, prompt in enumerate(PROMPTS, start=1)
        ],
    ),
]


# The one warning a job gets when its lists meet outside Combine Values. It doesn't stop Submit.
PAIRING_WARNING = (
    "Your lists are matched one to one (first with first, second with second), not in every "
    "combination. To run every combination, connect them through a Combine Values custom node."
)


def check_panel_warnings(panel: Locator, case: Case) -> None:
    """The panel's warnings under Job name, once it has read the workflow: the pairing warning
    only when lists meet outside Combine Values, and the case's other warning, with Submit on."""
    expect(panel.get_by_role("button", name="Submit to Deadline Cloud")).to_be_enabled()
    status = panel.locator(".dl-status")
    expect(status.get_by_label("Job name")).to_be_visible()
    expect(status.get_by_text(PAIRING_WARNING, exact=True)).to_have_count(int(case.paired))
    if case.warning:
        expect(status.locator(".dl-warn-box", has_text=case.warning)).to_be_visible()


def quick_submit(page: Page, comfy: ComfyUI, case: Case) -> Submission:
    """Submits from the quick submit popover, whose confirmation adds the job's task count.
    The side panel and the popover show the pairing warning in full first, and Submit stays on.
    """
    job_name, tasks = f"Values {case.id}", len(case.tasks)
    check_panel_warnings(open_panel(page), case)
    popover = open_popover(page)
    popover.get_by_label("Job name").fill(job_name)
    button = popover.get_by_role("button", name="Submit", exact=True)
    expect(button).to_be_enabled()
    expect(popover.get_by_text(PAIRING_WARNING, exact=True)).to_have_count(int(case.paired))
    if case.paired and not case.warning:
        # The count line counts only the other warnings, and there are none.
        expect(popover.get_by_text("This job has")).to_have_count(0)
    button.click()
    row = popover.locator(".dl-pop-status [data-role='submitted']")
    expect(row).to_contain_text(f"Submitted {job_name} as job-")
    submission = find_submission(comfy.submitted, job_name)
    expect(row).to_have_text(f"Submitted {job_name} as {submission.job_id} · {task_count(tasks)}")
    return submission


def task_count(tasks: int) -> str:
    return "1 task" if tasks == 1 else f"{tasks:,} tasks"


# The panel's drawers, unchanged by the value nodes: there's no Tasks section.
DRAWERS = ["Job Properties", "Job submission settings", "Advanced settings"]
INNER_DRAWERS = ["Attachments", "Timeouts", "Host requirements"]


def panel_submit(page: Page, comfy: ComfyUI, case: Case) -> Submission:
    """Submits from the panel, which has the same drawers as for a workflow without lists."""
    job_name = f"Values {case.id}"
    panel = open_panel(page)
    titles = "details.dl-section > summary .dl-grow"
    expect(panel.locator(titles)).to_have_text([*DRAWERS, *INNER_DRAWERS])
    expect(panel.get_by_text("Tasks", exact=True)).to_have_count(0)
    check_panel_warnings(panel, case)
    panel.get_by_label("Job name").fill(job_name)
    panel.get_by_role("button", name="Submit to Deadline Cloud").click()
    toast = page.get_by_test_id("toast").get_by_text(f"Submitted {job_name} as job-")
    expect(toast).to_be_visible()
    submission = find_submission(comfy.submitted, job_name)
    expect(toast).to_contain_text(submission.job_id)
    return submission


Submit = Callable[[Page, ComfyUI, Case], Submission]


def check_values_on_the_farm(
    page: Page,
    comfy: ComfyUI,
    work: Path,
    case: Case,
    submit: Submit = quick_submit,
) -> Submission:
    """
    Builds the case's workflow, runs it locally with Run and checks every image it saves, then
    submits it, checks the job's tasks, executes its bundle with OpenJD, and checks that the
    worker saved the same files, with the same images.
    """
    ids = build_graph(page, case.nodes, case.links)
    history = run_locally(page)
    output = comfy.base_directory / "output"
    local = [
        path
        for key, node in case.nodes.items()
        if node.type == "SaveImage"
        for path in saved_images(history, comfy, ids[key])
    ]
    names = [name for name, _ in case.images]
    assert output_names(output, local) == names, "A local Run's files aren't the expected ones."
    for path, (_, color) in zip(local, case.images):
        if color is not None:
            check_png_color(path, color)
    local_images = dict(zip(names, local))

    submission = submit(page, comfy, case)
    template = yaml.safe_load((submission.bundle / "template.yaml").read_text(encoding="utf-8"))
    check_parameters(submission, template, expected_parameters(submission, comfy, case.test_pack))
    # Only the test node pack is attached, not this extension: workers don't need its nodes.
    inputs = [comfy.base_directory / "input" / name for name in case.inputs]
    check_asset_references(submission, inputs, case.test_pack)
    assert task_parameters(submission, template) == case.tasks

    worker_output = run_captured_job(submission, comfy, work, tasks=len(case.tasks))
    log = (work / "openjd.log").read_text(encoding="utf-8")
    if case.test_pack:
        assert f"Attached custom nodes: '{TEST_NODE_PACK.name}'" in log, log[-4000:]
    else:
        assert "Attached custom nodes" not in log, log[-4000:]
    rendered = sorted(path for path in worker_output.rglob("*") if path.is_file())
    assert sorted(output_names(worker_output, rendered)) == sorted(
        names
    ), "The worker's files aren't the local Run's."
    colors = dict(case.images)
    for path in rendered:
        name = path.relative_to(worker_output).as_posix()
        color = colors[name]
        if color is None:
            check_png_against_golden(path, local_images[name])
        else:
            check_png_color(path, color)
    return submission


@pytest.mark.parametrize("case", CASES, ids=lambda case: case.id)
def test_values_run_as_tasks_named_like_a_local_run(
    page: Page, comfy: ComfyUI, tmp_path: Path, case: Case
) -> None:
    check_values_on_the_farm(page, comfy, tmp_path / "worker", case)


def test_the_panel_submits_lists_without_a_tasks_section_and_warns_of_paired_lists(
    page: Page, comfy: ComfyUI
) -> None:
    """The panel is unchanged: the artist sets values only on the nodes. Lists that meet outside
    Combine Values, here of the same length, get one warning, in full under Job name in the side
    panel and in the quick submit popover, which doesn't turn Submit off."""
    nodes, links = sampler_graph(
        "Panel",
        {"seeds": int_range(1, 3), "cfgs": float_range(5.0, 6.0, 0.5)},
        [("seeds", 0, "sampler", "seed"), ("cfgs", 0, "sampler", "cfg")],
    )
    build_graph(page, nodes, links)
    case = Case(
        "panel",
        nodes,
        links,
        tasks=[{"seed": str(seed), "cfg": number(cfg)} for seed, cfg in zip((1, 2, 3), HALVES)],
        images=[],
        paired=True,
    )
    popover = open_popover(page)
    expect(popover.get_by_role("button", name="Submit", exact=True)).to_be_enabled()
    expect(popover.get_by_text(PAIRING_WARNING, exact=True)).to_be_visible()
    # The count line counts only the other warnings, and there are none.
    expect(popover.get_by_text("This job has")).to_have_count(0)
    page.keyboard.press("Escape")
    expect(popover).to_be_hidden()
    submission = panel_submit(page, comfy, case)
    template = yaml.safe_load((submission.bundle / "template.yaml").read_text(encoding="utf-8"))
    check_parameters(submission, template, expected_parameters(submission, comfy))
    assert task_parameters(submission, template) == case.tasks


# Solid-color product images, as in the approved mock, by file name.
PRODUCTS = {
    "bag.png": (180, 40, 40),
    "hat.png": (40, 180, 40),
    "shoe.png": (200, 200, 30),
}


def test_folder_images_run_one_task_per_image_as_a_local_run_loads_them(
    page: Page, comfy: ComfyUI, tmp_path: Path
) -> None:
    """Load Image (from Folder) runs one task per image, in the order ComfyUI loads them, each
    file named after its image. A JPEG whose EXIF orientation says to turn it, as a phone's
    portrait photo does, comes out as the local Run loaded it: Load Image (from Folder) doesn't
    apply the rotation, where core Load Image would."""
    folder = comfy.base_directory / "input" / "products"
    for name, color in PRODUCTS.items():
        write_solid_png(folder / name, color)
    write_exif_rotated_jpeg(folder / "portrait.jpg")
    colors: dict[str, Color | None] = {**PRODUCTS, "portrait.jpg": None}
    # ComfyUI loads a folder's images in the order the file system lists them, which needn't
    # be by name.
    order = [name for name in os.listdir(folder) if name in colors]
    case = Case(
        "folder",
        # As in the approved mock: Upscale Image By's image field, which names the list, here at
        # the same size, so each image's pixels are saved as they are.
        {
            "folder": Node("LoadImageDataSetFromFolder", {"folder": "products"}),
            "scale": Node("ImageScaleBy", {"upscale_method": "nearest-exact", "scale_by": 1.0}),
            "save": Node("SaveImage", {"filename_prefix": "Folder"}),
        },
        [("folder", 0, "scale", "image"), ("scale", 0, "save", "images")],
        tasks=[{"image": Path(name).stem} for name in order],
        images=[(png("Folder", f"image-{Path(name).stem}"), colors[name]) for name in order],
        inputs=[f"products/{name}" for name in sorted(colors)],
    )
    check_values_on_the_farm(page, comfy, tmp_path / "worker", case)


def test_a_save_node_no_list_reaches_saves_once_in_the_first_task(
    page: Page, comfy: ComfyUI, tmp_path: Path
) -> None:
    """The job still runs a task per value, and, as a local Run saves the unvaried branch once,
    only the job's first task saves it."""
    case = Case(
        "unvaried",
        {
            "loader": Node("DeadlineTestModelLoader", {"ckpt_name": MOCK_MODEL_NAME}),
            "sampler": sampler(),
            "seeds": int_range(1, 3),
            "save": Node("SaveImage", {"filename_prefix": "Varied"}),
            "still": sampler(seed=7),
            "saveStill": Node("SaveImage", {"filename_prefix": "Still"}),
        },
        [
            ("loader", 0, "sampler", "model"),
            ("seeds", 0, "sampler", "seed"),
            ("sampler", 0, "save", "images"),
            ("loader", 0, "still", "model"),
            ("still", 0, "saveStill", "images"),
        ],
        tasks=[{"seed": str(seed)} for seed in (1, 2, 3)],
        images=[
            *[(png("Varied", f"seed-{seed}"), value_color(seed, CFG, TEXT)) for seed in (1, 2, 3)],
            ("Still_00001_.png", value_color(7, CFG, TEXT)),
        ],
    )
    check_values_on_the_farm(page, comfy, tmp_path / "worker", case)


def test_workflows_that_cant_split_run_as_one_task_named_like_a_local_run(
    page: Page, comfy: ComfyUI, tmp_path: Path
) -> None:
    """
    Lists in branches that never meet can't be split into tasks that match a local Run, and
    seeds 1, 2, 1 would make two tasks that save files with the same names. Each job runs its
    lists in one task, with a panel warning, and the files keep ComfyUI's own names, locally and
    on the worker, where the value nodes are core Create Lists.
    """
    branches = Case(
        "branches",
        {
            "loader": Node("DeadlineTestModelLoader", {"ckpt_name": MOCK_MODEL_NAME}),
            "samplerA": sampler(),
            "seeds": int_list("1, 2"),
            "saveA": Node("SaveImage", {"filename_prefix": "BranchA"}),
            "samplerB": sampler(),
            "prompts": text_values(PROMPTS),
            "saveB": Node("SaveImage", {"filename_prefix": "BranchB"}),
        },
        [
            ("loader", 0, "samplerA", "model"),
            ("seeds", 0, "samplerA", "seed"),
            ("samplerA", 0, "saveA", "images"),
            ("loader", 0, "samplerB", "model"),
            ("prompts", 0, "samplerB", "text"),
            ("samplerB", 0, "saveB", "images"),
        ],
        tasks=[{}],
        warning="Deadline Cloud runs this workflow as one task",
        images=[
            *[
                (f"BranchA_{counter:05}_.png", value_color(seed, CFG, TEXT))
                for counter, seed in enumerate((1, 2), start=1)
            ],
            *[
                (f"BranchB_{counter:05}_.png", value_color(SEED, CFG, prompt))
                for counter, prompt in enumerate(PROMPTS, start=1)
            ],
        ],
    )
    check_values_on_the_farm(page, comfy, tmp_path / "branches", branches)

    open_comfyui(page, comfy)
    duplicates = Case(
        "duplicates",
        *sampler_graph(
            "Duplicates", {"seeds": int_list("1, 2, 1")}, [("seeds", 0, "sampler", "seed")]
        ),
        tasks=[{}],
        warning="two of its tasks would have the same values (seed=1)",
        images=[
            (f"Duplicates_{counter:05}_.png", value_color(seed, CFG, TEXT))
            for counter, seed in enumerate((1, 2, 1), start=1)
        ],
    )
    check_values_on_the_farm(page, comfy, tmp_path / "duplicates", duplicates)


def refuse_to_submit(page: Page, comfy: ComfyUI, job_name: str, message: str) -> None:
    """Quick submit says why the job can't be submitted, keeps Submit off, and submits nothing.
    The panel says so too."""
    popover = open_popover(page)
    popover.get_by_label("Job name").fill(job_name)
    expect(popover).to_contain_text(message)
    expect(popover.get_by_role("button", name="Submit", exact=True)).to_be_disabled()
    page.keyboard.press("Escape")
    panel = open_panel(page)
    expect(panel.locator(".dl-error")).to_contain_text(message)
    expect(panel.get_by_role("button", name="Submit to Deadline Cloud")).to_be_disabled()
    names = [
        json.loads(request.read_text(encoding="utf-8"))["settings"].get("name")
        for request in comfy.submitted.glob("*/request.json")
    ]
    assert job_name not in names


def _over_the_task_limit() -> tuple[dict[str, Node], list[Link]]:
    return sampler_graph(
        "TooMany", {"seeds": int_range(1, 10_001)}, [("seeds", 0, "sampler", "seed")]
    )


def _over_the_combination_limit() -> tuple[dict[str, Node], list[Link]]:
    return sampler_graph(
        "TooManyCombinations",
        {
            "seeds": int_range(1, 101),
            "cfgs": float_range(0.0, 9.9, 0.1),
            "combine": Node("DeadlineCombineValues"),
        },
        [
            ("seeds", 0, "combine", "a"),
            ("cfgs", 0, "combine", "b"),
            ("combine", "a", "sampler", "seed"),
            ("combine", "b", "sampler", "cfg"),
        ],
    )


def _over_the_list_limit() -> tuple[dict[str, Node], list[Link]]:
    # OpenJD allows 16 task parameters in a step.
    fields = [f"v{index:02d}" for index in range(1, 18)]
    nodes = {
        **{name: int_list("1, 2") for name in fields},
        "many": Node("DeadlineTestManyFields"),
        "save": Node("SaveImage", {"filename_prefix": "TooManyLists"}),
    }
    links: list[Link] = [(name, 0, "many", name) for name in fields]
    return nodes, [*links, ("many", 0, "save", "images")]


def _outside_a_fields_limits() -> tuple[dict[str, Node], list[Link]]:
    # A local Run passes the value through a link, which ComfyUI doesn't check, but each task
    # puts it in the field, which the worker's ComfyUI checks. The seed starts at 0.
    return sampler_graph(
        "OutOfRange", {"seeds": int_list("-5, 1")}, [("seeds", 0, "sampler", "seed")]
    )


REFUSALS = [
    (_over_the_task_limit, "10,001 tasks, over the limit of 10,000"),
    (_over_the_combination_limit, "10,100 tasks, over the limit of 10,000"),
    (_over_the_list_limit, "17 lists to run as tasks"),
    (_outside_a_fields_limits, "has -5, and the seed of"),
]


def test_jobs_over_a_limit_or_with_values_a_field_refuses_arent_submitted(
    page: Page, comfy: ComfyUI
) -> None:
    """Over 10,000 tasks, from one list or every combination; more lists than OpenJD's 16 task
    parameters per step; or a value outside its field's limits: quick submit and the panel say
    why, with Submit off, and nothing is submitted."""
    for number, (graph, message) in enumerate(REFUSALS):
        if number:
            open_comfyui(page, comfy)
        build_graph(page, *graph())
        refuse_to_submit(page, comfy, f"Values refused {number}", message)


VALUE_NODES = {
    "DeadlineIntValues": "Int Values",
    "DeadlineFloatValues": "Float Values",
    "DeadlineTextValues": "Text Values",
    "DeadlineCombineValues": "Combine Values",
}


def test_value_nodes_show_what_they_make_and_combine_values_grows_its_slots(
    page: Page, comfy: ComfyUI
) -> None:
    """The nodes are in the Deadline Cloud category, each output a ComfyUI list. Each shows a
    preview line, updated as it's edited, and only its mode's widgets, and Combine Values adds a
    slot for each list connected, with an output typed like it."""
    for class_type, name in VALUE_NODES.items():
        response = page.request.get(f"{comfy.url}/object_info/{class_type}")
        assert response.ok, response.text()
        info = response.json()[class_type]
        assert (info["display_name"], info["category"]) == (name, "Deadline Cloud")
        # Each output is a ComfyUI list, so a local Run runs every value.
        assert all(info["output_is_list"]), info
    ids = build_graph(
        page,
        {
            "seeds": int_range(1, 4),
            "cfgs": float_list("5, 6.5, 8"),
            "prompts": text_values(PROMPTS),
            "combine": Node("DeadlineCombineValues"),
        },
        [("seeds", 0, "combine", "a"), ("cfgs", 0, "combine", "b")],
    )
    assert node_preview(page, ids["seeds"]) == "4 values: 1, 2, 3, 4"
    assert node_preview(page, ids["cfgs"]) == "3 values: 5.0, 6.5, 8.0"
    assert node_preview(page, ids["prompts"]) == "3 values: lines 1–3"
    assert node_preview(page, ids["combine"]) == "4 × 3 = 12 combinations"
    # Each mode shows only its own widgets.
    assert node_layout(page, ids["seeds"])["hidden"] == ["values"]
    assert sorted(node_layout(page, ids["cfgs"])["hidden"]) == ["end", "start", "step"]
    # A new empty slot after each connected list, and an output typed like each input.
    page.wait_for_function(
        "(id) => window.app.graph.getNodeById(Number(id)).inputs.length === 3", arg=ids["combine"]
    )
    assert node_layout(page, ids["combine"]) == {
        "inputs": ["a", "b", "c"],
        "outputs": [["a", "INT"], ["b", "FLOAT"], ["c", "*"]],
        "hidden": [],
    }
    # The previews follow the widgets as they're edited.
    set_widget(page, ids["seeds"], "end", 6)
    assert node_preview(page, ids["seeds"]) == "6 values: 1, 2, 3, 4, 5, 6"
    assert node_preview(page, ids["combine"]) == "6 × 3 = 18 combinations"
    set_widget(page, ids["seeds"], "mode", "List")
    set_widget(page, ids["seeds"], "values", "42, 1234, 9001")
    assert sorted(node_layout(page, ids["seeds"])["hidden"]) == ["end", "start", "step"]
    assert node_preview(page, ids["seeds"]) == "3 values: 42, 1234, 9001"
    assert node_preview(page, ids["combine"]) == "3 × 3 = 9 combinations"
