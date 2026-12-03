# Configuration

Most artists don't need to configure anything: the panel's settings cover the job. This page is
for pipeline TDs who set up the extension for a studio.

- [The config file](#the-config-file)
- [Environment variables](#environment-variables)
- [Conda channels](#conda-channels)
- [Custom job templates](#custom-job-templates)

## The config file

The extension reads `deadline_cloud_submitter.json` in its own folder:

| Installation | Config file |
|---|---|
| Deadline Cloud submitter installer | In the extension's folder in the installer's installation folder, next to its `dependencies` folder. Create it if you need it. |
| From source | `ComfyUI/custom_nodes/deadline-cloud-for-comfyui/deadline_cloud_submitter.json`, which the setup script writes |

It's a JSON object with these keys, both optional:

| Key | Description |
|---|---|
| `deadline_cli` | The Deadline Cloud CLI executable to run, when the extension uses the CLI. A relative path is relative to the config file's folder. |
| `conda_channels` | The **Conda Channels** to use for every job instead of the queue's. See [Conda channels](#conda-channels). |

For example:

```json
{
  "deadline_cli": ".deadline-cli/bin/deadline",
  "conda_channels": "s3://amzn-s3-demo-bucket/conda conda-forge"
}
```

Upgrading with the submitter installer, or running the setup script again, keeps the file. The
setup script writes it so that only your user can read it.

## Environment variables

These override the config file. Set them in the environment that starts ComfyUI.

| Environment variable | Default | Description |
|---|---|---|
| `COMFYUI_DEADLINE_CLI` | `deadline_cli` in the config file, then `deadline` on the `PATH` | The Deadline Cloud CLI executable, when the extension uses the CLI. |
| `COMFYUI_DEADLINE_PYTHON` | The CLI's own Python | The Python that runs the Deadline Cloud library, when the extension uses the CLI. It needs the `deadline` package. |
| `COMFYUI_DEADLINE_CONDA_CHANNELS` | `conda_channels` in the config file | The **Conda Channels** to use for every job. |
| `COMFYUI_DEADLINE_CONFIG` | `deadline_cloud_submitter.json` in the extension's folder | Another config file to read. |
| `COMFYUI_DEADLINE_JOB_TEMPLATE` | The extension's job template | A job template file, YAML or JSON, to submit instead. See [Custom job templates](#custom-job-templates). |

The extension uses the CLI only in a source installation, or when the submitter installer's
dependencies don't match ComfyUI's Python. See
[When the installer needs the Deadline Cloud CLI](installation.md#when-the-installer-needs-the-deadline-cloud-cli).

## Conda channels

By default, jobs use the queue's own **Conda Channels**, plus `deadline-cloud-v2` just before
`deadline-cloud` when the queue's channels list `deadline-cloud` and not `deadline-cloud-v2`. This
is what the other Deadline Cloud submitters do too. The `comfy` package is published to
`deadline-cloud-v2`. The panel shows the value under **Job submission settings**.

Channels that you configure, with `conda_channels`, `COMFYUI_DEADLINE_CONDA_CHANNELS` or the setup
script's `--conda-channels`, are used as you give them, without `deadline-cloud-v2` added, and the
`comfy` package has to be in one of them. So are channels that an artist types in the panel.

For the **Conda Packages** that jobs install, see [Conda Packages](panel.md#conda-packages).

## Custom job templates

Set `COMFYUI_DEADLINE_JOB_TEMPLATE` to submit your studio's own job template instead of the
extension's, such as a copy of
[`comfy_cli_job_template.yaml`](../src/deadline/comfyui_submitter/comfy_cli_job_template.yaml)
with other defaults. The extension fills in a parameter only when the template defines it:

| Parameter | What the extension does with it |
|---|---|
| `WorkflowFile` | Required. The extension sets it to the API-format workflow in the job bundle. |
| `InputDir` | Set to ComfyUI's input directory, so input files are mapped on the worker. |
| `OutputDir` | Set to ComfyUI's output directory, so outputs are returned. The panel shows it in **Job Properties**. |
| `ModelDirectory` | Set to the bundle's folder of attached models. Without it, models aren't attached. The template has to point ComfyUI at that folder. |
| `CustomNodesDirectory` | Set to the bundle's folder of attached custom node packs. Without it, custom nodes aren't attached. The template has to add that folder to ComfyUI's `custom_nodes` paths. |
| `CondaPackages` | When its default is `comfy`, set to a `comfy` package no newer than your ComfyUI. See [Conda Packages](panel.md#conda-packages). |
| `ServerStartTimeout`, `WorkflowTimeout` | Shown under **Advanced settings > Timeouts**. |

The extension's template does all of these, and also has these hidden parameters, which a custom
template can give other defaults:

- `ExtraModelPathsConfig`: a path, on the worker, to an `extra_model_paths.yaml` file that points
  ComfyUI at more model folders or `custom_nodes` folders, such as on shared storage.
- `AttachCustomNodes`: `false` makes the job ignore `CustomNodesDirectory`, so packs aren't
  uploaded, when the workers already provide every custom node and its dependencies. See
  [Custom nodes that the workers already have](attachments.md#custom-nodes-that-the-workers-already-have).
- `ComfyUIArgs`: extra command line arguments for the ComfyUI server, such as `--lowvram`. Options
  that enable CORS or TLS, serve or download another front end, move the user or temp directory or
  the database, add an extra model paths file, or enable ComfyUI-Manager are refused.

The panel shows the template's other visible parameters under
**Advanced settings > Job parameters**, and its host requirements under
**Advanced settings > Host requirements**. When a template's step has task parameters of its own,
the workflow's lists run whole in each of its tasks, and the panel warns about it.
