# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
"""Execute a synthetic image graph, submit it, and replay the captured OpenJD bundle.

The generated mock checkpoint only describes an RGB color. Our test-only loader
and sampler read it and emit an image through ComfyUI's normal SaveImage node.
Deadline Cloud submission is captured by the fake bridge. The actual generated template runs
locally through OpenJD and comfy-cli, and its output must match the reference; no remote job runs.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import yaml
from bundle_checks import check_parameters, check_template, find_submission
from conftest import (
    MOCK_MODEL_BYTES,
    MOCK_MODEL_NAME,
    TEST_NODE_PACK,
    WORKFLOWS,
    ComfyUI,
    load_workflow,
    open_popover,
)
from local_job import run_captured_job
from PIL import Image
from playwright.sync_api import Page, expect

JOB_NAME = "Mock image workflow test"


def execute_workflow(page: Page) -> dict[str, Any]:
    """Queue the browser's graph on real ComfyUI and wait for success or failure."""
    queued = page.evaluate("""async () => {
            const {output} = await window.app.graphToPrompt();
            const response = await fetch("/prompt", {
                method: "POST",
                headers: {"Content-Type": "application/json"},
                body: JSON.stringify({prompt: output})
            });
            if (!response.ok) throw new Error(await response.text());
            return await response.json();
        }""")
    assert queued.get("prompt_id"), queued
    history = page.wait_for_function(
        """async promptId => {
            const response = await fetch(`/history/${promptId}`);
            if (!response.ok) throw new Error(await response.text());
            return (await response.json())[promptId] || false;
        }""",
        arg=queued["prompt_id"],
        polling=100,
        timeout=30_000,
    ).json_value()
    assert history["status"]["completed"], history
    assert history["status"]["status_str"] == "success", history
    return history


def test_mock_workflow_executes_and_attaches_model_and_nodes(
    page: Page, comfy: ComfyUI, tmp_path: Path
) -> None:
    load_workflow(page, WORKFLOWS / "mock_image_workflow_ui.json")
    page.wait_for_function(
        """() => window.app.graph.getNodeById(1)?.type === "DeadlineTestModelLoader"
            && window.app.graph.getNodeById(3)?.type === "SaveImage" """
    )
    history = execute_workflow(page)
    images = history["outputs"]["3"]["images"]
    assert len(images) == 1, images
    image = images[0]
    assert image["type"] == "output"
    saved = comfy.base_directory / "output" / image["subfolder"] / image["filename"]
    assert saved.is_file()

    # Decode the saved PNG through ComfyUI's /view route and the browser's image
    # decoder. Verify every pixel, independently of our sampler implementation.
    decoded = page.evaluate(
        """async image => {
            const response = await fetch(`/view?${new URLSearchParams(image)}`);
            if (!response.ok) throw new Error(await response.text());
            const bitmap = await createImageBitmap(await response.blob());
            const canvas = new OffscreenCanvas(bitmap.width, bitmap.height);
            const context = canvas.getContext("2d");
            context.drawImage(bitmap, 0, 0);
            const {data} = context.getImageData(0, 0, bitmap.width, bitmap.height);
            const colors = new Set();
            for (let offset = 0; offset < data.length; offset += 4) {
                colors.add(Array.from(data.slice(offset, offset + 4)).join(","));
            }
            return {width: bitmap.width, height: bitmap.height, colors: [...colors]};
        }""",
        image,
    )
    assert decoded == {"width": 64, "height": 64, "colors": ["17,34,51,255"]}

    popover = open_popover(page)
    popover.get_by_label("Job name").fill(JOB_NAME)
    popover.get_by_role("button", name="Submit", exact=True).click()
    row = popover.locator(".dl-pop-status [data-role='submitted']")
    expect(row).to_contain_text(f"Submitted {JOB_NAME} as job-")
    submission = find_submission(comfy.submitted, JOB_NAME)
    expect(row).to_have_text(f"Submitted {JOB_NAME} as {submission.job_id}")
    template = check_template(submission)
    check_parameters(
        submission,
        template,
        {
            "InputDir": str(comfy.base_directory / "input"),
            "OutputDir": str(comfy.base_directory / "output"),
            "ModelDirectory": str(Path(submission.request["bundleDir"]) / "local_models"),
            "CustomNodesDirectory": str(Path(submission.request["bundleDir"]) / "local_nodes"),
        },
    )
    workflow = json.loads(
        submission.local(submission.parameters["WorkflowFile"]).read_text(encoding="utf-8")
    )
    assert workflow["1"]["class_type"] == "DeadlineTestModelLoader"
    assert workflow["1"]["inputs"]["ckpt_name"] == MOCK_MODEL_NAME
    assert workflow["2"]["class_type"] == "DeadlineTestSampler"
    assert workflow["2"]["inputs"]["model"] == ["1", 0]
    assert workflow["3"]["class_type"] == "SaveImage"
    assert workflow["3"]["inputs"]["images"] == ["2", 0]

    model = Path(submission.parameters["ModelDirectory"]) / "checkpoints" / MOCK_MODEL_NAME
    assert submission.local(str(model)).read_bytes() == MOCK_MODEL_BYTES
    pack = Path(submission.parameters["CustomNodesDirectory"]) / TEST_NODE_PACK.name
    assert (
        submission.local(str(pack / "__init__.py")).read_bytes()
        == (TEST_NODE_PACK / "__init__.py").read_bytes()
    )
    references = yaml.safe_load(
        (submission.bundle / "asset_references.yaml").read_text(encoding="utf-8")
    )
    assert references == {
        "assetReferences": {
            "inputs": {"filenames": [str(model)], "directories": [str(pack)]},
            "outputs": {"directories": []},
            "referencedPaths": [],
        }
    }

    # Replay the captured UI submission through its real OpenJD environment and RunWorkflow
    # task, then compare decoded pixels with the independently checked local reference.
    output = run_captured_job(submission, comfy, tmp_path / "worker")
    rendered = list(output.rglob("*.png"))
    assert len(rendered) == 1, rendered
    with Image.open(saved) as reference, Image.open(rendered[0]) as worker:
        assert worker.format == reference.format == "PNG"
        assert worker.size == reference.size == (64, 64)
        assert worker.mode == reference.mode == "RGB"
        assert worker.tobytes() == reference.tobytes()
