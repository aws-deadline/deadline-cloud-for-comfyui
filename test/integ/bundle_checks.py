# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
"""
Checks of a job bundle that the panel submitted, against what Deadline Cloud and its workers need.

The fake bridge in conftest.py copies each bundle before the server deletes it, with the request
the server sent it: the job parameter values and settings that `deadline` submits with the bundle.
"""

from __future__ import annotations

import difflib
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from conftest import MOCK_MODEL_BYTES, MOCK_MODEL_NAME, QUEUE_PARAMETERS, TEST_NODE_PACK
from openjd.model import create_job, decode_job_template, preprocess_job_parameters

from deadline.comfyui_submitter import submit


@dataclass
class Submission:
    """A submitted job: the copy of its bundle, and the request the server sent the bridge."""

    job_id: str
    bundle: Path
    request: dict[str, Any]

    @property
    def parameters(self) -> dict[str, str]:
        return self.request["parameters"]

    def local(self, path: str) -> Path:
        """Where a path inside the submitted bundle is in the copy. Other paths stay as they are."""
        try:
            return self.bundle / Path(path).relative_to(self.request["bundleDir"])
        except ValueError:
            return Path(path)


def find_submission(submitted: Path, job_name: str) -> Submission:
    """The one job that was submitted with this name."""
    found = []
    for directory in sorted(submitted.iterdir()):
        request = json.loads((directory / "request.json").read_text(encoding="utf-8"))
        if request["settings"].get("name") == job_name:
            found.append(Submission(directory.name, directory / "bundle", request))
    assert len(found) == 1, f"Expected one job named {job_name!r}, found {len(found)}."
    return found[0]


def checkout_comfyui_version() -> str:
    """
    The version in the comfyui_version.py of the ComfyUI checkout that the tests run, which the
    server reads to limit the job's comfy package.
    """
    checkout = Path(os.environ["COMFYUI_PATH"].strip()).expanduser().resolve()
    text = (checkout / "comfyui_version.py").read_text(encoding="utf-8")
    found = re.search(r"^__version__\s*=\s*[\"']([^\"']+)[\"']", text, re.MULTILINE)
    assert found, f"{checkout / 'comfyui_version.py'} has no __version__."
    return found[1]


def _yaml(value: Any) -> list[str]:
    return yaml.safe_dump(value, sort_keys=True, width=100).splitlines()


