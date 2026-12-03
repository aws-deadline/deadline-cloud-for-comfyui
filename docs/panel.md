# Using the submitter

The extension adds:

- a **Submit to Deadline Cloud** button next to **Run**, which opens the
  [quick submit popover](#the-quick-submit-popover)
- a **Deadline Cloud** tab in ComfyUI's sidebar, with the [panel](#the-panel)
- **Workflow > Submit to Deadline Cloud**, which opens the popover, and
  **Workflow > Deadline Cloud Panel**, which opens the panel

<img src="images/workflow-menu.png" width="424" alt="The ComfyUI menu with the Workflow submenu open, showing Submit to Deadline Cloud and Deadline Cloud Panel.">

The popover and the panel show the same job: a job name or setting that you change in one is the
other's too.

- [The quick submit popover](#the-quick-submit-popover)
- [The panel](#the-panel)
  - [Job name](#job-name)
  - [Job Properties](#job-properties)
  - [Job submission settings](#job-submission-settings)
  - [Advanced settings](#advanced-settings)
  - [Submitting from the panel](#submitting-from-the-panel)
- [Settings saved in the workflow](#settings-saved-in-the-workflow)
- [Settings remembered in the browser](#settings-remembered-in-the-browser)

## The quick submit popover

<img src="images/quick-submit-ready.png" width="626" alt="The quick submit popover with the job name ComfyUI - text-to-image and an enabled Submit button.">

The popover has:

- **Job name**. Press Enter in it to submit.
- **Additional settings**, which closes the popover and opens the whole panel. It isn't the
  panel's **Advanced settings** section, which holds the attachments, timeouts and host
  requirements.
- **Submit**.

When something has to be set or fixed before you submit, a note says what, and **Submit** stays off
until then. For example, "Choose a farm and queue in Additional settings first." While the panel
reads the workflow, or loads the queue's details, the note says so.

When the panel has warnings about the workflow, such as a model that isn't on this machine, a line
says how many: "This job has 2 warnings. See Additional settings." The warnings are under
**Job name** in the panel.

<img src="images/quick-submit-needs-queue.png" width="626" alt="The quick submit popover with a warning to choose a farm and queue in Additional settings first, and Submit turned off.">

When you submit, the popover shows one row for the submission: the hashing and then the upload
progress, with **Cancel**. When Deadline Cloud asks you to confirm something, such as uploading
files outside the storage profile's locations, the row shows the question with **Continue** and
**Don't submit**. A question that nobody answers is declined after 10 minutes.

<img src="images/quick-submit-confirmation.png" width="626" alt="The popover asking for confirmation because files are outside known asset paths, with Continue and Don't submit buttons.">

Once the job is created, the row shows **Submitted** with the job's name and ID, and
**Copy job ID**, until you submit again. A notification shows the job ID too.

Press Escape, or click outside the popover, to close it. While a question is waiting for your
answer, the popover stays open.

When you aren't logged in, or your credentials don't work, **Submit to Deadline Cloud** opens the
panel instead, with **Job submission settings** open. On the first click after ComfyUI loads, the
popover says "Checking your Deadline Cloud credentials…" first.

## The panel

The panel's header has the Deadline Cloud logo, **Read the workflow again** and **Close**. Use
**Read the workflow again** after you change the workflow, such as its models or input files, to
update the attachments and warnings. While the panel or the popover is open, it also reads the
workflow again a second after you change it. If you submit before it has read your latest change,
a notification says "The workflow changed since it was read. Check the job again, then submit."

<img src="images/panel-overview.png" width="439" alt="The Deadline Cloud panel with the job name, the Job Properties section open, and the Submit to Deadline Cloud button.">

**Job Properties** starts open. The other sections start closed, and open by themselves when they
hold a value to fix or a choice that Submit needs. For example, **Job submission settings** opens
when you aren't logged in or no farm or queue is chosen. **Attachments** stays closed until you
open it.

### Job name

The job's name in Deadline Cloud monitor, `ComfyUI - <workflow name>` until you change it. The
workflow name is the workflow tab's file name, without `.json`. Errors and warnings about the
workflow are listed under it.

### Job Properties

| Field | Description |
|---|---|
| **Description** | The job's description. Empty uses the job template's description. Up to 2048 characters. |
| **Priority** | 0–100, 50 by default. Jobs with a higher priority run first. |
| **Initial state** | **Ready**, or **Suspended** to wait until you resume the job in Deadline Cloud monitor. |
| **Maximum retries per task** | How many times a failed task is retried. Empty uses Deadline Cloud's default. |
| **Maximum failed tasks count** | The job fails after this many failed tasks. Empty uses Deadline Cloud's default. |
| **Maximum worker count** | The most workers that can run the job at once. Empty means no limit. |
| **Output Directory** | Where the job's outputs go when you download them to this machine. ComfyUI's output directory by default. Type a path, or choose one with **Browse…**. |

**Job Properties** also opens by itself when the workflow saved an **Output Directory** other than
ComfyUI's.

### Job submission settings

<img src="images/panel-job-submission-settings.png" width="423" alt="The Job submission settings section with the farm, queue, login status, storage profile, and Conda queue environment parameters.">

- **Farm** and **Queue**.
- Your login status, such as "Logged in (default)". For a Deadline Cloud monitor profile that isn't
  logged in, **Log in** opens Deadline Cloud monitor on the desktop of the machine that runs
  ComfyUI, and waits up to 10 minutes for you to finish. An AWS profile doesn't log in through the
  panel. When the credentials don't work, the panel says why, with **Check again**.
- **Default storage profile**, when the queue has storage profiles. It tells Deadline Cloud which
  of your paths are on shared storage, so they aren't uploaded. **None** uploads every file.
- The queue environment's parameters, under a heading for each queue environment, such as
  **Queue Environment: Conda**. A parameter you changed has **Use the default**. Clearing it goes
  back to its default too, rather than sending an empty value.

The farm, queue and storage profile you choose are saved as your Deadline Cloud defaults, so the
Deadline Cloud CLI and the other Deadline Cloud submitters on this machine use them too.

**Submit** waits until the chosen queue's details, its parameters and storage profiles, have
loaded. When the storage profile you used before isn't one of the chosen queue's, the panel clears
it, and **Submit** stays off until you choose a profile or **None**.

Changes to the queue environment's parameters apply to the queue you made them for, in this
ComfyUI session. They aren't saved in the workflow, and changing the queue drops them.

#### Conda Packages

With a conda queue environment, **Conda Packages** names the conda packages the job installs. It
starts as a `comfy` package no newer than the ComfyUI you submit from, since a newer ComfyUI on the
workers can break your custom nodes:

| Your ComfyUI | Conda Packages |
|---|---|
| 0.46.4, or any 0.46 release | `comfy<0.47`: the newest 0.46 release in the queue's channels, or an older one if they don't have 0.46 yet |
| Older than 0.45 | `comfy`, the newest release, and the panel warns that your custom nodes might not work on it |
| A version the submitter can't read | `comfy`, the newest release |

The Deadline Cloud conda channels have `comfy` 0.45 and later. To choose another release, change
**Job submission settings > Queue Environment: Conda > Conda Packages**, for example to
`comfy=0.47` or `comfy`. Write a version limit without a space, as in `comfy<0.47`. To add
packages, keep the `comfy` spec in the list, as in `comfy<0.47 my-custom-nodes`.

**Conda Channels** is the queue's default with `deadline-cloud-v2` added. See
[Conda channels](configuration.md#conda-channels).

### Advanced settings

#### Attachments

<img src="images/panel-attachments.png" width="399" alt="The Attachments section listing three model files, a custom node pack, and an input image, with Add files and Add folder buttons.">

The input files and folders, models and custom node packs the job attaches. Each model is listed by
its folder and name, such as `loras/style.safetensors`. Each custom node pack is listed with its
size and number of files. A folder loader's folder is one row with its number of files: open it to
list the files and remove single files from it.

- **✕** removes a file, folder, model or custom node pack from the job. On a folder, it removes
  every file in it. **Add back** restores what you removed.
- **Add files…** and **Add folder…** attach more, through a file dialog on the machine that runs
  ComfyUI.
- **Job attachments** sets how workers read the attached files: **Copied to the worker**, or
  **Virtual file system**, which loads them as needed on workers that support it. **Default** uses
  your Deadline Cloud setting.

What you add and remove belongs to the workflow tab you changed it in. See
[Attachments](attachments.md) for what the job attaches and what it leaves out.

#### Timeouts

<img src="images/panel-timeouts.png" width="399" alt="The Timeouts section with hours, minutes and seconds fields for Server Start Timeout and Workflow Timeout.">

Each timeout is entered in hours, minutes and seconds:

| Field | Default | Allowed | Description |
|---|---|---|---|
| **Server Start Timeout** | 10 minutes | 30 seconds to 2 hours | How long to wait for ComfyUI to start on the worker. |
| **Workflow Timeout** | 6 hours | 1 minute to 23 hours | How long the task can run the workflow. ComfyUI must also report progress within this time. Raise it for long video workflows. |

#### Host requirements

<img src="images/panel-host-requirements.png" width="399" alt="The Host requirements section with an example: Linux selected and a minimum of one GPU.">

Which workers can run the job, such as the operating system, CPUs, memory and GPUs, and custom
amounts and attributes under **Custom host requirements**. The form starts from the job template's
host requirements. The extension's template sets none, so the form starts empty: the **linux**
and **GPUs** values above are an example. **Reset all to defaults** goes back to the template's.
See [Host requirements](job-reference.md#host-requirements).

#### Job parameters

Only with a [custom job template](configuration.md#custom-job-templates) that has other visible
parameters. They're under a heading for each of their groups.

### Submitting from the panel

**Submit to Deadline Cloud** at the bottom of the panel submits the job, and says why when it's
off. While the job is submitted, the panel shows its progress and **Cancel**, and any question to
confirm, in the same box as the popover's. Once the job is created, Cancel can't stop it. A
notification then shows the job's name and ID.

## Settings saved in the workflow

When you submit, the panel saves the job's settings in the workflow, and loads them again when you
open it, so you set them once for each workflow. It saves:

- the job name and description, if you changed them
- the priority, initial state, **Maximum retries per task**, **Maximum failed tasks count** and
  **Maximum worker count**
- **Server Start Timeout** and **Workflow Timeout**, and a custom job template's other number,
  checkbox and dropdown parameters, if you changed them
- the **Output Directory** you chose, as its absolute path. Anyone who gets the workflow, or an
  image that ComfyUI saves it in, can see that path.
- the host requirements, if you changed them

It doesn't save the farm, queue or storage profile, the queue environment's parameters, such as
**Conda Channels**, anything under **Attachments**, or the job template's hidden parameters, such
as `InputDir`. A setting that an older workflow saved for a field the panel no longer shows is
ignored.

If the workflow is saved to a file and had no other unsaved changes, the panel saves it for you.
Otherwise the settings are saved with the workflow the next time you save it. A workflow you share
carries its settings, and so does an image that ComfyUI saves with the workflow in it.

## Settings remembered in the browser

The priority, initial state, retries, failed tasks and worker count that you set for a workflow
that hasn't saved its own are remembered in this browser, for every workflow that hasn't saved its
own. The **Job attachments** setting is remembered in this browser for every workflow.
