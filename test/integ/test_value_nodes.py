# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
"""
Varies workflow values with this extension's value nodes and core Load Image (from Folder), runs
each workflow locally with Run, submits it, and executes the captured bundle with OpenJD: the farm
must render exactly what the local Run rendered, split into tasks, with the same output file names.

The workflows use the test node pack's DeadlineTestValueSampler, whose fields are named like
KSampler's seed and cfg and CLIP Text Encode's text. The color of its image is derived from its
values, so each image, locally and on the worker, shows which values made it. The folder case
writes its own images into ComfyUI's input folder: solid-color PNGs, and a JPEG with an EXIF
rotation, whose worker output must have the local Run's pixels.

The worker's ComfyUI is a copy of the checkout without custom nodes, and the bundle attaches only
the test node pack, so a task can only run if the task script replaced every value node with the
task's values.
"""

from __future__ import annotations

import json
import os
import re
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


def int_range(start: int, end: int, step: int = 1) -> Node:
    return Node("DeadlineIntValues", {"mode": "Range", "start": start, "end": end, "step": step})


def int_list(values: str) -> Node:
    return Node("DeadlineIntValues", {"mode": "List", "values": values})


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

    @property
    def test_pack(self) -> bool:
        """Whether the workflow uses the test node pack, and so its mock model."""
        return any(node.type.startswith("DeadlineTest") for node in self.nodes.values())


SEEDS = [1, 2, 3, 4]
# Int Values, List: comma-separated, with a seed only 64 bits hold, as KSampler's can.
BIG_SEEDS = [1, 2, 2**64 - 1]
# Float Values' Range 5.0 to 6.0 in steps of 0.5, each shown with a decimal.
HALVES = [5.0, 5.5, 6.0]

CASES = [
    # Combine Values: every combination, with the first input changing slowest. Each list is
    # named by the field it connects to, through Combine Values. The seeds are an Int Values list
    # with a 64-bit seed, and the cfg values a Float Values range, worked out without
    # floating-point drift.
    Case(
        "combine",
        *sampler_graph(
            "Combine",
            {
                "seeds": int_list(", ".join(str(seed) for seed in BIG_SEEDS)),
                "cfgs": float_range(5.0, 6.0, 0.5),
                "combine": Node("DeadlineCombineValues"),
            },
            [
                ("seeds", 0, "combine", "a"),
                ("cfgs", 0, "combine", "b"),
                ("combine", "a", "sampler", "seed"),
                ("combine", "b", "sampler", "cfg"),
            ],
        ),
        tasks=[{"seed": str(seed), "cfg": number(cfg)} for seed in BIG_SEEDS for cfg in HALVES],
        images=[
            (png("Combine", f"seed-{seed}", f"cfg-{number(cfg)}"), value_color(seed, cfg, TEXT))
            for seed in BIG_SEEDS
            for cfg in HALVES
        ],
    ),
    # Lists that meet indirectly: the prompts reach the sampler through a text encoder, as
    # CLIP Text Encode's conditioning reaches KSampler's positive, and meet the seeds there.
    # ComfyUI pairs them in order, the 3 prompts repeating the last for the 4th seed, and the
    # panel warns that they're matched one to one.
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
]


# The one warning a job gets when its lists meet outside Combine Values. It doesn't stop Submit.
PAIRING_WARNING = (
    "Your lists are matched one to one (first with first, second with second), not in every "
    "combination. To run every combination, connect them through a Combine Values custom node."
)
# The popover's line that counts the plan's other warnings, which it doesn't show.
WARNING_COUNT = re.compile(r"^[0-9]+ warnings? in Additional settings\.$")

# The panel's drawers, unchanged by the value nodes: there's no Tasks section.
DRAWERS = ["Job Properties", "Job submission settings", "Advanced settings"]
INNER_DRAWERS = ["Attachments", "Timeouts", "Host requirements"]


def check_panel(panel: Locator, case: Case) -> None:
    """
    The panel once it has read the workflow: the same drawers as for a workflow without lists,
    with no Tasks section, and under Job name the pairing warning in full, only when lists meet
    outside Combine Values, with Submit on.
    """
    titles = "details.dl-section > summary .dl-grow"
    expect(panel.locator(titles)).to_have_text([*DRAWERS, *INNER_DRAWERS])
    expect(panel.get_by_text("Tasks", exact=True)).to_have_count(0)
    expect(panel.get_by_role("button", name="Submit to Deadline Cloud")).to_be_enabled()
    status = panel.locator(".dl-status")
    expect(status.get_by_label("Job name")).to_be_visible()
    expect(status.get_by_text(PAIRING_WARNING, exact=True)).to_have_count(int(case.paired))


def quick_submit(page: Page, comfy: ComfyUI, case: Case) -> Submission:
    """
    Submits from the quick submit popover, whose confirmation names the job ID it created. The
    side panel and the popover show the pairing warning in full first, and Submit stays on.
    """
    job_name = f"Values {case.id}"
    check_panel(open_panel(page), case)
    popover = open_popover(page)
    popover.get_by_label("Job name").fill(job_name)
    button = popover.get_by_role("button", name="Submit", exact=True)
    expect(button).to_be_enabled()
    expect(popover.get_by_text(PAIRING_WARNING, exact=True)).to_have_count(int(case.paired))
    # The count line counts only the other warnings, and there are none.
    expect(popover.get_by_text(WARNING_COUNT)).to_have_count(0)
    button.click()
    row = popover.locator(".dl-pop-status [data-role='submitted']")
    expect(row).to_contain_text("Submitted job-")
    submission = find_submission(comfy.submitted, job_name)
    expect(row).to_have_text(f"Submitted {submission.job_id}")
    return submission


def check_values_on_the_farm(page: Page, comfy: ComfyUI, work: Path, case: Case) -> Submission:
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

    submission = quick_submit(page, comfy, case)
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


# What the panel and quick submit say about a job over Deadline Cloud's limits.
OVER_THE_LIMITS = (
    "This job is over Deadline Cloud's limits: at most 10,000 tasks and 16 lists, and 1,024 "
    "values in a list. Use fewer values or lists."
)


def test_a_job_over_the_limits_isnt_submitted(page: Page, comfy: ComfyUI) -> None:
    """10,001 seeds would be 10,001 tasks, over the 10,000 a job runs: quick submit and the panel
    say so, with Submit off, and nothing is submitted."""
    build_graph(
        page,
        *sampler_graph(
            "TooMany", {"seeds": int_range(1, 10_001)}, [("seeds", 0, "sampler", "seed")]
        ),
    )
    refuse_to_submit(page, comfy, "Values over the limits", OVER_THE_LIMITS)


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
    # A node says what's wrong with its values, and Combine Values can't count them.
    set_widget(page, ids["seeds"], "values", "42, 7, 42")
    assert node_preview(page, ids["seeds"]) == "'42' is repeated"
    assert node_preview(page, ids["combine"]) == "? × 3 combinations"
