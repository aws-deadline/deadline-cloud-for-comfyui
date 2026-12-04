# Troubleshooting

- [In ComfyUI](#in-comfyui)
  - [The button or the panel doesn't appear](#the-button-or-the-panel-doesnt-appear)
  - [You can't log in, or your credentials don't work](#you-cant-log-in-or-your-credentials-dont-work)
  - [A request is refused with HTTP 403](#a-request-is-refused-with-http-403)
  - [There's no file dialog](#theres-no-file-dialog)
  - [The Deadline Cloud CLI wasn't found](#the-deadline-cloud-cli-wasnt-found)
  - [Warnings about models or custom nodes](#warnings-about-models-or-custom-nodes)
- [On the workers](#on-the-workers)
  - [The job's tasks wait and don't start](#the-jobs-tasks-wait-and-dont-start)
  - [Task failures](#task-failures)

## In ComfyUI

### The button or the panel doesn't appear

- Restart ComfyUI after installing or upgrading, and reload the browser page.
- Check that ComfyUI is 0.45 or later.
- Check the ComfyUI server log for lines that start with `Deadline Cloud Submitter:`.
- With the Deadline Cloud submitter installer, check that its installation folder is still where
  you installed it. If you moved or deleted it, the log says "Deadline Cloud payload is missing at
  …". Run the submitter installer again.
- Check that you chose the right ComfyUI folder when you installed: the one whose `custom_nodes`
  folder ComfyUI loads extensions from. See
  [Choosing the ComfyUI folder](installation.md#choosing-the-comfyui-folder).

### You can't log in, or your credentials don't work

- **Log in** appears only for a Deadline Cloud monitor profile. It opens Deadline Cloud monitor on
  the desktop of the machine that runs ComfyUI, so that machine needs Deadline Cloud monitor and a
  desktop. Finish logging in there within 10 minutes.
- When the panel says "The Deadline Cloud credentials (…) don't work (…)", check the AWS profile in
  Deadline Cloud monitor or in your Deadline Cloud configuration, then click **Check again**.
- The panel uses your Deadline Cloud configuration's default profile. To switch profile, use
  `deadline config gui` from the [Deadline Cloud CLI](https://github.com/aws-deadline/deadline-cloud).

### A request is refused with HTTP 403

"Deadline Cloud uses the ComfyUI server's AWS credentials and only accepts requests from that
machine." Use a browser on the machine running ComfyUI and access it through `localhost`. See
[Local access](security.md#local-access).

"Deadline Cloud doesn't accept requests from other websites." The request didn't come from
ComfyUI's own page. Open ComfyUI at the same address that it serves, such as
`http://127.0.0.1:8188`, rather than through another site.

### There's no file dialog

"There's no file dialog on the ComfyUI machine. On Linux, install zenity." **Add files…**,
**Add folder…** and **Browse…** open a file dialog on the desktop of the machine that runs ComfyUI:
osascript on macOS, PowerShell on Windows, and `zenity` on Linux. Install `zenity`, or type the path
into a field such as **Output Directory**. Attachments can only be added with the file dialog.

### The Deadline Cloud CLI wasn't found

With the Deadline Cloud submitter installer, this means that ComfyUI's Python or CPU doesn't match
the installer's dependencies. The message starts with why. See
[When the installer needs the Deadline Cloud CLI](installation.md#when-the-installer-needs-the-deadline-cloud-cli).

In a source installation, run the setup script again. See
[Installing from source](installation.md#installing-from-source).

### Warnings about models or custom nodes

The warnings are under **Job name** in the panel. The popover says how many there are.

- "… won't be attached. Put it in this machine's ComfyUI models folder …": the workflow loads a
  model that isn't in ComfyUI's model folders on this machine. Put the model in the right folder
  in ComfyUI's `models` folder, such as `models/diffusion_models` or `models/vae`, and click
  **Read the workflow again**. Otherwise, the job fails unless the workers already have it.
- "Not attaching …", or "… won't be attached, since you removed it under Attachments …": you
  removed the model under **Advanced settings > Attachments**. **Add back** attaches it again.
- "… won't be attached, since it couldn't be copied into the job bundle …": the model is on this
  machine, but copying it into the job bundle failed, for example when the disk is full. The
  ComfyUI server log says why. Fix that, then submit again.
- "… won't be attached, since the job template has no ModelDirectory parameter …": a
  [custom job template](configuration.md#custom-job-templates) can't attach models unless it
  defines `ModelDirectory`.
- A custom node pack that can't be found, or that you removed: the job fails unless the workers
  already have the pack, such as from a custom nodes conda package.
- A custom node pack over 1 GB or 10,000 files: the job uploads the whole pack. Remove it under
  **Advanced settings > Attachments** if the workers already have it.
- "This is ComfyUI …, and the Deadline Cloud conda channels have comfy 0.45 and later …": update
  ComfyUI to 0.45 or later, or choose a release in **Conda Packages**. See
  [Conda Packages](panel.md#conda-packages).

## On the workers

### The job's tasks wait and don't start

No worker in the queue's fleets meets the job's host requirements. Check them under
**Advanced settings > Host requirements**, and the fleets' workers. See
[Host requirements](job-reference.md#host-requirements).

### Task failures

Read the task's log in Deadline Cloud monitor. The job's own messages include:

| Message | What to do |
|---|---|
| "ComfyUI may require more system RAM to run this workflow." | Use a fleet with workers with more memory: start with system RAM at least twice the GPU memory. |
| "A custom node failed to import" | The log above it has the import error. Check that the pack works with the worker's ComfyUI, and that its `requirements.txt` installs. |
| "The requirements of … use pip options, paths or URLs that jobs don't install" | Change the pack's `requirements.txt`. See [requirements.txt](attachments.md#requirementstxt). |
| "Couldn't install the requirements of …" or "The custom nodes' dependencies conflict" | Check the pip output in the log. Two packs can need versions of a package that can't be installed together. |
| "The ComfyUI server didn't start within …" | Raise **Server Start Timeout** under **Advanced settings > Timeouts**. |
| "The workflow didn't finish within the Workflow Timeout of … seconds." | Raise **Workflow Timeout**, up to 23 hours, or use a bigger worker. |
| "The workflow produced no output files. Add a Save node, such as SaveImage." | Add a Save node, such as **Save Image**, to the workflow. |

A task on a Windows worker fails, since the job can't run on Windows yet. Set **Operating system**
to **linux** under **Advanced settings > Host requirements**.
