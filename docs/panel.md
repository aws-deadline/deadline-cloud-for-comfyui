# Using the submitter

**Submit to Deadline Cloud** next to **Run** opens the
[quick submit popover](#the-quick-submit-popover), and the **Deadline Cloud** tab in ComfyUI's
sidebar opens the [panel](#the-panel). The **Workflow** menu has both. They show the same job: what
you change in one is the other's too.

<img src="images/workflow-menu.png" width="424" alt="The ComfyUI menu with the Workflow submenu open, showing Submit to Deadline Cloud and Deadline Cloud Panel.">

## The quick submit popover

<img src="images/quick-submit-ready.png" width="626" alt="The quick submit popover with the job name ComfyUI - text-to-image and an enabled Submit button.">

- Press Enter in **Job name** to submit.
- **Additional settings** opens the whole panel. It isn't the panel's **Advanced settings** section.
- When something has to be set or fixed first, a note says what, and **Submit** stays off until
  then. When the panel has warnings about the workflow, a line says how many; the panel lists them
  under **Job name**. The warning that the workflow's
  [lists are matched one to one](tasks.md#how-lists-combine) is shown in full, and isn't counted.
- When you aren't logged in, or your credentials don't work, **Submit to Deadline Cloud** opens the
  panel instead, with **Job submission settings** open.
- Escape or a click outside closes the popover, except while a question is waiting for an answer.

<img src="images/quick-submit-needs-queue.png" width="626" alt="The quick submit popover with a warning to choose a farm and queue in Additional settings first, and Submit turned off.">

When Deadline Cloud asks you to confirm something, such as uploading files outside the storage
profile's locations, the popover, or the panel's footer, shows the question with **OK** and
**Don't submit**. A question that nobody answers is declined after 10 minutes. Once the job is being
created, **Cancel** can't stop it. The popover then shows the job's name and ID until you submit
again; the panel shows them in a notification.

<img src="images/quick-submit-confirmation.png" width="626" alt="The popover asking for approval to upload files, ending in Press OK to approve, with OK and Don't submit buttons.">

## The panel

<img src="images/panel-overview.png" width="439" alt="The Deadline Cloud panel with the job name, the Job Properties section open, and the Submit to Deadline Cloud button.">

**Job Properties** starts open. The other sections open by themselves when they hold a value to fix
or a choice that Submit needs, such as **Job submission settings** when you aren't logged in or no
farm or queue is chosen. **Job Properties** also opens when the workflow saved an
**Output Directory** other than ComfyUI's. **Attachments** stays closed until you open it.

While the panel or the popover is open, the panel reads the workflow again a second after you
change it, or when you click **Read the workflow again**. If you submit before it has read your
latest change, a notification asks you to check the job again.

### Update notification

When the Deadline Cloud submitter installer has a newer version of Deadline Cloud for ComfyUI, a
notice at the top of the panel says so. The panel checks the first time you open it after loading
ComfyUI. The notice doesn't appear in the quick submit popover, and it doesn't stop you
submitting.

<img src="images/panel-update-notification.png" width="439" alt="The Deadline Cloud panel with a notice at the top: Version 0.2.0 of Deadline Cloud for ComfyUI submitter is now available. Current: 0.1.0, New: 0.2.0, and View release notes, then Download installer and Don't remind me again, and a close button.">

- **Download installer** downloads the Deadline Cloud submitter installer for your operating
  system. Run it as described in [Upgrading](installation.md#upgrading), then restart ComfyUI.
  The notice then reminds you to:

  <img src="images/panel-update-notification-restart.png" width="439" alt="The notice after Download installer: Please run the installer and then restart ComfyUI to use the new version.">

- **View release notes** opens the extension's releases on GitHub.
- **Don't remind me again** turns off update notifications for every Deadline Cloud submitter on
  the computer, such as the Maya or Cinema 4D submitter, because they share the setting.
- The close button hides the notice until ComfyUI restarts.

To check, the extension downloads the list of the installer's versions from
`downloads.deadlinecloud.amazonaws.com`, which doesn't need AWS credentials. If the check fails,
for example when the computer is offline, the panel shows no notice. To turn update notifications
off or back on, clear or select **Show submitter update notifications** in `deadline config gui`,
or run:

```sh
deadline config set settings.submitter_update_notification false
```

An installation from source doesn't show the notice. Update it as described in
[Installing from source](installation.md#installing-from-source).

### Job name

`ComfyUI - <workflow name>` until you change it. The workflow name is the workflow tab's file name,
without `.json`.

### Job Properties

For what the job properties do, see
[View and manage job details](https://docs.aws.amazon.com/deadline-cloud/latest/userguide/view-a-job.html)
in the AWS Deadline Cloud User Guide. An empty field uses Deadline Cloud's default, and an empty
**Description** uses the job template's. Outputs are downloaded to **Output Directory**, which is
ComfyUI's output directory unless you change it.

### Job submission settings

<img src="images/panel-job-submission-settings.png" width="423" alt="The Job submission settings section with the AWS profile, farm, queue, login status, storage profile, and Conda queue environment parameters.">

- **AWS profile** is the AWS profile the panel uses. **(default)** uses the default credentials.
  Choosing another one saves it as your default straight away, so the Deadline Cloud CLI and the
  other submitters on this machine use it too, and the panel then loads the farm, queue and storage
  profile saved for it. You can't switch while a job is being submitted or while you log in.
- If your Deadline Cloud configuration names an AWS profile that isn't on this machine, or one
  whose name the panel can't use, the panel shows **[NOT VALID]** and the profile's name and says
  why. **Submit** stays off until you choose another.
- Opening the panel or the **Submit to Deadline Cloud** popover checks the AWS profile again, so
  it picks up a change made outside the panel, such as with `deadline config gui`. A panel left
  open that's out of date doesn't log in, save a farm or queue, or submit a job with the wrong
  profile: the request is refused, and the panel loads the new profile's farm and queue instead.
- **Log in**, for a Deadline Cloud monitor profile, opens Deadline Cloud monitor on the desktop of
  the machine that runs ComfyUI, and waits up to 10 minutes for you to finish. An AWS profile
  doesn't log in through the panel.
- The farm list includes your farms in every AWS region that has Deadline Cloud. The panel loads
  a farm's queues and submits its jobs in that farm's region, even when your AWS profile is set to
  another region.
- The farm, its region, the queue and the storage profile you choose are saved as your Deadline
  Cloud defaults for the AWS profile, so the Deadline Cloud CLI and the other Deadline Cloud
  submitters on this machine use them too. Each AWS profile keeps its own. If your configuration
  names the default credentials `default`, or leaves the name empty, switching away and back to
  **(default)** doesn't bring their farm and queue back, as with `deadline config gui`.
- **Submit** waits until the chosen queue's parameters and
  [storage profiles](https://docs.aws.amazon.com/deadline-cloud/latest/userguide/storage-profile.html)
  have loaded. If the storage profile you used before isn't one of the queue's, the panel clears
  it, and **Submit** stays off until you choose a profile or **None**.
- Queue environment parameters that you change apply to that queue in this ComfyUI session;
  changing the queue or the AWS profile drops them. Clearing one, or **Use the default**, goes back
  to its default rather than sending an empty value.

#### Conda Packages

With a [conda queue environment](https://docs.aws.amazon.com/deadline-cloud/latest/userguide/create-queue-environment.html),
**Conda Packages** starts as a `comfy` package no newer than the ComfyUI you submit from, since a
newer ComfyUI on the workers can break your custom nodes:

| Your ComfyUI | Conda Packages |
|---|---|
| 0.46.4, or any 0.46 release | `comfy<0.47`: the newest 0.46 release in the queue's channels, or an older one if they don't have 0.46 yet |
| Older than 0.45 | `comfy`, the newest release, and the panel warns that your custom nodes might not work on it |
| A version the submitter can't read | `comfy`, the newest release |

The `deadline-cloud-v2` channel has `comfy` 0.45 and later. To choose another release, change
**Conda Packages**, for example to `comfy=0.47` or `comfy`. Write a version limit without a space,
as in `comfy<0.47`. To add packages, keep the `comfy` spec in the list, as in
`comfy<0.47 my-custom-nodes`. For **Conda Channels**, see
[Conda channels](configuration.md#conda-channels).

### Attachments

<img src="images/panel-attachments.png" width="399" alt="The Attachments section listing three model files, a custom node pack, and an input image, with Add files and Add folder buttons.">

The job attaches the files, models and custom node packs the workflow uses: see
[Attachments](attachments.md) for how they're found and what's left out. **✕** leaves one out of
the job, and the job then fails, or for a model can render without it, unless the workers already
have it; **Add back** restores it. A folder loader's folder is one row: open it to leave out single
files. What you add and remove belongs to the workflow tab you changed it in. For **Job
attachments**, **Default** uses your Deadline Cloud setting.

### Timeouts and host requirements

<img src="images/panel-timeouts.png" width="399" alt="The Timeouts section with hours, minutes and seconds fields for Server Start Timeout and Workflow Timeout.">

For the timeouts' defaults and limits, see [Timeouts](job-reference.md#timeouts).

<img src="images/panel-host-requirements.png" width="399" alt="The Host requirements section with an example: Linux selected and a minimum of one GPU.">

**Host requirements** starts empty, since the extension's job template sets none; the **linux** and
**GPUs** values above are an example. See [Host requirements](job-reference.md#host-requirements).

A [custom job template](configuration.md#custom-job-templates) with other visible parameters adds
them under **Advanced settings > Job parameters**.

## Settings saved in the workflow

When you submit, the panel saves these settings in the workflow, and loads them again when you open
it:

- the job name and description, if you changed them, and the other **Job Properties**, including
  the **Output Directory**'s absolute path
- **Server Start Timeout**, **Workflow Timeout** and a custom job template's other number,
  checkbox and dropdown parameters, if you changed them
- the host requirements, if you changed them

It doesn't save the AWS profile, farm, queue or storage profile, the queue environment's
parameters, anything under **Attachments**, or the job template's hidden parameters. A setting that
an older workflow saved for a field the panel no longer shows is ignored.

If the workflow is saved to a file and had no other unsaved changes, the panel saves it for you.
Otherwise the settings are saved with the workflow the next time you save it. A workflow you share
carries its settings, including the **Output Directory**'s path, and so does an image that ComfyUI
saves with the workflow in it.

The priority, initial state, retries, failed tasks and worker count that you set for a workflow
that hasn't saved its own are remembered in this browser, for every such workflow. The
**Job attachments** setting is remembered in this browser for every workflow.
