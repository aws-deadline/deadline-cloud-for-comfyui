# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
"""Validate generated model bundles with the real Deadline submission library."""

import json

import pytest
import yaml

from deadline.client.job_bundle.parameters import apply_job_parameters, read_job_bundle_parameters
from deadline.client.job_bundle.submission import AssetReferences
from deadline.comfyui_submitter.model_paths import attach_model_paths
from deadline.comfyui_submitter.submit import JOB_TEMPLATE, create_job_bundle


@pytest.mark.parametrize("extension", [".yaml", ".json"])
@pytest.mark.parametrize("categories", [("checkpoints",), ("checkpoints", "loras", "vae")])
def test_generated_model_roots_pass_submission_validation(tmp_path, extension, categories):
    template = tmp_path / ("source" + extension)
    document = yaml.safe_load(JOB_TEMPLATE.read_text())
    template.write_text(json.dumps(document) if extension == ".json" else yaml.safe_dump(document))
    bundle, workflow = create_job_bundle(template, {}, "workflow", tmp_path / "bundles")
    models = {}
    for category in categories:
        source = tmp_path / "external models" / category / "synthetic.bin"
        source.parent.mkdir(parents=True)
        source.write_bytes(b"synthetic test data")
        models[f"{category}/synthetic.bin"] = source
    attachments = attach_model_paths(
        models, {key: key.split("/")[0] for key in models}, bundle / ("template" + extension)
    )
    assert attachments is not None
    assert not list(bundle.glob("parameter_values.*"))

    # create_job_from_job_bundle validates hidden parameters before applying job overrides.
    # Calling OpenJD alone with the overrides would miss a missing hidden default.
    parameters = read_job_bundle_parameters(str(bundle))
    roots = [parameter for parameter in parameters if parameter["name"] in attachments.values]
    assert len(roots) == len(categories)
    assert all(parameter["default"] == "" for parameter in roots)

    submitted = {"WorkflowFile": str(workflow), **attachments.values}
    apply_job_parameters(
        [{"name": name, "value": value} for name, value in submitted.items()],
        str(bundle),
        parameters,
        AssetReferences(),
    )
    resolved = {
        parameter["name"]: parameter.get("value")
        for parameter in parameters
        if parameter["name"] in attachments.values
    }
    assert resolved == attachments.values
