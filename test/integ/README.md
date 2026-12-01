# Local integration tests

These tests launch an external ComfyUI checkout on the CPU, bind it to
`127.0.0.1`, and drive the submitter with Playwright. Deadline Cloud calls use a
fake bridge; no AWS credentials or remote workers are used.

## Setup and run

Use Linux or macOS, Python 3.13 or later, [Hatch](https://hatch.pypa.io/), and
Node.js 22 or later with npm. The fake Deadline tools use POSIX shell scripts,
so the current tests skip on Windows.

Install ComfyUI separately, with its requirements and PyTorch in its own
virtual environment. The supported ComfyUI and frontend versions are listed
in the root [requirements](../../README.md#requirements); a checkout setup
example is in [Development](../../DEVELOPMENT.md#integration-tests). Hatch
installs the test tooling, OpenJD CLI, comfy-cli, and Pillow, not ComfyUI
or its Python dependencies. After pulling dependency changes into an existing
Hatch environment, run `hatch run integ:sync`.

From this repository's root, set the checkout path once in your shell:

```sh
export COMFYUI_PATH="/absolute/path/to/ComfyUI"
hatch run integ:test
```

The tests find ComfyUI's Python in the checkout's `.venv` or `venv` directory.
If its environment is elsewhere, also set its interpreter before running:

```sh
export COMFYUI_PYTHON="/absolute/path/to/comfyui-environment/bin/python"
```

The first run creates Hatch's `integ` environment, installs the test
dependencies, and downloads Playwright's Chromium. The fixture builds the
panel with npm when needed, starts ComfyUI, and stops it after the tests.
You do not need to start a server or install the submitter into your own
ComfyUI checkout.

To run only the synthetic image workflow, or watch it in a browser:

```sh
hatch run integ:test test/integ/test_mock_workflow.py
hatch run integ:test test/integ/test_mock_workflow.py --headed
```

Arguments replace the default test path, so include the path when filtering:

```sh
hatch run integ:test test/integ -k mock
```

## What the mock workflow checks

The model-free cases check the quick submit and full panel. The separate
`test_mock_workflow.py` case runs this synthetic graph locally:

```text
DeadlineTestModelLoader → DeadlineTestSampler → SaveImage
```

The fixture copies our test-only custom-node pack into ComfyUI's temporary
`custom_nodes` directory and generates a small JSON file named
`deadline_mock.safetensors` in its temporary checkpoint directory. This file
contains RGB values, not neural-network weights. Only our mock loader
understands it. The sampler creates a deterministic 64×64 image on the CPU,
and ComfyUI's built-in `SaveImage` writes the PNG.

The test checks successful execution and every saved pixel, then submits the
same graph through quick submit and checks that the captured job bundle includes
the mock checkpoint, custom-node source, and correct model and node paths.

It then runs that captured `template.yaml` with `openjd run --step RunWorkflow`.
The template and embedded workload scripts stay unchanged. A separate flat
parameter file keeps captured workload values, drops queue-only parameters,
and explicitly selects `ComfyUIArgs=--cpu` for this local test. OpenJD path mappings
point deleted original bundle paths to the retained bundle, and map input and
output paths to new, empty worker directories. A separate ComfyUI source copy
excludes the UI's models, custom nodes, state, and `extra_model_paths.yaml`.

The real template starts its own ComfyUI server through comfy-cli, executes the
captured workflow with `comfy run`, and stops the server. The test requires a
successful OpenJD session and one completed task, then compares the worker PNG's
format, dimensions, mode, and every decoded pixel with the local reference image.
The worker must produce its own image; the earlier reference cannot satisfy this
check.

The runtime reuses the configured ComfyUI interpreter and explicitly exposes its
installed libraries to the template's child virtual environment. A small launcher
redirects only comfy-cli's configuration location before invoking its real CLI;
the user's existing server registry and installation stay separate. Automatic
ComfyUI-Manager activation is disabled in this temporary CLI configuration.

Runner inputs, the exact command/runtime paths, `openjd-result.json`, `openjd.log`,
stderr, the preserved session directory, and worker output remain under pytest's
temporary test directory. To retain them at a chosen location, pass a **new**
directory: `hatch run integ:test test/integ --basetemp=/tmp/my-new-comfyui-run`.
Pytest replaces an existing `--basetemp` directory.

This covers real local bundle execution as well as submission packaging. It does
not test AWS submission, uploads, scheduling, service-managed queue environments,
production model loading, neural inference, or image quality.

All model and image fixtures are generated in temporary directories. No
pretrained weights, third-party assets, or model downloads are needed.

## Troubleshooting

- If all tests skip, check that `COMFYUI_PATH` is exported and that ComfyUI's
  virtual environment exists. Missing checkout/interpreter configuration is
  reported as a skip.
- If ComfyUI fails to start, check the server-log excerpt in the failure.
  `COMFYUI_PYTHON` must name an interpreter with ComfyUI's requirements and
  PyTorch installed.
- If Playwright reports a missing Chromium executable after a dependency
  update, reinstall it in the integration environment:
  `hatch run integ:python -m playwright install chromium`.
- If the fixture finds an installer-generated `dependencies` directory in
  this repository, it refuses to run because that would select the real
  Deadline library. Use a development checkout without that generated bundle.
