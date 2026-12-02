# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
"""The real submitter carries the local ComfyUI release limit into a submitted job."""

from __future__ import annotations

import re

import pytest
from bundle_checks import find_submission
from conftest import WORKFLOWS, ComfyUI, load_workflow, open_popover
from playwright.sync_api import Page, expect

JOB_NAME = "Comfy version default test"


def test_quick_submit_limits_comfy_to_local_release(page: Page, comfy: ComfyUI) -> None:
    stats = page.request.get(f"{comfy.url}/system_stats")
    assert stats.ok, stats.text()
    version = stats.json()["system"]["comfyui_version"]
    release = re.fullmatch(r"v?(\d+)\.(\d+)(?:\.\d+)?", version)
    if release is None or (int(release[1]), int(release[2])) < (0, 45):
        pytest.skip("The version-limit happy path needs a ComfyUI release of 0.45 or later.")
    # Derive the expectation from the running server, independently of submit.comfy_spec().
    expected = f"comfy<{int(release[1])}.{int(release[2]) + 1}"

    load_workflow(page, WORKFLOWS / "mock_image_workflow_ui.json")
    page.wait_for_function(
        """() => window.app.graph.getNodeById(1)?.type === "DeadlineTestModelLoader"
            && window.app.graph.getNodeById(3)?.type === "SaveImage" """
    )
    workflow = page.evaluate("""async () => {
            const prompt = await window.app.graphToPrompt();
            return {workflow: prompt.output, ui_workflow: prompt.workflow};
        }""")
    plan = page.request.post(f"{comfy.url}/deadline/plan", data=workflow)
    assert plan.ok, plan.text()
    assert plan.json().get("values", {}).get("CondaPackages") == expected

    popover = open_popover(page)
    popover.get_by_label("Job name").fill(JOB_NAME)
    popover.get_by_role("button", name="Submit", exact=True).click()
    row = popover.locator(".dl-pop-status [data-role='submitted']")
    expect(row).to_contain_text(f"Submitted {JOB_NAME} as job-")
    submission = find_submission(comfy.submitted, JOB_NAME)
    assert submission.parameters["CondaPackages"] == expected
