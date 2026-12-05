# Development

This project uses [Hatch](https://hatch.pypa.io/), set up like the `aws-deadline/deadline-cloud-for-*`
repositories. The version comes from git tags through `hatch-vcs`.

```
pip install -r requirements-development.txt
```

The panel is written in TypeScript, in `frontend/`. Changing it needs Node.js 22 or later:

```
cd frontend
npm ci
```

## Layout

| Path | Contents |
|---|---|
| `__init__.py` | The source custom-node entry point. A source installation imports it from `custom_nodes/`; the packaged installer imports its owned payload through the loader below. |
| `installer/comfyui_loader.py` | The small registration installed in ComfyUI's `custom_nodes/`. It reads the pointer to the payload owned by the installation prefix. |
| `install_submitter.py` | The setup script for users. It's tested in `test/unit/test_install_submitter.py`. It copies only the files in its `RUNTIME_FILES` and `PANEL_FILES`, so a module added to the package has to be added there too, which a unit test checks. |
| `docs/value-nodes.md` | The customer page for the value nodes, which the README links to. `install_submitter.py` copies it. |
| `src/deadline/comfyui_submitter/submit.py` | Pure helpers for building the submitter command. They don't import ComfyUI, so they're unit tested. |
| `src/deadline/comfyui_submitter/value_nodes.py` | The **Int Values**, **Float Values**, **Text Values** and **Combine Values** nodes (`DeadlineIntValues`, `DeadlineFloatValues`, `DeadlineTextValues` and `DeadlineCombineValues`), on ComfyUI's `comfy_api.latest` node API. The root `__init__.py` adds them to its `NODE_CLASS_MAPPINGS`, which the installer's loader forwards. |
| `src/deadline/comfyui_submitter/values.py` | The values each node makes, Combine Values' combinations, and how floats are written. It doesn't import ComfyUI, so the nodes, the task planning and the tests share it. |
| `src/deadline/comfyui_submitter/tasks.py` | Plans how a workflow's lists run as tasks: the value nodes, Combine Values, Create List and Load Image (from Folder). It works out the task parameters and their combination, their names (the field each list connects to) and the file name suffixes, the limits, the Save nodes that only the first task saves, the one-task fallback, and the panel's few messages: `OVER_THE_LIMITS`, `CANT_SPLIT`, `TEMPLATE_REFUSAL`, `ONE_TASK_WARNING`, `TEMPLATE_WARNING` and `PAIRING_WARNING`, which `_runs_in_pairs` alone decides. The nodes' own messages are in `values.py`. It marks the workflow with `deadline_*` `_meta` keys for the job template's task script, and names a local run's outputs. It doesn't import ComfyUI. |
| `src/deadline/comfyui_submitter/routes.py` | The `/deadline/...` routes on the ComfyUI server: `plan`, `cloud/<command>`, `bundle`, `jobs`, `jobs/confirm`, `jobs/cancel` and `choose`. It also registers the prompt handler that adds each run's values to a local **Run**'s file names. |
| `src/deadline/comfyui_submitter/bridge.py` | Calls `deadline.client.api` for the routes. It runs in the Deadline Cloud CLI's Python (`python -I bridge.py <command>`), or, in an installer's installation, in ComfyUI's Python with the extension's `dependencies` folder (`python -I -S bridge.py --dependencies <folder> <command>`). It speaks JSON lines, so it only imports the standard library and `deadline`. |
| `frontend/src/extensions/deadline-cloud/` | The frontend extension's TypeScript. `deadline_submit.ts` registers the commands, the action bar button and the sidebar tab; `deadline_ui.ts` is the panel and the quick submit popover, in plain DOM with ComfyUI's theme variables; `deadline_values.ts` is the value nodes' frontend: the fields of each mode, the preview line and Combine Values' slots; `value_preview.ts` has the preview's value rules, which follow `values.py`, and imports nothing, so the panel tests run it in Node. The folder mirrors where ComfyUI serves the extension. Imports such as `../../scripts/app.js` load ComfyUI's runtime modules; their ambient types are declared in `frontend/src/comfy_app.d.ts` and `frontend/src/comfy_api.d.ts`. |
| `src/deadline/comfyui_submitter/web/` | The compiled JavaScript that ComfyUI serves. It's built by `npm run build` in `frontend/`, which `install_submitter.py` runs, and isn't committed. |
| `src/deadline/comfyui_submitter/comfy_cli_job_template.yaml` | The job template. Each submission copies it into a new job bundle under `ComfyUI/user/deadline_submissions/`, with the workflow, the models and custom nodes it attaches and the list of input files, and with a task parameter for each list that `tasks.py` splits. Its `RunWorkflow` task script reads each task's values (the `TASK_VALUES = {}` line marks it), replaces each value node with a one-item core Create List that holds the task's value, so the value reaches its field through a link as in a local run, and adds them to the Save nodes' file name prefixes. Its server environment starts ComfyUI with a session-local input folder, `<session>/comfyui/input`, that mirrors **Input Directory**, so a job only reads the input folder; the folder that holds a Load Image (from Folder) task's image is made there. |
| `installer/` | The InstallBuilder project for the Linux, Windows and macOS installers, with its images and icons. |
| `install_builder/` | The InstallBuilder component that keeps the extension and dependencies under the installation prefix and registers the loader in the selected ComfyUI folder. |
| `scripts/` | The installer build: `build_installer_cli.py` and `build_installer.py` run it, `deps_bundle.py` builds the dependency bundle, and `find_installbuilder.py` finds InstallBuilder. |
| `pipeline/` | The build and test entry points that the shared installer build runs. |
| `test/unit/` | Unit tests. |
| `test/installer/` | Tests that run a built installer and its uninstaller. |
| `test/integ/` | Playwright tests that submit from the panel and the quick submit popover in a real ComfyUI, with the Deadline Cloud tools faked. See [Integration tests](#integration-tests). |

## Commands

| Command | Description |
|---|---|
| `hatch run test` | Run the unit tests with coverage. |
| `hatch run all:test` | Run the unit tests on Python 3.13 and 3.14. |
| `hatch run lint` | Run ruff, black and mypy. |
| `hatch run fmt` | Format with black, then run ruff. |
| `hatch build` | Build the sdist and the wheel into `dist/`. |
| `hatch version` | Print the version that hatch-vcs derives from git. |
| `hatch run integ:test` | Run the integration tests, which drive the panel in the ComfyUI that `COMFYUI_PATH` names. |
| `npm run build` | In `frontend/`: type-check the TypeScript and compile it into `src/deadline/comfyui_submitter/web/`. |
| `npm run check` | In `frontend/`: type-check only. |

The panel tests in `test/unit` compile the TypeScript into a temporary folder and run it in Node.
They're skipped until `npm ci` has run in `frontend/`.

## Building the installer

The installer is built on the operating system it's for: Linux x86-64, macOS or Windows.
It needs [InstallBuilder](https://installbuilder.com/), Node.js 22 or later with npm, and Hatch:

```
hatch run installer:build-installer --local-dev --install-builder-path /path/to/InstallBuilder --output-dir dist
```

The build:

1. Runs `npm ci` and `npm run build` in `frontend/`, so the installer includes the compiled panel.
2. Builds `dependency_bundle/deadline_cloud_for_comfyui_submitter-deps.zip` from the `installer`
   dependency group in `pyproject.toml`. Packages with compiled modules are installed for Python
   3.13 and 3.14 and flattened into one folder, as in Cinema 4D.
3. Runs InstallBuilder on `installer/DeadlineCloudForComfyUISubmitter.xml`.

Without a license, InstallBuilder builds an evaluation installer, which `--local-dev` allows.
Release builds use `--dev` or `--install-builder-license-path`, with `--install-builder-s3-bucket`
to download InstallBuilder, like Cinema 4D's.

To test the installer, copy it into the repository root and run `hatch run test-installer`, or set
`COMFYUI_INSTALLER_PATH` to it. The tests install into temporary folders and uninstall again. Linux uses the
`linux-x64` InstallBuilder target and a `.run` executable with an `uninstall`
executable. Native dependencies are built on Linux so the bundle matches the host.

Run the installer tests manually against a built installer. They cover installation,
compiled dependency imports, file ownership/permissions, invalid destinations,
and uninstallation while preserving the rest of ComfyUI. Linux Desktop cases cover
the home-directory registry, ignoring a custom `XDG_DATA_HOME`, first-build selection, existing
`~/ComfyUI` and explicit folder precedence, and manual selection when the registry
is missing or invalid. They skip if a Desktop registry or `~/ComfyUI` already exists
to preserve user files.

The manually triggered **Build Installers** workflow supports Linux, Windows and
macOS and delegates to the shared CodeBuild build. The local build and test commands
above work on each platform. The source installer and ComfyUI/OpenJD integration tests
run on Linux in CI; packaged installer lifecycle tests are separate manual checks.

## Testing in ComfyUI

The route tests in `test/unit` stub ComfyUI's `server` and `folder_paths` modules, and use a fake
`deadline` CLI and a fake CLI Python (`COMFYUI_DEADLINE_PYTHON`) in place of the bridge. The bridge
tests use a stand-in for `deadline.client.api`. The frontend extension and the real library need
a running ComfyUI, so test them by hand:

1. Install ComfyUI 0.38.0 or later into a virtual environment.
2. Link this checkout into it and set up a private CLI:
   `python install_submitter.py --comfyui /path/to/ComfyUI --link --conda-channels "..."`.
   Or run `npm ci` and `npm run build` in `frontend/`, link the checkout by hand, install the
   Deadline Cloud CLI into a **separate** environment, and start ComfyUI with
   `COMFYUI_DEADLINE_CLI` pointing at it:

   ```
   COMFYUI_DEADLINE_CLI=~/.venvs/deadline/bin/deadline python main.py --cpu
   ```
3. Check the server log for errors that start with `Deadline Cloud Submitter:`. Then open
   ComfyUI, open the **Deadline Cloud** sidebar tab, and check that **Job submission settings**
   shows your login status and your default farm and queue, and
   **Advanced settings > Attachments** the models, custom nodes and input files the workflow uses.
   When you aren't logged in, check that **Submit to Deadline Cloud** next to **Run** opens the
   panel with **Job submission settings** open and **Log in**.
4. Click **Submit to Deadline Cloud** next to **Run**, and submit an image-to-image workflow from
   its popover, with its model on this machine. Check the upload progress in the popover, then
   **Submitted** and the job ID. Check the job in Deadline Cloud monitor. When it finishes, run
   `deadline job download-output --job-id <job ID>` and check that the image is in ComfyUI's
   output directory.
5. Set a host requirement under **Advanced settings > Host requirements**, such as
   **GPU memory (GiB)**, submit, and check the job's host requirements in Deadline Cloud monitor.
   Then check that **Reset all to defaults** goes back to the template's, which has none.
6. Submit a workflow that uses a custom node installed on this machine, to a worker that doesn't
   have it. Check that the job log lists it under `Attached custom nodes` and that the job
   succeeds. Then remove the pack with its **✕** under **Advanced settings > Attachments**, submit
   again, and check that the job fails on the missing node.
7. Wire three prompts into a **Create List** that feeds a text-to-image workflow's prompt. Click
   **Run**, and check that ComfyUI saves three images with the item in each file name. Submit, and
   check that the job's `RunWorkflow` step has three tasks, one for each prompt, and that the
   downloaded outputs have the same file names as the local ones.
8. Add **Int Values** with **Range** from 1 to 4 and **Float Values** with **List** `5, 6.5, 8`.
   Connect both to **Combine Values**, then its **a** to KSampler's **seed** and its **b** to
   **cfg**. Check that Combine Values shows `4 × 3 = 12 combinations`. Click **Run**, and check
   that ComfyUI saves 12 images, from `ComfyUI_seed-1_cfg-5.0_00001_.png` to
   `ComfyUI_seed-4_cfg-8.0_00001_.png`. Check that **Advanced settings > Attachments** doesn't
   list this extension's custom node pack. Quick submit, and check that the confirmation line
   names the job ID, that Deadline Cloud monitor lists 12 tasks with parameters such as
   `seed=1, cfg=5.0`, and that the downloaded outputs have the same file names as the local ones.
9. Remove **Combine Values** from step 8's workflow, and connect the two value nodes straight to
   **seed** and **cfg**. Check that the panel, under **Job name**, and the quick submit popover
   show the full warning that the lists are matched one to one, that **Submit** stays on, and
   that the job has 4 tasks, the last one with `seed=4, cfg=8.0`.

To exercise the routes without the frontend:

```
curl -s -X POST -H 'Content-Type: application/json' http://127.0.0.1:8188/deadline/cloud/status --data '{}'
curl -s -X POST -H 'Content-Type: application/json' http://127.0.0.1:8188/deadline/plan \
  --data '{"name": "curl test", "workflow": {"1": {"class_type": "SaveImage", "inputs": {}}}}'
```

To run a bridge command by hand, with the CLI's Python:

```
echo '{}' | /path/to/deadline-cli-python -I src/deadline/comfyui_submitter/bridge.py status
```

## Integration tests

The integration tests in `test/integ` submit workflows from the panel and the quick submit popover
in a real ComfyUI with [Playwright](https://playwright.dev/python/). Each checks and locally
executes the actual job bundle that its Submit action makes, then compares the rendered pixels
with what's expected: a checked-in golden for `workflows/mock_image_workflow_ui.json`, or the
local run's images for the value-node workflows. The
Deadline Cloud CLI and bridge are faked for the ComfyUI server, so no credentials are needed and
nothing reaches AWS. The fake bridge logs the panel in to a fake farm and queue, runs the real
bridge's `queue` command on a fake Conda queue environment, and copies each submitted bundle
before the server deletes it.

- `test_quick_submit.py` sets the job name in the popover and submits. The popover's row must
  name the job ID that was submitted, and the bundle's job template is the repository's,
  unchanged.
- `test_panel_submit.py` sets the job name, description, priority, the maximum retries, failed
  tasks and workers, Output Directory, Workflow Timeout and the GPU memory host requirement in
  the panel, and submits from its footer. The bundle's job template is the repository's with that
  description and those host requirements. The settings the panel saved in the workflow's
  `extra.deadlineCloud` must hold these values, with no paths but Output Directory and no farm
  or queue IDs, and opening the workflow in a new browser must show them again.
- `test_value_nodes.py` builds workflows with the value nodes, Create List and
  Load Image (from Folder), clicks **Run**, submits, and runs every task of the captured bundle on
  a ComfyUI without this extension. Each task must write the local run's file names, with the same
  pixels. See
  [What the value-node workflows check](test/integ/README.md#what-the-value-node-workflows-check).

The quick submit and panel cases use the shared `golden_image` fixture to load and run the
canonical image graph on the CPU and compare its local output with the same
[checked-in golden PNG](test/integ/golden/mock_image.png).
The golden was authored directly from the expected 64×64 RGB(17, 34, 51) pixel specification,
independently of ComfyUI output; its [provenance and generation recipe](test/integ/golden/README.md)
are checked in beside it. Each case then submits through its own UI path and
checks the staged mock checkpoint and custom-node source. `check_rendered_job` executes that
case's captured bundle with `openjd run`: the unchanged template starts a separate ComfyUI
server and runs its real `RunWorkflow` task through comfy-cli. Each worker uses fresh input/output
directories and must match the golden PNG's format, dimensions, color mode, and every pixel.
CPU selection and path mappings are separate runner inputs. No pretrained weights or remote
Deadline Cloud jobs are used.

For the exact `hatch run integ:test` command, focused runs, and troubleshooting, see
[Local integration tests](test/integ/README.md).

`bundle_checks.py` checks both bundles the same way. It creates the job from the template and the
parameter values with openjd-model, as Deadline Cloud does, so a value of the wrong type, out of
range or missing fails. Conda Packages must be `comfy` limited to the ComfyUI checkout's release
from 0.45 onward, such as `comfy<0.47` for 0.46.0, and plain `comfy` for older or unreadable
versions. Conda Channels must be the fake queue's `deadline-cloud` with
`deadline-cloud-v2` before it, the workflow file must be the API-format workflow inside the bundle,
and `asset_references.yaml` must list exactly the generated mock checkpoint and custom-node pack,
without unrelated inputs. What the `comfy` conda package needs of the job template on the workers,
such as `comfy launch --background` with a base directory that has `custom_nodes/`, is
checked by `test/unit/deadline_submitter_for_comfyui/test_worker_contract.py`, which
`hatch run test` runs.

`test_comfy_version_default.py` also checks the supported-version happy path from
the live server's `/system_stats`, through the real `/deadline/plan` response and
quick submission's captured parameters. It calculates the expected next-minor
bound independently of the submitter's helper.

The tests need Node.js 22 or later, to build the panel, and a ComfyUI checkout with its
requirements and PyTorch installed into a virtual environment in it. On macOS, PyPI's PyTorch
wheels are the MPS builds, without CUDA, which is fine since the tests start ComfyUI with
`--cpu`:

```
git clone --depth 1 --branch v0.46.0 https://github.com/Comfy-Org/ComfyUI /path/to/ComfyUI
python3.13 -m venv /path/to/ComfyUI/.venv
/path/to/ComfyUI/.venv/bin/python -m pip install torch torchvision torchaudio
/path/to/ComfyUI/.venv/bin/python -m pip install -r /path/to/ComfyUI/requirements.txt
COMFYUI_PATH=/path/to/ComfyUI hatch run integ:test
```

On Linux, add `--index-url https://download.pytorch.org/whl/cpu` to the PyTorch install.

Arguments after `hatch run integ:test` or `hatch run test` replace the default test path, so
name it when you pass any: `hatch run integ:test test/integ -k quick` or
`hatch run test test/unit -k contract`.

The panel is compiled first when needed (`npm ci` and `npm run build` in `frontend/`), and
ComfyUI is started with `--cpu`, this checkout linked in alongside the test-only node pack, a
fresh base directory and a free port. Without `COMFYUI_PATH` the tests skip, so `hatch run test` stays
hermetic; `COMFYUI_PYTHON` picks the interpreter that launches ComfyUI when it isn't in the
checkout's `.venv` or `venv`. The integ hatch environment downloads Playwright's Chromium when
it's created. The fakes are shell scripts, so the tests skip on Windows.
