# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
"""
Varies workflow values with this extension's value nodes, runs each workflow locally with Run,
submits it, and executes the captured bundle with OpenJD: the farm must render exactly what the
local Run rendered, split into tasks, with the same output file names. See task_checks for how.

The bundle attaches only the test node pack, not this extension, so a task can only run if the
task script replaced every value node with the task's values.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from conftest import ComfyUI, open_panel, open_popover
from graphs import Node, build_graph, node_layout, node_preview, set_widget
from image_checks import value_color
from playwright.sync_api import Page, expect
from task_checks import CFG, Case, check_tasks_on_the_farm, png, sampler_graph

# The prompts of the approved mock's Text Values: three lines, each with commas.
PROMPTS = [
    "a red sports car, studio lighting, 35mm photo",
    "a red sports car, rainy street at night, neon reflections",
    "a red sports car, desert road, golden hour, wide shot",
]


def int_range(start: int, end: int, step: int = 1) -> Node:
    return Node("DeadlineIntValues", {"mode": "Range", "start": start, "end": end, "step": step})


def float_list(values: str) -> Node:
    return Node("DeadlineFloatValues", {"mode": "List", "values": values})


def text_values(lines: list[str]) -> Node:
    return Node("DeadlineTextValues", {"values": "\n".join(lines)})


SEEDS = [1, 2, 3, 4]

CASES = [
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


@pytest.mark.parametrize("case", CASES, ids=lambda case: case.id)
def test_values_run_as_tasks_named_like_a_local_run(
    page: Page, comfy: ComfyUI, tmp_path: Path, case: Case
) -> None:
    check_tasks_on_the_farm(page, comfy, tmp_path / "worker", case)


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
}


def test_value_nodes_show_what_they_make(page: Page, comfy: ComfyUI) -> None:
    """The nodes are in the Deadline Cloud category, each output a ComfyUI list. Each shows a
    preview line, updated as it's edited, and only its mode's widgets."""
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
        },
        [],
    )
    assert node_preview(page, ids["seeds"]) == "4 values: 1, 2, 3, 4"
    assert node_preview(page, ids["cfgs"]) == "3 values: 5.0, 6.5, 8.0"
    assert node_preview(page, ids["prompts"]) == "3 values: lines 1–3"
    # Each mode shows only its own widgets.
    assert node_layout(page, ids["seeds"])["hidden"] == ["values"]
    assert sorted(node_layout(page, ids["cfgs"])["hidden"]) == ["end", "start", "step"]
    # The previews follow the widgets as they're edited.
    set_widget(page, ids["seeds"], "end", 6)
    assert node_preview(page, ids["seeds"]) == "6 values: 1, 2, 3, 4, 5, 6"
    set_widget(page, ids["seeds"], "mode", "List")
    set_widget(page, ids["seeds"], "values", "42, 1234, 9001")
    assert sorted(node_layout(page, ids["seeds"])["hidden"]) == ["end", "start", "step"]
    assert node_preview(page, ids["seeds"]) == "3 values: 42, 1234, 9001"
    # A node says what's wrong with its values.
    set_widget(page, ids["seeds"], "values", "42, 7, 42")
    assert node_preview(page, ids["seeds"]) == "'42' is repeated"
