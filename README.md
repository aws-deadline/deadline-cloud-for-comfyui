# AWS Deadline Cloud for ComfyUI

A ComfyUI extension that submits the open workflow to
[AWS Deadline Cloud](https://aws.amazon.com/deadline-cloud/). Click **Submit to Deadline Cloud**
next to **Run**, and the workflow runs on your Deadline Cloud workers, with the models, input files
and custom nodes it uses attached to the job.

<img src="docs/images/quick-submit-full-window.png" alt="ComfyUI with the default workflow open and the Submit to Deadline Cloud popover under the action bar.">

## How it works

1. You submit from the quick submit popover, or from the **Deadline Cloud** panel in ComfyUI's
   sidebar when you want to change the job's settings.
2. The extension converts the workflow to API format and finds the input files, models and custom
   node packs it uses. They're uploaded from your machine as
   [job attachments](https://docs.aws.amazon.com/deadline-cloud/latest/userguide/storage-job-attachments.html).
3. The job runs the workflow as one task on a worker in your queue. On service-managed fleets,
   ComfyUI comes from the `comfy` conda package. Follow the job and download its outputs in
   Deadline Cloud monitor.

## Requirements

### Your workstation

- **ComfyUI 0.45 or later**, from a git clone, the Windows portable build or Comfy Desktop, with
  the frontend that comes with it.
- **Windows x64, Linux x86_64 or macOS on Apple silicon** for the Deadline Cloud submitter
  installer. With the installer, ComfyUI must run on Python 3.13 or 3.14. On another Python, or on
  an Intel Mac, also install the Deadline Cloud CLI. See
  [Installation](docs/installation.md#when-the-installer-needs-the-deadline-cloud-cli). You can
  also [install from source](docs/installation.md#installing-from-source).
- **Deadline Cloud credentials**: a Deadline Cloud monitor profile, with
  [Deadline Cloud monitor](https://docs.aws.amazon.com/deadline-cloud/latest/userguide/submitter.html)
  installed on the machine that runs ComfyUI so that you can log in, or an AWS profile.
- **ComfyUI on your own machine, or your own remote workstation.** The extension submits with the
  Deadline Cloud credentials of the machine that runs the ComfyUI server, so it only accepts a
  browser on that machine. Use a browser on the machine running ComfyUI and access it through
  `localhost`.
- **On Linux, a desktop with `zenity`** for the file dialogs of **Add files…**,
  **Add folder…** and **Browse…**.

### Your Deadline Cloud queue

- A [conda queue environment](https://docs.aws.amazon.com/deadline-cloud/latest/userguide/create-queue-environment.html),
  such as the default Conda queue environment that the Deadline Cloud console can add to a queue.
- A [service-managed fleet](https://docs.aws.amazon.com/deadline-cloud/latest/userguide/smf-manage.html)
  with Linux workers with an NVIDIA GPU. The `comfy` conda package, which provides ComfyUI on the
  workers, is published for Linux to the `deadline-cloud-v2` conda channel. The submitter adds that
  channel to the queue's **Conda Channels** for you.
- Workers with enough system RAM: start with at least twice the GPU memory.

Customer-managed fleets can run the job with a ComfyUI that you install on the workers. See
[Workers](docs/job-reference.md#workers).

## Install

The ComfyUI submitter is part of the Deadline Cloud submitter installer, which installs the
Deadline Cloud submitters for ComfyUI and other applications. For the installer's steps on each
operating system, see
[Install the Deadline Cloud submitter](https://docs.aws.amazon.com/deadline-cloud/latest/userguide/submitter.html#submitter-installation)
in the AWS Deadline Cloud User Guide.

1. Quit ComfyUI.
2. Download the Deadline Cloud submitter installer for your operating system from the
   **Downloads** page of the AWS Deadline Cloud console, and run it.
3. When the installer lists the submitters, select the ComfyUI submitter.
4. On the installer's **ComfyUI** page, choose the folder whose `custom_nodes` folder ComfyUI
   loads extensions from:

   | How you run ComfyUI | Folder to choose |
   |---|---|
   | Comfy Desktop | The `ComfyUI` folder inside the build's folder, such as `~/ComfyUI-Installs/ComfyUI/ComfyUI` |
   | A git clone or the Windows portable build | The `ComfyUI` folder that contains `main.py` |
   | ComfyUI started with `--base-directory` | That folder |

5. Finish the installer, then start ComfyUI. The **Submit to Deadline Cloud** button appears next
   to **Run**. If it doesn't, see
   [Troubleshooting](docs/troubleshooting.md#the-button-or-the-panel-doesnt-appear).

Keep the installer's installation folder in place: ComfyUI loads the extension from there. For
installing without prompts, upgrading and uninstalling, see [Installation](docs/installation.md).
To install from source instead, see
[Installing from source](docs/installation.md#installing-from-source).

## Submit your first job

1. Open a workflow that saves its outputs with a Save node, such as **Save Image**.
2. Click **Submit to Deadline Cloud** next to **Run**. You can also choose
   **Workflow > Submit to Deadline Cloud**.

   <img src="docs/images/toolbar-submit-button.png" width="626" alt="The Submit to Deadline Cloud button in ComfyUI's action bar, next to the Run button.">

3. If you aren't logged in, or your credentials don't work, the **Deadline Cloud** panel opens
   instead of the popover, with **Job submission settings** open, and **Submit to Deadline Cloud**
   stays off until you log in. For a Deadline Cloud monitor profile, click **Log in** and finish
   logging in with Deadline Cloud monitor, which opens on the desktop of the machine that runs
   ComfyUI.

   <img src="docs/images/panel-not-logged-in.png" width="439" alt="The Deadline Cloud panel with Job Properties open and Job submission settings showing Not logged in with a Log in button, and Submit turned off.">

4. Choose the **Farm** and **Queue** under **Job submission settings**, if they aren't chosen yet.
   The panel saves them as your Deadline Cloud defaults. In the popover, **Additional settings**
   opens the panel.
5. In the popover, the **Job name** is `ComfyUI - <workflow name>` until you change it. Click
   **Submit**, or press Enter in **Job name**. When something has to be set first, a note says
   what, and **Submit** stays off until then.

   <img src="docs/images/quick-submit-ready.png" width="626" alt="The quick submit popover with the job name ComfyUI - text-to-image and an enabled Submit button.">
6. The popover shows the hashing and upload progress, with **Cancel**. Files that earlier jobs
   uploaded aren't uploaded again. If Deadline Cloud asks you to confirm something, such as
   uploading files outside the storage profile's locations, answer with **Continue** or
   **Don't submit**.

   <img src="docs/images/quick-submit-uploading.png" width="626" alt="The popover while submitting, showing Uploading input files at 42 percent, a progress bar and a Cancel button.">

7. The popover then shows **Submitted** with the job's name and ID, and **Copy job ID**.

   <img src="docs/images/quick-submit-submitted.png" width="626" alt="The popover after submitting, showing Submitted ComfyUI - text-to-image as a job ID, with a copy button.">

8. Follow the job in [Deadline Cloud monitor][monitor], and [download its outputs][download]
   there when it finishes.

[monitor]: https://docs.aws.amazon.com/deadline-cloud/latest/userguide/working-with-deadline-monitor.html
[download]: https://docs.aws.amazon.com/deadline-cloud/latest/userguide/download-finished-output.html

## The Deadline Cloud panel

Open the panel from the **Deadline Cloud** tab in ComfyUI's sidebar, with **Additional settings**
in the popover, or with **Workflow > Deadline Cloud Panel**. The popover submits with the panel's
settings.

<img src="docs/images/panel-full-window.png" alt="ComfyUI with the Deadline Cloud panel open in the sidebar beside the default workflow.">

| Section | What it holds |
|---|---|
| **Job name** | The job's name, with any errors or warnings about the workflow under it, such as a model that isn't on this machine. |
| **Job Properties** | The description, priority, initial state, retries, failed tasks, worker count and **Output Directory**. |
| **Job submission settings** | The farm and queue, your login status, the **Default storage profile** and the queue environment's parameters, such as **Conda Packages**. |
| **Advanced settings > Attachments** | The input files, models and custom node packs the job attaches. Remove any, or add files and folders. |
| **Advanced settings > Timeouts** | **Server Start Timeout** and **Workflow Timeout**, in hours, minutes and seconds. |
| **Advanced settings > Host requirements** | Which workers can run the job, such as a GPU memory minimum. |

**Job Properties** starts open. The other sections open by themselves when they hold a value to fix
or a choice that Submit needs. The **Read the workflow again** button in the header updates the
attachments and warnings after you change the workflow. The panel's job settings are saved in the
workflow when you submit. See [Using the submitter](docs/panel.md) for every field.

<table>
<tr>
<td valign="top"><img src="docs/images/panel-job-submission-settings.png" width="423" alt="The Job submission settings section with the farm, queue, login status, storage profile, and Conda queue environment parameters."></td>
<td valign="top"><img src="docs/images/panel-attachments.png" width="399" alt="The Attachments section listing three model files, a custom node pack, and an input image, with Add files and Add folder buttons."></td>
</tr>
<tr>
<td valign="top"><img src="docs/images/panel-timeouts.png" width="399" alt="The Timeouts section with hours, minutes and seconds fields for Server Start Timeout and Workflow Timeout."></td>
<td valign="top"><img src="docs/images/panel-host-requirements.png" width="399" alt="The Host requirements section with an example: Linux selected and a minimum of one GPU."></td>
</tr>
</table>

The host requirements above are an example. The job template sets none.

## Choosing workers

The extension's job template sets no host requirements, so the job can run on any worker in the
queue's fleets. To ask for GPU workers, set a minimum of 1 for **GPUs** under
**Advanced settings > Host requirements**, and a **GPU memory (GiB)** minimum that fits the
workflow's models. When the queue's fleets also have workers that can't run the job, such as
Windows workers, set **Operating system** to **linux**. A video model with a large text encoder can
need 24 GiB of GPU memory and 64 GiB of memory, such as a g5.4xlarge (A10G) or larger. See
[Host requirements](docs/job-reference.md#host-requirements).

## Limitations

- The job's workers must run Linux or macOS. Windows workers can't run the job yet.
- Deadline Cloud provides the `comfy` conda package for Linux only.
- A workflow runs as one task. Lists, such as a **Create List** node's items, run in that task.
- The panel can't log out or switch the AWS profile it uses. Use `deadline config gui` from the
  [Deadline Cloud CLI](https://github.com/aws-deadline/deadline-cloud) for those.
- Logging in, and the file dialogs of **Add files…**, **Add folder…** and **Browse…**, open on
  the desktop of the machine that runs ComfyUI, not in the browser.
- Custom nodes are attached from your machine: each job uses your local copy of the packs it
  needs. A single-file custom node's own imports have to exist on the workers.
- A job whose workflow saves no files fails when its task finishes.

## Security

Run one ComfyUI server per artist, on their own machine or their own remote workstation. Anyone who
can reach the extension's routes submits jobs as that machine's user, so the routes only accept
requests from a browser on that machine, addressed to `localhost` or a loopback address. Anyone who
can use the queue can read the files a job attaches, including custom node packs. See
[Security](docs/security.md).

## Documentation

- [Installation](docs/installation.md): the Deadline Cloud submitter installer's ComfyUI folder,
  installing without prompts, upgrading, uninstalling and installing from source
- [Using the submitter](docs/panel.md): the popover and every section of the panel
- [Attachments](docs/attachments.md): how input files, models and custom nodes are attached
- [Job reference](docs/job-reference.md): the job template, workers, parameters, timeouts and
  host requirements
- [Configuration](docs/configuration.md): environment variables, the config file, conda channels
  and packages, and custom job templates
- [Troubleshooting](docs/troubleshooting.md)
- [Security](docs/security.md)

## Getting help

Report bugs and request features in this repository's
[issues](https://github.com/aws-deadline/deadline-cloud-for-comfyui/issues). Report suspected
security issues privately, as described in [SECURITY.md](SECURITY.md).

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) and [DEVELOPMENT.md](DEVELOPMENT.md), and our
[code of conduct](CODE_OF_CONDUCT.md).

## License

This project is licensed under the [Apache-2.0 License](LICENSE). See also [NOTICE](NOTICE).

This project integrates with [ComfyUI](https://github.com/Comfy-Org/ComfyUI), which is licensed
under the GPL-3.0. ComfyUI isn't bundled with or distributed by this project. Install ComfyUI
separately from its upstream source.
