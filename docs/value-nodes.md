# Run workflow values as tasks

The extension adds four nodes for running the same workflow with different values, such as seeds,
cfg values or prompts: **Int Values**, **Float Values**, **Text Values** and **Combine Values**.
Each one outputs a list. When you click **Run**, ComfyUI runs the workflow for every value, as it
does with any list. When you submit to Deadline Cloud, each value, or each combination of values,
runs as its own task in the job's `RunWorkflow` step. The items of a **Create List** and the images
of a **Load Image (from Folder)** folder run as tasks the same way.

The farm renders what a local **Run** renders, split into tasks, with the same output file names.

- [What tasks mean for a job](#what-tasks-mean-for-a-job)
- [Add the nodes](#add-the-nodes)
  - [Int Values](#int-values)
  - [Float Values](#float-values)
  - [Text Values](#text-values)
  - [Combine Values](#combine-values)
- [How lists combine](#how-lists-combine)
- [Create List and Load Image (from Folder)](#create-list-and-load-image-from-folder)
- [Run locally first](#run-locally-first)
- [Output file names](#output-file-names)
- [Submit and follow the tasks](#submit-and-follow-the-tasks)
- [Workers don't need the nodes](#workers-dont-need-the-nodes)
- [Limits](#limits)
- [When the job runs as one task](#when-the-job-runs-as-one-task)
- [Troubleshooting](#troubleshooting)

## What tasks mean for a job

Each task runs the whole workflow once, with its own values. A job with 12 tasks renders 12
times, so it uses about 12 times the worker time of one render, whether the tasks run one after
another on one worker or side by side on 12. More workers finish the job sooner; they don't make it
cheaper. To keep the cost of a large sweep down, try a few values first.

Tasks run in parallel on as many workers as the queue's fleets provide. To limit how many workers
the job uses at once, set **Maximum worker count** under **Job Properties** in the panel. Each
worker starts ComfyUI once and runs task after task with it, so a worker's first task, which also
loads the models, takes longer than the rest.

Each task fails and retries on its own. **Maximum retries per task** applies to each task, and
**Maximum failed tasks count** to the job. When a task fails, you can requeue just that task in
Deadline Cloud monitor, without rendering the other values again.

## Add the nodes

Double-click the canvas and search for `values`. The four nodes are listed under the
**Deadline Cloud** category. Each node shows a line under its fields with what it produces, such as
`4 values: 1, 2, 3, 4`, which updates as you change them. A longer list shows its first three
values and its last, such as `100 values: 1, 2, 3, …, 100`. When the values aren't valid, the line
says what's wrong, such as `'1' is repeated`. See [Troubleshooting](#troubleshooting).

Connect a value node's output to the field you want to vary, such as KSampler's **seed**. You can
drag the output onto the field itself; ComfyUI turns the field into an input.

### Int Values

Whole numbers, for fields such as **seed**, **steps**, **width** or **batch_size**. Its **INT**
output connects to any whole-number field. **mode** chooses how you give the values:

- **Range**, the default: from **start** to **end**, in steps of **step**, which is 1 or more.
  Start 1, end 4, step 1 gives `4 values: 1, 2, 3, 4`. The end is included when a step lands on
  it: start 1, end 10, step 4 gives 1, 5 and 9. When **start** is more than **end**, the range
  counts down: start 4, end 1, step 1 gives 4, 3, 2 and 1.
- **List**: the whole numbers in **values**, separated by commas, such as `42, 1234, 9001`
  (`3 values: 42, 1234, 9001`). Spaces around the commas don't matter, and empty items are
  skipped, so `1,,2` is 1 and 2.

Each value can be in the list only once: `1, 2, 1` shows `'1' is repeated`, since two tasks with
the same value would write files with the same names.

The node shows only the fields of the mode you choose. Int Values takes any seed that KSampler
does, up to 18446744073709551615, and negative numbers too. Like KSampler's own **seed** field,
**start**, **end** and **step** are exact up to 9007199254740991, so type bigger seeds in
**List** mode.

For example, to render the default text-to-image workflow with 4 seeds, add Int Values with
**Range** from 1 to 4, and connect **INT** to KSampler's **seed**. The job has 4 tasks:

| Task | seed | Output file |
|---|---|---|
| 1 | 1 | `ComfyUI_seed-1_00001_.png` |
| 2 | 2 | `ComfyUI_seed-2_00001_.png` |
| 3 | 3 | `ComfyUI_seed-3_00001_.png` |
| 4 | 4 | `ComfyUI_seed-4_00001_.png` |

### Float Values

Decimal numbers, for fields such as **cfg** or **denoise**. Its **FLOAT** output connects to any
decimal field. It has the same two modes as Int Values:

- **Range**: start 5.0, end 8.0, step 0.5 gives
  `7 values: 5.0, 5.5, 6.0, 6.5, 7.0, 7.5, 8.0`. **step** is more than 0, the end is included
  when a step lands on it, and the range counts down when **start** is more than **end**, as for
  Int Values. Every value is exact: the range doesn't pick up rounding errors as it adds up the
  steps, so start 0.0, end 0.3, step 0.1 gives 0.0, 0.1, 0.2 and 0.3, not
  0.30000000000000004.
- **List**: `5, 6.5, 8` gives `3 values: 5.0, 6.5, 8.0`.

The **start**, **end** and **step** fields go in hundredths and show two decimals, such as `5.00`.
For finer values, such as `0.005`, use **List** mode.

A float value always shows at least one decimal, so 5 shows as `5.0`: in the node's preview, in
file names (`cfg-5.0`) and in Deadline Cloud monitor (`cfg=5.0`). So `5` and `5.0` are the same
value, and `5, 5.0` shows `'5.0' is repeated`.

### Text Values

Text, such as prompts, one item per line in its **values** box. Its **STRING** output connects to a
text field, such as CLIP Text Encode's **text**. Commas don't separate items, so a prompt can have
commas in it. These three lines are three values:

```text
a red sports car, studio lighting, 35mm photo
a red sports car, rainy street at night, neon reflections
a red sports car, desert road, golden hour, wide shot
```

The preview shows `3 values: lines 1–3`. Blank lines are skipped, and don't count as lines. Each
line keeps its own spaces. Each task's file names have the item's line number, not its text:
`ComfyUI_text-1_00001_.png`, `ComfyUI_text-2_00001_.png` and `ComfyUI_text-3_00001_.png`.

### Combine Values

Every combination of two or more lists. Connect each list to an input: **a**, **b**, **c** and so
on. Each time you connect one, a new empty input appears, up to 16. Each input has a matching
output of the same type: **a** to **a**, **b** to **b**. Connect each output to the field its list
was going to. When you disconnect an input in the middle, its slot stays, empty; only empty
inputs at the end go away.

The first input changes slowest. With 4 seeds on **a** and 3 cfg values on **b**, the preview shows
`4 × 3 = 12 combinations`, and the tasks run seed 1 with each cfg, then seed 2 with each cfg, and so
on:

| | cfg 5.0 | cfg 6.5 | cfg 8.0 |
|---|---|---|---|
| **seed 1** | Task 1 | Task 2 | Task 3 |
| **seed 2** | Task 4 | Task 5 | Task 6 |
| **seed 3** | Task 7 | Task 8 | Task 9 |
| **seed 4** | Task 10 | Task 11 | Task 12 |

Combine Values takes any list, including Create List and Load Image (from Folder). A single value
wired into it, such as a core **Int** node's, counts as a list of one. The preview counts the
lists that come straight from a value node, a Create List or another Combine Values. It can't
count others before the workflow runs, such as a folder's images or a list that goes through
another node first, so it shows `?` for them, as in `4 × ? combinations`.

## How lists combine

To render every combination of two or more lists, such as every seed with every cfg, connect them
through [Combine Values](#combine-values). Without it, ComfyUI matches the lists one to one, which
makes fewer renders and fewer tasks.

### Every combination: connect the lists through Combine Values

Connect each list to an input of Combine Values, and each of its outputs to the field that list
was going to. Seeds 1 to 4 on **a** and cfg `5, 6.5, 8` on **b**, then **a** to KSampler's
**seed** and **b** to its **cfg**, give 12 tasks, in this order:

| Task | seed | cfg | Output file |
|---|---|---|---|
| 1 | 1 | 5.0 | `ComfyUI_seed-1_cfg-5.0_00001_.png` |
| 2 | 1 | 6.5 | `ComfyUI_seed-1_cfg-6.5_00001_.png` |
| 3 | 1 | 8.0 | `ComfyUI_seed-1_cfg-8.0_00001_.png` |
| 4 | 2 | 5.0 | `ComfyUI_seed-2_cfg-5.0_00001_.png` |
| … | … | … | … |
| 12 | 4 | 8.0 | `ComfyUI_seed-4_cfg-8.0_00001_.png` |

Combine Values repeats each list's values so that ComfyUI renders every combination, locally and on
the farm.

### One to one: lists without Combine Values

When two or more lists meet without Combine Values, ComfyUI matches them one to one: first with
first, second with second. They can meet at one node, such as seeds on KSampler's **seed** and cfg
values on its **cfg**, or through nodes in between, such as prompts that reach KSampler's
**positive** through CLIP Text Encode. When one list is shorter, it repeats its last value. The job
does the same, so it renders what a local **Run** renders. Int Values with seeds 1 to 4 on
KSampler's **seed** and Float Values with `5, 6.5, 8` on its **cfg** give 4 tasks, not 12:

| Task | seed | cfg | Output file |
|---|---|---|---|
| 1 | 1 | 5.0 | `ComfyUI_seed-1_cfg-5.0_00001_.png` |
| 2 | 2 | 6.5 | `ComfyUI_seed-2_cfg-6.5_00001_.png` |
| 3 | 3 | 8.0 | `ComfyUI_seed-3_cfg-8.0_00001_.png` |
| 4 | 4 | 8.0, the last cfg again | `ComfyUI_seed-4_cfg-8.0_00001_.png` |

Whenever lists meet this way, even lists with the same number of values, the panel shows this
warning under **Job name**, and the quick submit popover shows it in full:

```text
Your lists are matched one to one (first with first, second with second), not in every combination. To run every combination, connect them through a Combine Values custom node.
```

The warning doesn't stop you submitting. Matching one to one suits lists that belong together,
such as each prompt with the seed you chose for it, so submit as it is if that's what you want.
Lists that meet only through Combine Values don't get the warning.

## Create List and Load Image (from Folder)

Two core ComfyUI nodes output lists too, and run as tasks the same way:

- **Create List**: each item wired into it is one task. Its file names and Deadline Cloud monitor
  show the item's number, from 1. Three prompts in a Create List on CLIP Text Encode's **text**
  give `ComfyUI_text-1_00001_.png`, `ComfyUI_text-2_00001_.png` and `ComfyUI_text-3_00001_.png`.
- **Load Image (from Folder)**: each image in the chosen folder of ComfyUI's input directory is one
  task. The submitter attaches the folder's images to the job, and each task loads only its own
  image.

For example, with 5 images in `input/products`, Load Image (from Folder) into Upscale Image By and
Save Image gives 5 tasks. Each output is named after its image's file name, without the extension:

| Task | image | Output file |
|---|---|---|
| 1 | `bag.png` | `ComfyUI_image-bag_00001_.png` |
| 2 | `hat.png` | `ComfyUI_image-hat_00001_.png` |
| 3 | `lamp.png` | `ComfyUI_image-lamp_00001_.png` |
| 4 | `shoe.png` | `ComfyUI_image-shoe_00001_.png` |
| 5 | `watch.png` | `ComfyUI_image-watch_00001_.png` |

The tasks follow the order ComfyUI loads the images in, which is the order the file system lists
them. ComfyUI doesn't sort them, so it isn't always alphabetical; the file names stay the same
either way. When two images have the same name with different extensions, such as `shoe.png` and
`shoe.jpg`, both keep their extensions in the name.

An image in the folder that links to a file outside ComfyUI's input folder isn't attached to the
job, and the panel warns about it. A local **Run** still renders it and names it like the others,
and the job renders the rest. For a folder `mixed` with `a.png`, `c.png` and `out.png`, a link
outside, and a Save Image whose **filename_prefix** is `mixed`, a local **Run** saves
`mixed_image-a_00001_.png`, `mixed_image-c_00001_.png` and `mixed_image-out_00001_.png`, and the
job runs 2 tasks, for `a` and `c`. When such a folder is
matched one to one with another list, the job
[runs as one task](#when-the-job-runs-as-one-task) instead.

Like the value nodes, these lists are matched one to one with other lists, or combine with them
through Combine Values.

## Run locally first

Click **Run** to render every value on this machine before you submit. It's one queued run that
saves an image for each value or combination: 12 images for the Combine Values example above.

A local **Run** names its files the same way the farm does, so you can compare a local render with
the job's outputs by file name. When you click **Run**, the extension adds each item's values to
every Save node's **filename_prefix**, as a task does. This applies to Create List and
Load Image (from Folder) too, so their local file names have the item in them, such as
`ComfyUI_image-shoe_00001_.png`, where they used to be `ComfyUI_00001_.png`. A workflow whose
lists [can't be split into tasks](#when-the-job-runs-as-one-task) keeps ComfyUI's own names,
locally and on the farm.

The extension names the outputs of every run queued to this ComfyUI whose lists split into tasks,
including runs that other tools queue through ComfyUI's API.

## Output file names

Each task adds its values to the **filename_prefix** of every Save node that a list reaches, such
as Save Image or Save Video, so tasks never overwrite each other's outputs. Each value is `_`, the
list's name, `-` and the value:

| List | Added to the prefix | Example |
|---|---|---|
| Int Values or Float Values | The value | `ComfyUI_seed-1_cfg-6.5_00001_.png` |
| Text Values | The item's line number | `ComfyUI_text-2_00001_.png` |
| Create List | The item's number | `ComfyUI_text-2_00001_.png` |
| Load Image (from Folder) | The image's file name, without its extension | `ComfyUI_image-shoe_00001_.png` |

A list's name is the field it connects to, such as `seed`, `cfg`, CLIP Text Encode's `text` or
Upscale Image By's `image`, through Combine Values when the list goes through it. A
Load Image (from Folder) connected straight to Save Image's **images** gives
`ComfyUI_images-shoe_00001_.png`. Renaming a node doesn't change the name. A list that connects
to more than one field takes the name of the first, in the workflow's order. When two lists
connect to fields with the same name, such as the seeds of two KSamplers, the second is `seed_2`,
the third `seed_3`, and so on. Deadline Cloud monitor shows the same names.

With more than one list, the values are in the order of the inputs where the lists meet: the
fields of the node they meet at, such as KSampler's **seed** before its **cfg**, or Combine Values'
inputs, **a** before **b**. A node's fields, such as **seed**, come before the inputs that only
take a connection, such as **positive**. So seeds on KSampler's **seed** and prompts that reach its
**positive** through CLIP Text Encode give `ComfyUI_seed-1_text-1_00001_.png`.

The `_00001_` counter is ComfyUI's own, counted for each prefix, so each value's first image ends
in `_00001_`.

A Save node that none of the lists reach, such as a Save Image for an image that every value
shares, saves once, as it does in a local **Run**. The job's first task saves it, with ComfyUI's
own name, such as `ComfyUI_00001_.png`, and the other tasks skip it.

## Submit and follow the tasks

Submit as usual, with **Submit to Deadline Cloud** next to **Run** or from the **Deadline Cloud**
panel. You set values only on the nodes; the panel has nothing to set for them. After a quick
submit, the popover's row shows **Submitted** and the job ID, with **Copy job ID**, and a message
says `Submitted ComfyUI - seed-cfg-sweep.`, as for any job.

In Deadline Cloud monitor, the job's `RunWorkflow` step lists one task for each value or
combination, such as 12 tasks for the Combine Values example. While a task runs, its status
message says which values it renders, such as `Running the workflow with seed=1, cfg=5.0`. Each
task's parameters have the same names and values as its file names:

| List | Task parameters in Deadline Cloud monitor |
|---|---|
| Int Values and Float Values | `seed=1, cfg=5.0` |
| Text Values or Create List | `text=2`, the item's number |
| Load Image (from Folder) | `image=shoe`, the image's file name without its extension |

Numbers show as the file names write them, such as `cfg=5.0` and
`seed=18446744073709551615`. For a folder of more than 1,024 images, Deadline Cloud monitor shows
each image's number, from 1, and the file names still have the image's name.

Download the outputs with Deadline Cloud monitor or `deadline job download-output`, as for any
job.

## Workers don't need the nodes

Before a task runs, the job replaces each value node with a core Create List that holds the task's
value, and connects the fields after Combine Values straight to those values. For example, the
task with
`seed=3, cfg=5.0` runs the workflow with 3 reaching KSampler's **seed** and 5.0 its **cfg**, and
with no Int Values, Float Values or Combine Values left in it. A Create List keeps only the task's
item. Workers only need what the workflow needs without these nodes.

Each value reaches its field through a connection, on the worker as in a local **Run**, so a value
that the field doesn't take, such as a seed of -5, renders or fails the same way in both.

A Load Image (from Folder) loads a folder that holds only the task's image, so the worker loads
it as a local **Run** does, turned the same way by its EXIF orientation. The worker makes that
folder in its own session folder, not in your input folder: the job only reads the input folder,
even when it's on shared storage.

## Limits

A job can have up to:

- **10,000 tasks.** Combine Values multiplies: 100 seeds with 100 cfg values is 10,000 tasks.
- **16 lists.** Deadline Cloud allows 16 task parameters in a step, and each list is one.
- **1,024 values in a list**, unless they're an even range of whole numbers. An Int Values
  **Range**, Text Values, Create List and Load Image (from Folder) number their values in a range,
  so they can have more. Float Values, and an Int Values **List**, can have up to 1,024.
- **1,024 tasks for lists matched one to one**, unless each list's values in those tasks are an
  even range of whole numbers, such as two Int Values ranges of the same length. A shorter list
  repeats its last value, so it isn't an even range: seeds 1 to 2,000 matched with 3 cfg values
  are over the limit. Lists that meet only through Combine Values don't have this limit.

Over a limit, the panel shows this under **Job name**, the quick submit popover shows it too, and
**Submit** stays off:

```text
This job is over Deadline Cloud's limits: at most 10,000 tasks and 16 lists, and 1,024 values in a list. Use fewer values or lists.
```

Use fewer values, or split the sweep into more than one job. A local **Run** still runs every
value, and adds the values to the file names. Its own limit is higher: each value node makes up to
100,000 values, and Combine Values up to 100,000 combinations.

The value nodes vary whole numbers, decimal numbers and text. They don't vary a dropdown, such as
KSampler's **sampler_name** or Load Checkpoint's **ckpt_name**.

## When the job runs as one task

A workflow without Combine Values runs as one task, with every value in it, when its lists can't
be split into tasks that render exactly what a local **Run** does. That happens when:

- the lists are in branches of the workflow that never meet, and the branches' Save nodes save a
  different number of times
- a node takes the whole list at once, such as one that makes a batch or a video from a list of
  images. Create List is the exception.
- another node outputs a list, such as a custom node's, or a Create List of lists
- the folder of a Load Image (from Folder) can't be attached: it isn't in ComfyUI's input
  directory, it's a link that leads outside it, it has no images the job can attach, or it has
  more than 10,000 files
- a Load Image (from Folder) folder with images that link outside the input folder is matched one
  to one with another list. Without those images, the job's tasks would pair the other images
  with different values than a local **Run** does.

The panel then shows this warning under **Job name**, and the quick submit popover counts it:

```text
This job runs as one task, because its lists can't be split into tasks that match a local Run. To get a task for each value, connect the lists so they meet at one node, or through Combine Values.
```

In this one task, ComfyUI on the worker renders every value, as a local **Run** does. The value
nodes are still replaced, with core Create List nodes that hold the same values, so workers don't
need them. No values are added to file names, locally or on the farm, so the outputs have
ComfyUI's own names, such as `ComfyUI_00001_.png` to `ComfyUI_00012_.png`.

A workflow with Combine Values can't run as one task, since core nodes can't make its
combinations, so the panel refuses it and **Submit** stays off:

```text
Deadline Cloud can't split this workflow's lists into tasks. Connect the lists so they meet at one node, or through Combine Values.
```

A [custom job template](../README.md#configuration) whose task script doesn't have the
`TASK_VALUES = {}` line, or whose step already has task parameters, can't split lists. The job
runs as one task, with this warning:

```text
This job template can't split lists into tasks, so the job runs as one task. Use the extension's job template to get a task for each value.
```

That task still names each output as a local **Run** does, such as `ComfyUI_seed-1_00001_.png`.
A workflow with Combine Values can't be submitted with such a template. See
[Troubleshooting](#troubleshooting).

## Troubleshooting

Messages in the panel show under **Job name**; the quick submit popover shows refusals as its note,
and counts warnings, as in `1 warning in Additional settings.` Numbers such as `#12` are node IDs
in the workflow.

### On a value node

The node's line shows these, and a local **Run** fails with them. When you submit, the panel shows
the same message after the node's title and ID, as in `Int Values #12: '1.5' isn't a valid value.`,
and **Submit** stays off.

| Message | Causes and what to do |
|---|---|
| `Type at least one value` | **values** is empty, or has only commas or blank lines. Type the values, or remove the node. |
| `'1.5' isn't a valid value` | Int Values: an item isn't a whole number, or is outside -9223372036854775808 to 18446744073709551615. Float Values: an item isn't a number. Use Float Values for decimal numbers, or fix the item. |
| `'1' is repeated` | A value is in the list twice, such as `1, 2, 1`, or `5, 5.0` in Float Values. Remove one. |
| `More than 100,000 values` | Use a shorter range, a bigger **step**, or fewer values. Combine Values' preview shows its count instead, such as `400 × 400 = 160,000 combinations`, and a local **Run** fails on it with `More than 100,000 combinations`. |
| `Check the node's settings` | A field has a value the node doesn't take, such as a **step** of 0, from a workflow edited by hand or made through ComfyUI's API. Set the node's fields again in ComfyUI. |

### When you submit

| Message | Causes and what to do |
|---|---|
| `Your lists are matched one to one (first with first, second with second), not in every combination. …` | A warning: two or more lists meet without Combine Values. To render every combination, connect them through [Combine Values](#combine-values). If you meant to match them one to one, submit as it is. See [How lists combine](#how-lists-combine). |
| `This job runs as one task, because its lists can't be split into tasks that match a local Run. …` | A warning: see [When the job runs as one task](#when-the-job-runs-as-one-task) for the causes. Connect the lists so they meet at one node, or through Combine Values. |
| `This job template can't split lists into tasks, so the job runs as one task. …` | A warning: the [custom job template](../README.md#configuration) can't split lists. Base it on the extension's `comfy_cli_job_template.yaml`, or submit with the extension's template. |
| `This job is over Deadline Cloud's limits: at most 10,000 tasks and 16 lists, and 1,024 values in a list. …` | Submit stays off. The job has more than 10,000 tasks or 16 lists, a Float Values or Int Values **List** has more than 1,024 values, or lists matched one to one make more than 1,024 tasks. See [Limits](#limits). |
| `Deadline Cloud can't split this workflow's lists into tasks. …` | Submit stays off. A Combine Values is in a workflow that [runs as one task](#when-the-job-runs-as-one-task); the same list reaches a node both directly and through Combine Values; a Combine Values feeds only nodes that don't reach a Save node; or a field of a value node, such as **start**, is connected to another node. Fix the connections, or type the value node's fields on it. |
| `This job template can't split lists into tasks. Use the extension's job template to get a task for each value.` | Submit stays off. A workflow with Combine Values needs a job template that splits lists. Submit with the extension's template. |
| `Entries in the folder 'products' that link outside ComfyUI's input folder aren't attached: shoe.png.` | Those images are links to files outside the input directory. A local **Run** still renders them, but the job runs only the folder's other images, or runs as one task when the folder is matched one to one with another list. To render them on the farm, copy the images into the folder. |

### In a task's log

| Message | Causes and what to do |
|---|---|
| `This task's values don't match its workflow. Submit the workflow again from ComfyUI's Deadline Cloud panel.` | The job bundle was edited, or the workflow was submitted some other way, such as with the job template and a workflow file, without the submitter preparing it. Submit it from ComfyUI, with **Submit to Deadline Cloud** or the **Deadline Cloud** panel. |
| `This task's image isn't in the job's input files: products/shoe.png` | The worker didn't get the task's image with the job's input files. Check that the image is under **Advanced settings > Attachments**, and submit again. |