def check_template(
    submission: Submission,
    description: str | None = None,
    host_requirements: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Checks that the bundle's job template is the repository's, with only the description and
    each step's host requirements set, when they're given. The repository's has no host
    requirements, so a job whose form wasn't edited runs on any worker. Returns the template.
    """
    expected = yaml.safe_load(submit.JOB_TEMPLATE.read_text(encoding="utf-8"))
    if description is not None:
        expected["description"] = description
    if host_requirements is not None:
        for step in expected["steps"]:
            step["hostRequirements"] = host_requirements
    template = yaml.safe_load((submission.bundle / "template.yaml").read_text(encoding="utf-8"))
    if template != expected:
        diff = difflib.unified_diff(
            _yaml(expected), _yaml(template), "expected template", "bundle template", lineterm=""
        )
        raise AssertionError(
            "The bundle's job template isn't the expected one:\n" + "\n".join(diff)
        )
    return template


def check_parameters(
    submission: Submission, template: dict[str, Any], expected: dict[str, str]
) -> None:
    """
    Creates the job from the template, with the fake queue's environment parameters, and the
    submitted parameter values with openjd-model, as Deadline Cloud does, so that a value of the
    wrong type, out of range, missing or in neither fails here as it would fail CreateJob. Then
    checks the expected values.
    """
    values = submission.parameters
    definitions = [*template["parameterDefinitions"], *QUEUE_PARAMETERS]
    job_template = decode_job_template(
        template={**template, "parameterDefinitions": definitions}, supported_extensions=["EXPR"]
    )
    job_values = preprocess_job_parameters(
        job_template=job_template,
        job_parameter_values=values,
        job_template_dir=submission.bundle,
        current_working_dir=submission.bundle,
    )
    create_job(job_template=job_template, job_parameter_values=job_values)
    # The queue environment installs the comfy conda package, which provides ComfyUI and
    # comfy-cli on the worker, from CondaPackages, and from the channels in CondaChannels: the
    # queue's, with deadline-cloud-v2 before deadline-cloud, as the other submitters send them.
    # The package is no newer than the ComfyUI that submitted the job, such as comfy<0.47 for
    # 0.46.0, and the job logs that ComfyUI's version.
    version = checkout_comfyui_version()
    spec = submit.comfy_spec(version)
    assert spec, f"The checkout's version {version!r} isn't a ComfyUI version."
    expected = {
        "CondaPackages": spec,
        "CondaChannels": "deadline-cloud-v2 deadline-cloud",
        "LocalComfyUIVersion": version,
        **expected,
    }
    wrong = {name: values.get(name) for name in expected if values.get(name) != expected[name]}
    assert not wrong, f"Job parameter values {wrong} aren't the expected {expected}."


def check_workflow(submission: Submission) -> None:
    """
    Checks that WorkflowFile is inside the bundle, so it's uploaded with the job, and that it's
    the API-format version of the canonical mock image workflow, with its model/sampler wiring.
    """
    workflow_file = submission.parameters["WorkflowFile"]
    assert Path(workflow_file).is_relative_to(submission.request["bundleDir"]), workflow_file
    workflow = json.loads(submission.local(workflow_file).read_text(encoding="utf-8"))
    assert workflow["1"]["class_type"] == "DeadlineTestModelLoader"
    assert workflow["1"]["inputs"]["ckpt_name"] == MOCK_MODEL_NAME
    assert workflow["2"]["class_type"] == "DeadlineTestSampler"
    assert workflow["2"]["inputs"]["model"] == ["1", 0]
    assert workflow["3"]["class_type"] == "SaveImage"
    assert workflow["3"]["inputs"]["images"] == ["2", 0]
    assert workflow["3"]["inputs"]["filename_prefix"] == "DeadlineMock"


def check_asset_references(submission: Submission) -> None:
    """
    Check the exact staged mock checkpoint, custom-node source, and attachment references.
    """
    path = submission.bundle / "asset_references.yaml"
    references = yaml.safe_load(path.read_text(encoding="utf-8"))
    model = Path(submission.parameters["ModelDirectory"]) / "checkpoints" / MOCK_MODEL_NAME
    pack = Path(submission.parameters["CustomNodesDirectory"]) / TEST_NODE_PACK.name
    assert submission.local(str(model)).read_bytes() == MOCK_MODEL_BYTES
    assert (
        submission.local(str(pack / "__init__.py")).read_bytes()
        == (TEST_NODE_PACK / "__init__.py").read_bytes()
    )
    assert references == {
        "assetReferences": {
            "inputs": {"filenames": [str(model)], "directories": [str(pack)]},
            "outputs": {"directories": []},
            "referencedPaths": [],
        }
    }


def check_bundle(
    submission: Submission,
    base_directory: Path,
    description: str | None = None,
    host_requirements: dict[str, Any] | None = None,
    parameters: dict[str, str] | None = None,
) -> None:
    """
    Every check of a submitted bundle, for a ComfyUI started with this --base-directory. The
    template's replaced fields and the parameter values are the ones the test changed.
    """
    template = check_template(submission, description, host_requirements)
    expected = {
        "InputDir": str(base_directory / "input"),
        "OutputDir": str(base_directory / "output"),
        "ModelDirectory": str(Path(submission.request["bundleDir"]) / "local_models"),
        "CustomNodesDirectory": str(Path(submission.request["bundleDir"]) / "local_nodes"),
        **(parameters or {}),
    }
    check_parameters(submission, template, expected)
    check_workflow(submission)
    check_asset_references(submission)
