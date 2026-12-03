# Attachments

Workers don't have the files on your machine. The submitter finds the input files, models and
custom node packs the workflow uses, and attaches them to the job as
[job attachments](https://docs.aws.amazon.com/deadline-cloud/latest/userguide/storage-job-attachments.html),
uploaded from this machine. Each file is uploaded once: later jobs that use the same file reuse it.
The job doesn't download models or custom nodes from the internet.

**Anyone who can use the queue can read a job's attachments**, including the custom node packs it
attaches. See [What the job shares](security.md#what-the-job-shares).

Check what the job attaches under **Advanced settings > Attachments** in the panel. Remove anything
the workers already have with its **✕**, so it isn't uploaded. See
[Attachments](panel.md#attachments) in the panel.

- [Input files](#input-files)
- [Outputs](#outputs)
- [Models](#models)
- [Custom nodes](#custom-nodes)
  - [What's left out of a pack](#whats-left-out-of-a-pack)
  - [requirements.txt](#requirementstxt)
  - [Custom nodes that the workers already have](#custom-nodes-that-the-workers-already-have)

## Input files

The submitter reads only the inputs that ComfyUI's node definitions mark as files, such as
**Load Image**'s image, **Load Video**'s file and **Load Audio**'s audio, and the folder that a
folder loader reads, such as **Load Image (from Folder)**. It attaches the files they name in
ComfyUI's input directory, or, with `[output]` or `[temp]`, in its output or temp directory. Text
in other inputs, such as a prompt, never attaches a file.

- A folder loader's folder is attached as the files in it. A folder with more than 10,000 files
  isn't attached, and neither is any folder once the workflow's folders hold more than 50,000
  entries in all. The panel warns about these. Add such a folder yourself with **Add folder…** if
  the job needs it.
- An absolute path, or a link that leads out of ComfyUI's input, output and temp folders, isn't
  attached. The panel warns about it. Attach any file or folder yourself with **Add files…** or
  **Add folder…** under **Advanced settings > Attachments**.
- Every input path the job attaches has to exist: a missing one stops the submission.

The submitter sets the job's `InputDir` parameter to ComfyUI's input directory. On the worker, path
mapping points it at the attached files, so load nodes find them by the names in the workflow.

The job bundle lists the attached files in `asset_references.yaml`. See
[The job bundle](job-reference.md#the-job-bundle).

## Outputs

ComfyUI on the worker writes the outputs of the workflow's Save nodes to the job's
**Output Directory**, and the outputs are returned through job attachments. Download them in
[Deadline Cloud monitor](https://docs.aws.amazon.com/deadline-cloud/latest/userguide/download-finished-output.html),
or with `deadline job download-output` if you have the Deadline Cloud CLI. They're downloaded to
the **Output Directory**, which is ComfyUI's output directory unless you change it.

## Models

The submitter finds each model file the workflow loads in ComfyUI's model folders, the way ComfyUI
would, and places it in the job bundle under the job's `ModelDirectory`, in that model's folder
(`checkpoints/`, `loras/` and so on). On the worker, ComfyUI loads each model from where it's
mapped, by the name already in the workflow.

The panel lists each model by its folder and name, such as `loras/style.safetensors`, since two
folders can hold files of the same name.

When a model isn't in ComfyUI's model folders on this machine, the panel warns about it. Put it
in the right folder, such as `models/diffusion_models`, so that the job attaches it. Otherwise,
the job fails unless the workers already have the model. Workers can have models on shared
storage through a [custom job template](configuration.md#custom-job-templates) that sets
`ExtraModelPathsConfig`.

## Custom nodes

The submitter attaches the custom node pack of every custom node the workflow runs, however it was
installed: from the Comfy Registry, a git checkout or your studio's own. It takes each pack from
the folder ComfyUI loaded it from, and places it in the job bundle under the job's
`CustomNodesDirectory`. A single-file custom node is attached as its one `.py` file.

On the worker, ComfyUI loads the packs from where they're mapped, and the job installs each pack's
`requirements.txt` into a virtual environment layered on the conda environment. pip can't replace
the conda environment's packages, such as `torch`, but a pack's own code, and any package pip
builds from source, runs as the job's user and can write wherever that user can.

- When a pack's files can't be found on this machine, the panel warns about it.
- The job fails with the import error when a custom node doesn't load on the worker.
- A job that uses one of a pack's nodes uploads the whole pack. The panel lists each pack with its
  size and number of files, and warns about a pack over 1 GB or 10,000 files, such as one that
  downloads models into its own folder.
- A single-file custom node has no `requirements.txt`, so its own imports have to exist on the
  workers.

### What's left out of a pack

Staging leaves out:

- version control folders (`.git`, `.hg`, `.svn`), caches (`__pycache__`, `.mypy_cache`,
  `.pytest_cache`, `.ruff_cache`), `node_modules`, compiled Python (`*.pyc`) and Python virtual
  environments
- files named like credential stores, such as `.env`, `*.pem`, `*.key`, `id_rsa`, `hf_token`,
  `api_key.txt`, `.npmrc`, `.netrc`, `credentials` and `service_account*.json`. A pack's own code,
  such as a `credentials.py`, is kept.
- links that point outside the pack

A pack can still keep a key somewhere else, such as in its `config.json`, which is attached as it
is. Keep API keys in environment variables on the workers instead, check the packs listed under
**Advanced settings > Attachments**, and remove a pack with its **✕** to leave it out of the job.
The job then fails unless the workers already have that pack.

### requirements.txt

A pack's `requirements.txt` can list packages, with extras, version specifiers, markers and `--hash`
options, and `name @ URL` requirements for `https` and `git+https` URLs, such as
`pkg @ git+https://github.com/org/pkg.git`.

Every attached pack's file is checked before any are installed. The job fails when one has a pip
option, such as `--extra-index-url` or `-r`, a local path or file, an environment variable, another
kind of URL, or isn't UTF-8 text. pip installs a checked copy of each file, never the pack's own.
It still uses the package index the workers are set up with, such as through `PIP_INDEX_URL` in a
queue environment.

### Custom nodes that the workers already have

When the workers already provide every custom node and its dependencies, such as through a custom
nodes conda package added to **Conda Packages**, a
[custom job template](configuration.md#custom-job-templates) can set `AttachCustomNodes` to false
by default. The job then ignores `CustomNodesDirectory`, and the packs aren't uploaded.
