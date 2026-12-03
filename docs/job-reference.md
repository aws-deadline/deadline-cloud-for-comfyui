# Job reference

This page describes the job that the extension submits, for pipeline TDs and anyone who sets up the
queue and fleets.

- [What happens when you submit](#what-happens-when-you-submit)
- [The job template](#the-job-template)
- [Workers](#workers)
- [Job settings and parameters](#job-settings-and-parameters)
- [Timeouts](#timeouts)
- [Workflows with lists](#workflows-with-lists)
- [Host requirements](#host-requirements)
- [The job bundle](#the-job-bundle)

## What happens when you submit

1. The extension converts the open workflow to API format, the same as
   **Workflow > Export (API)**.
2. It creates a [job bundle](#the-job-bundle) with a copy of the job template, the workflow, and
   the models and custom node packs it attaches.
3. It submits the job bundle with the Deadline Cloud library, with the job's
   [settings and parameters](#job-settings-and-parameters) filled in. The library hashes and
   uploads the [attachments](attachments.md), asks you to confirm when it would, for example to
   upload files outside the storage profile's locations, and creates the job.
4. It deletes the job bundle once the job is created.

The library runs in a separate process: with ComfyUI's Python and the `dependencies` folder that
the Deadline Cloud submitter installer installs, or with the Deadline Cloud CLI's own Python in a
source installation. ComfyUI's
environment doesn't need boto3 or the `deadline` package.

## The job template

The extension includes one job template, `comfy_cli_job_template.yaml` in
`src/deadline/comfyui_submitter/`. To submit your studio's own version instead, see
[Custom job templates](configuration.md#custom-job-templates).

- Its job environment, `ComfyUIServer`, starts ComfyUI in the background with `comfy launch`, once
  for each session, with the attached models, custom nodes and input files. It installs the
  attached custom node packs' requirements first.
- Its step, `RunWorkflow`, runs the workflow with `comfy run` as one task, and checks that the
  workflow saved at least one file in the **Output Directory**.
- It sets no [host requirements](#host-requirements).

The job's description in Deadline Cloud monitor is the template's description unless you type one
in **Job Properties**.

## Workers

- **Linux workers on service-managed fleets** have `bash` and `curl`. They get Python, ComfyUI and
  comfy-cli from Deadline Cloud's `comfy` conda package, through the queue's conda queue
  environment. The job runs ComfyUI with the Python in that conda environment, not the fleet's own
  Python, so the workers' Python version doesn't matter. Deadline Cloud publishes the `comfy`
  package for Linux only, to the `deadline-cloud-v2` channel.
- **Other Linux and macOS workers**, such as those of a
  [customer-managed fleet](https://docs.aws.amazon.com/deadline-cloud/latest/userguide/manage-cmf.html),
  run the job with a ComfyUI that you provide. They need `bash`, `curl`, and ComfyUI with
  comfy-cli 1.22 or later, with `comfy` and the Python that ComfyUI runs with (`python`) on the
  `PATH`, and `COMFYUI_LOCATION` set to the ComfyUI folder. Install these on the workers, or set
  them up with a queue environment. A conda queue environment installs the job's
  **Conda Packages**, `comfy` by default, on these workers too, so use a queue without one, or
  channels with a `comfy` package built for them. You can build the `comfy` package from the
  [`conda_recipes/comfy`](https://github.com/aws-deadline/deadline-cloud-samples/tree/mainline/conda_recipes/comfy)
  sample. The sample pins ComfyUI 0.44.0: set `version` in its `recipe/recipe.yaml` to a ComfyUI
  release of 0.45 or later, such as `0.45.0`, before you build it.
- **Windows workers** can't run the job yet. Its scripts run with `bash`, and use a Python virtual
  environment's `bin` folder, which is `Scripts` on Windows.

For a workflow that uses large models, use workers with enough memory. When ComfyUI can't allocate
memory for a model, the task fails with "ComfyUI may require more system RAM to run this workflow."
Start with system RAM at least twice the GPU memory. Larger workflows may need more.

## Job settings and parameters

The extension fills in these job settings. You can change them in the panel:

| Job setting | Value |
|---|---|
| Name | `ComfyUI - <workflow name>`. The workflow name is the workflow tab's file name without `.json`, or `ComfyUI workflow`. |
| Description | The job template's description, unless you type one |
| Priority, initial state, retries, failed tasks and worker count | What you set in **Job Properties** |

It fills in these job parameters:

| Parameter | Value | In the panel |
|---|---|---|
| `WorkflowFile` | The API-format workflow in the job bundle | No |
| `OutputDir` | ComfyUI's output directory | **Job Properties > Output Directory** |
| `InputDir` | ComfyUI's input directory, so load nodes on the worker find the attached input files | No |
| `ModelDirectory` | The job bundle's folder of attached models, when the job attaches models | No |
| `CustomNodesDirectory` | The job bundle's folder of attached custom node packs, when the job attaches any | No |
| `CondaPackages` | A `comfy` package no newer than your ComfyUI's release, such as `comfy<0.47`. See [Conda Packages](panel.md#conda-packages). | **Job submission settings** |
| `CondaChannels` | The queue's default, with `deadline-cloud-v2` added. See [Conda channels](configuration.md#conda-channels). | **Job submission settings** |
| `ServerStartTimeout`, `WorkflowTimeout` | The template's defaults | **Advanced settings > Timeouts** |

What you change in the panel wins. The panel can't change `WorkflowFile`, or the template's
hidden paths: `InputDir`, `ModelDirectory` and `CustomNodesDirectory`.

The template's other parameters, `ExtraModelPathsConfig`, `AttachCustomNodes` and `ComfyUIArgs`,
are hidden and keep their defaults. A custom job template can give them other defaults.

## Timeouts

| Parameter | Default | Allowed | Description |
|---|---|---|---|
| **Server Start Timeout** | 10 minutes (600 seconds) | 30 seconds to 2 hours | How long to wait for ComfyUI to start on the worker. |
| **Workflow Timeout** | 6 hours (21600 seconds) | 1 minute to 23 hours | How long the task can run the workflow. `comfy run` also waits this long for ComfyUI to report progress, since loading a large model can take minutes without any. Raise it for long video workflows. |

Set them under **Advanced settings > Timeouts**, in hours, minutes and seconds.

## Workflows with lists

A workflow runs as one task, as it does when you run it in ComfyUI. Every item of its lists, such
as the items wired into a **Create List** or the images in a **Load Image (from Folder)** folder,
runs in that task.

## Host requirements

The panel's **Advanced settings > Host requirements** says which workers can run the job. It starts
from the job template's host requirements. The extension's template sets none, so the job can run
on any worker in the queue's fleets unless you set some.

- Changing a field replaces the template's host requirements with what's in the form.
  **Reset all to defaults** goes back to the template's.
- Clearing every field lets any worker run the job.
- The form starts from the template's first step, and what you set applies to every step of the
  job.
- If no worker in the queue's fleets meets the requirements, the job's tasks wait until one does.

Ask for workers with a GPU. A starting point is a minimum of 1 for **GPUs**, and a
**GPU memory (GiB)** minimum that fits the workflow's models. With no host requirements, a task can
land on a worker without a GPU, or on one that [can't run the job](#workers), such as a Windows
worker. When the queue's fleets have other workers too, also choose the **Operating system** of the
workers that have ComfyUI, such as **linux** for the `comfy` conda package.

Large models need a bigger worker. On a 16 GiB GPU, such as a g4dn's T4, a video model with a large
text encoder can run out of memory or take hours. For those workflows, ask for at least 24 GiB of
GPU memory and 64 GiB of memory, which means a g5.4xlarge (A10G) or larger.

| Field | Worker capability |
|---|---|
| **Operating system** | `attr.worker.os.family` |
| **CPU architecture** | `attr.worker.cpu.arch` |
| **vCPUs** | `amount.worker.vcpu` |
| **Memory (GiB)** | `amount.worker.memory`, in MiB |
| **GPUs** | `amount.worker.gpu` |
| **GPU memory (GiB)** | `amount.worker.gpu.memory`, in MiB |
| **Scratch space (GiB)** | `amount.worker.disk.scratch` |
| **Add amount** | `amount.<name>`, such as a license count |
| **Add attribute** | `attr.<name>`, with any or all of its values |

**Add amount** and **Add attribute** are under **Custom host requirements**, for capabilities your
farm defines on its workers.

## The job bundle

Each submission's job bundle is a folder in `deadline_submissions` in ComfyUI's user directory,
which is `ComfyUI/user` by default. The user directory moves with ComfyUI's `--user-directory` or
`--base-directory` options, and Comfy Desktop keeps it in its own location. The bundle's folder is
named `<UTC date and time>_<workflow name>`, such as `20261203T101500123456Z_my_workflow`, and
holds:

| File | Contents |
|---|---|
| `template.yaml` | The job template, with the description and host requirements you set |
| `<workflow name>_api.json` | The workflow in API format |
| `asset_references.yaml` | The files the job attaches |
| `local_models/` | The attached models, in their model folders |
| `local_nodes/` | The attached custom node packs |

The bundle is deleted once its job is created, or when you cancel. A failed submission's bundle is
kept, so you can look into it, and deleted once it's a day old, the next time ComfyUI starts or you
submit. Bundles hold your workflow, prompts and file paths: see
[Job bundles and the config file](security.md#job-bundles-and-the-config-file) for who can read
them.
