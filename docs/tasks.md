# Run lists as tasks

The extension adds three nodes for running a workflow with different values, such as seeds, cfg
values or prompts: **Int Values**, **Float Values** and **Text Values**. Each one outputs a list.
When you click **Run**, ComfyUI runs the workflow for every value, as it does with any list. When
you submit to Deadline Cloud, each value runs as its own task in the job's `RunWorkflow` step.

Two core ComfyUI nodes output lists that run as tasks the same way: **Create List**, with the
items wired into it, and **Load Image (from Folder)**, with the images in a folder.

The farm renders what a local **Run** renders, split into tasks, with the same output file names.
If you already have workflows with Create List or Load Image (from Folder), their jobs now have a
task for each item, and their output file names have the item in them, locally too. See
[Output file names](#output-file-names).

- [Before you start](#before-you-start)
- [Add the nodes](#add-the-nodes)
- [Int Values](#int-values)
- [Float Values](#float-values)
- [Text Values](#text-values)
- [Render a list of prompts as tasks](#render-a-list-of-prompts-as-tasks)
- [Render each image in a folder as a task](#render-each-image-in-a-folder-as-a-task)
- [What tasks mean for a job](#what-tasks-mean-for-a-job)
- [How lists combine](#how-lists-combine)
- [Create List and Load Image (from Folder)](#create-list-and-load-image-from-folder)
- [Run locally first](#run-locally-first)
- [Output file names](#output-file-names)
- [Submit and follow the tasks](#submit-and-follow-the-tasks)
- [Workers don't need the nodes](#workers-dont-need-the-nodes)
- [Limits](#limits)
- [When the job runs as one task](#when-the-job-runs-as-one-task)
- [Troubleshooting](#troubleshooting)

## Before you start

- Lists run as tasks with the extension's job template, which every submission uses unless your
  studio set up a [custom job template](configuration.md#custom-job-templates). There's nothing
  to turn on, in the panel or on the queue.
- Int Values, Float Values and Text Values come with the extension, in the **Deadline Cloud**
  category. Only the machine you submit from needs them:
  [workers don't](#workers-dont-need-the-nodes).
- Create List and Load Image (from Folder) are core nodes of ComfyUI 0.45 and later, the versions
  the extension supports. The workers need them too, and Create List even for a workflow with only
  value nodes, since the job turns each value node into a Create List. The `comfy` conda package
  has them, and [other workers](job-reference.md#workers) need ComfyUI 0.45 or later.
- Each task renders the whole workflow, so a job with more values uses more worker time. See
  [What tasks mean for a job](#what-tasks-mean-for-a-job).

## Add the nodes

1. Double-click an empty part of the canvas, and type `values`. The three nodes are in the
   **Deadline Cloud** category.

   <img src="images/values-node-search.png" width="896" alt="ComfyUI's node search for values, listing Int Values, Text Values and Float Values first, each in the Deadline Cloud category with its description.">
2. Choose the node you want. ComfyUI adds it where you double-clicked.
3. Connect its output to the field you want to vary, such as KSampler's **seed**. Drag the output
   onto the field itself: ComfyUI turns the field into an input.

Each node shows a line under its fields with what it makes, such as `4 values: 1, 2, 3, 4`, and
updates it as you change them. A list of more than 7 values shows its first three values and its
last, such as `100 values: 1, 2, 3, …, 100`. When the values aren't valid, the line says what's
wrong, in red, such as `'42' is repeated`. See [Troubleshooting](#troubleshooting).

## Int Values

Whole numbers, for fields such as **seed**, **steps**, **width** or **batch_size**. Its **INT**
output connects to any whole-number field.

This renders one prompt with 4 seeds, as 4 tasks, starting from a text-to-image workflow, such as
ComfyUI's default workflow.

1. Add an **Int Values** node. It starts in **Range** mode, from **start** 1 to **end** 4 in steps
   of 1, so its line shows `4 values: 1, 2, 3, 4`.
2. Connect its **INT** output to the KSampler's **seed**. The KSampler's **seed** and
   **control after generate** fields are grayed out, since the seeds now come from Int Values.

   <img src="images/values-int-values.png" width="698" alt="An Int Values node in Range mode, from start 1 to end 4 in steps of 1, with the line 4 values: 1, 2, 3, 4, connected to the seed input of a KSampler.">
3. Click **Run**. ComfyUI renders the 4 seeds and saves `ComfyUI_seed-1_00001_.png` to
   `ComfyUI_seed-4_00001_.png`.
4. Click **Submit to Deadline Cloud** next to **Run**, and click **Submit**, as for any job.
5. In [Deadline Cloud monitor][monitor], open the job. Its `RunWorkflow` step has 4 tasks,
   `seed=1` to `seed=4`. When the job finishes, its outputs have the same file names as the local
   **Run**'s.

**mode** chooses how you give the values. The node shows only the fields of the mode you choose.

- **Range**: from **start** to **end**, in steps of **step**, which is 1 or more. The end is
  included when a step lands on it: start 1, end 10, step 4 gives 1, 5 and 9. When **start** is
  more than **end**, the range counts down: start 4, end 1, step 1 gives 4, 3, 2 and 1.
- **List**: the whole numbers in **values**, separated by commas, such as `42, 1234, 9001`
  (`3 values: 42, 1234, 9001`). Spaces around the commas don't matter, and empty items are
  skipped, so `1,,2` is 1 and 2.

Each value can be in the list only once: `42, 7, 42` shows `'42' is repeated`, since two tasks
with the same value would write files with the same names.

Int Values takes any seed that KSampler does, up to 18446744073709551615, and negative numbers
too. Like KSampler's own **seed** field, **start**, **end** and **step** are exact up to
9007199254740991, so type bigger seeds in **List** mode.

## Float Values

Decimal numbers, for fields such as **cfg** or **denoise**. Its **FLOAT** output connects to any
decimal field. It has the same two modes as Int Values.

This renders one prompt with three cfg values, as three tasks, starting from a text-to-image
workflow, such as ComfyUI's default workflow.

1. Add a **Float Values** node, and set its **mode** to **List**.
2. Type `5, 6.5, 8` in **values**. The line shows `3 values: 5.0, 6.5, 8.0`.
3. Connect its **FLOAT** output to the KSampler's **cfg**.
4. Set the KSampler's **control after generate** to **fixed**, so the job renders with the seed
   that your local **Run** used.
5. Click **Run**. ComfyUI saves `ComfyUI_cfg-5.0_00001_.png`, `ComfyUI_cfg-6.5_00001_.png` and
   `ComfyUI_cfg-8.0_00001_.png`.
6. Submit the workflow. Its `RunWorkflow` step has three tasks, `cfg=5.0`, `cfg=6.5` and
   `cfg=8.0`.

The modes:

- **Range**, the default: start 5.0, end 8.0, step 0.5 gives
  `7 values: 5.0, 5.5, 6.0, 6.5, 7.0, 7.5, 8.0`. **step** is more than 0, the end is included
  when a step lands on it, and the range counts down when **start** is more than **end**, as for
  Int Values. Every value is exact: the range doesn't pick up rounding errors as it adds up the
  steps, so start 0.0, end 0.3, step 0.1 gives 0.0, 0.1, 0.2 and 0.3, not
  0.30000000000000004.
- **List**: the numbers in **values**, separated by commas, as for Int Values.

The **start**, **end** and **step** fields go in hundredths and show two decimals, such as `5.00`.
For finer values, such as `0.005`, use **List** mode.

A float value always shows at least one decimal, so 5 shows as `5.0`: in the node's line, in file
names (`cfg-5.0`) and in Deadline Cloud monitor (`cfg=5.0`). So `5` and `5.0` are the same value,
and `5, 5.0` shows `'5.0' is repeated`.

## Text Values

Text, such as prompts, one value per line in its **values** box. Its **STRING** output connects to
a text field, such as CLIP Text Encode's **text**. Commas don't separate values, so a prompt can
have commas in it.

This renders three prompts as three tasks, starting from a text-to-image workflow, such as
ComfyUI's default workflow.

1. Add a **Text Values** node, and type the prompts in its **values** box, one on each line:

   ```text
   a red sports car, studio lighting, 35mm photo
   a red sports car, rainy street at night, neon reflections
   a red sports car, desert road, golden hour, wide shot
   ```

   The line under the box shows `3 values: lines 1–3`.
2. Connect its **STRING** output to the **text** of the CLIP Text Encode that makes the positive
   prompt.

   <img src="images/values-text-values.png" width="1218" alt="A Text Values node with three prompts about a red sports car, one on each line, and the line 3 values: lines 1–3, connected to the text input of the positive CLIP Text Encode, next to a KSampler with control after generate set to fixed.">
3. Set the KSampler's **control after generate** to **fixed**, so the job renders with the seed
   that your local **Run** used.
4. Click **Run**. ComfyUI renders the three prompts and saves `ComfyUI_text-1_00001_.png`,
   `ComfyUI_text-2_00001_.png` and `ComfyUI_text-3_00001_.png`.
5. Submit the workflow. Its `RunWorkflow` step has three tasks, `text=1`, `text=2` and `text=3`.

File names and Deadline Cloud monitor show each value's line number, not its text, which would make
long file names. Blank lines are skipped, and don't count, so the lines are numbered from 1 without
gaps. Each line keeps its own spaces.

## Render a list of prompts as tasks

[Text Values](#text-values) is the quickest way to render a list of prompts. With core nodes alone,
a Create List does the same. This renders three prompts as three tasks, starting from a
text-to-image workflow, such as ComfyUI's default workflow.

1. Add a **Text (Multiline)** node for each prompt: double-click an empty part of the canvas,
   search for `Text (Multiline)`, and type the prompt in it.
2. Add a **Create List** node, and connect each Text node's output to it. Create List adds an
   input each time you connect one, and lists the items in the order of its inputs.
3. Connect Create List's **list** output to the **text** of the CLIP Text Encode that makes the
   positive prompt.

   <img src="images/tasks-create-list.png" alt="Three Text (Multiline) nodes, each with a prompt about a red fox, connected to the inputs of a Create List, whose list output is connected to the positive CLIP Text Encode, next to a KSampler with control after generate set to fixed.">
4. Set the KSampler's **control after generate** to **fixed**, so the job renders with the seed
   that your local **Run** used. With **randomize**, ComfyUI picks a new seed after each **Run**.
5. Click **Run**. ComfyUI renders the three prompts and saves `ComfyUI_text-1_00001_.png`,
   `ComfyUI_text-2_00001_.png` and `ComfyUI_text-3_00001_.png`.
6. Click **Submit to Deadline Cloud** next to **Run**, and click **Submit**, as for any job.
7. In [Deadline Cloud monitor][monitor], open the job. Its `RunWorkflow` step has three tasks,
   `text=1`, `text=2` and `text=3`, which run in parallel when the queue has the workers.
8. When the job finishes, [download its outputs][download]. They have the same file names as the
   local **Run**'s.

To render one prompt with several seeds instead, use [Int Values](#int-values), or connect **Int**
nodes to a Create List, and the list to the KSampler's **seed**. With Create List, the tasks are
then `seed=1`, `seed=2` and so on, and the files `ComfyUI_seed-1_00001_.png` and so on.

[monitor]: https://docs.aws.amazon.com/deadline-cloud/latest/userguide/working-with-deadline-monitor.html
[download]: https://docs.aws.amazon.com/deadline-cloud/latest/userguide/download-finished-output.html

## Render each image in a folder as a task

This upscales every image in a folder, with a task for each image.

1. Put the images in a folder in ComfyUI's input directory, such as `input/products`. Load Image
   (from Folder) loads PNG, JPEG and WebP images. If ComfyUI is already open, reload the page so
   the new folder appears in the node's list.
2. Add a **Load Image (from Folder)** node, and choose `products` in its **folder**.
3. Connect its output to an **Upscale Image By** node's **image**, and that node's output to a
   **Save Image** node's **images**.
4. Click **Run**. ComfyUI saves a file for each image, named after it, such as
   `ComfyUI_image-shoe_00001_.png` for `shoe.png`.
5. Submit the workflow. The submitter attaches the folder's images to the job, and the
   `RunWorkflow` step has a task for each image, such as `image=shoe`.

The job attaches the images that were in the folder when the panel read the workflow. If you add
images to the folder after that, click **Read the workflow again**, the arrows at the top of the
**Deadline Cloud** panel, before you submit. Otherwise the job doesn't render them, and says so
when you submit.

The job only reads your input folder, even when it's on shared storage. Other input files that
the workflow loads, such as a **Load Image** node's image, are attached and load as usual, in every
task.

## What tasks mean for a job

Each task runs the whole workflow once, with its own values. A job with 12 tasks renders 12 times,
so it uses about 12 times the worker time of one render, whether the tasks run one after another
on one worker or side by side on 12. More workers finish the job sooner; they don't make it
cheaper. To keep the cost of a large job down, try a few values first.

Tasks run in parallel on as many workers as the queue's fleets provide. To limit how many workers
the job uses at once, set **Maximum worker count** under **Job Properties** in the panel. Each
worker starts ComfyUI once and runs task after task with it, so a worker's first task, which also
loads the models, takes longer than the rest.

Each task fails and retries on its own. **Maximum retries per task** applies to each task, and
**Maximum failed tasks count** to the job. When a task fails, you can requeue just that task in
Deadline Cloud monitor, without rendering the other values again.

## How lists combine

When two or more lists meet, ComfyUI matches them one to one: first with first, second with
second. They can meet at one node, such as seeds on KSampler's **seed** and cfg values on its
**cfg**, or through nodes in between, such as prompts that reach KSampler's **positive** through
CLIP Text Encode. When one list is shorter, it repeats its last value. The job does the same, so
it renders what a local **Run** renders.

For example, a Create List of 4 seeds on KSampler's **seed**, and a Create List of 3 prompts that
reaches its **positive** through CLIP Text Encode, give 4 tasks, not 12:

| Task | seed | text | Output file |
|---|---|---|---|
| 1 | Item 1 | Item 1 | `ComfyUI_seed-1_text-1_00001_.png` |
| 2 | Item 2 | Item 2 | `ComfyUI_seed-2_text-2_00001_.png` |
| 3 | Item 3 | Item 3 | `ComfyUI_seed-3_text-3_00001_.png` |
| 4 | Item 4 | Item 3, the last prompt again | `ComfyUI_seed-4_text-3_00001_.png` |

Value nodes combine the same way. An Int Values of seeds 1 to 4 on KSampler's **seed**, and a Text
Values of 3 prompts on CLIP Text Encode's **text**, give the same 4 tasks and file names.

## Create List and Load Image (from Folder)

- **Create List**: each item wired into it is one task. Its file names and Deadline Cloud monitor
  show the item's number, from 1, not its value. Three prompts in a Create List on CLIP Text
  Encode's **text** give `ComfyUI_text-1_00001_.png`, `ComfyUI_text-2_00001_.png` and
  `ComfyUI_text-3_00001_.png`.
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

Each task's Load Image (from Folder) loads a folder that holds only the task's image, so the worker
loads it as a local **Run** does. The worker makes that folder in its own session folder, not in
your input folder: the job only reads the input folder, even when it's on shared storage.

An image in the folder that links to a file outside ComfyUI's input folder isn't attached to the
job, and the panel warns about it. A local **Run** still renders it and names it like the others,
and the job renders the rest. For a folder `mixed` with `a.png`, `c.png` and `out.png`, a link
outside, and a Save Image whose **filename_prefix** is `mixed`, a local **Run** saves
`mixed_image-a_00001_.png`, `mixed_image-c_00001_.png` and `mixed_image-out_00001_.png`, and the
job runs 2 tasks, for `a` and `c`. When such a folder is matched one to one with another list, the
job [runs as one task](#when-the-job-runs-as-one-task) instead.

## Run locally first

Click **Run** to render every value on this machine before you submit. It's one queued run that
saves an image for each value.

A local **Run** names its files the same way the farm does, so you can compare a local render with
the job's outputs by file name. The job renders the workflow as it is when you submit, so set
**control after generate** to **fixed** on each seed you want to compare: with **randomize**,
ComfyUI picks a new seed after each **Run**. When you click **Run**, the extension adds each run's
values to every Save node's **filename_prefix**, as a task does. It changes only the queued run,
not your workflow. Create List and Load Image (from Folder) workflows that you made before get
these names too: a folder's images get names such as `ComfyUI_image-shoe_00001_.png`, where they
used to be numbered `ComfyUI_00001_.png`, `ComfyUI_00002_.png` and so on.

A workflow whose lists [can't be split into tasks](#when-the-job-runs-as-one-task) keeps ComfyUI's
own names, locally and on the farm, and so does a local **Run** of more than 10,000 values.

The extension names the outputs of every run queued to this ComfyUI whose lists split into tasks,
including runs that other tools queue through ComfyUI's API.

## Output file names

Each task adds its values to the **filename_prefix** of every Save node that a list reaches, such
as Save Image or Save Video, so tasks never overwrite each other's outputs. Each value is `_`, the
list's name, `-` and the value:

| List | Added to the prefix | Example |
|---|---|---|
| Int Values or Float Values | The value | `ComfyUI_seed-1_cfg-6.5_00001_.png` |
| Text Values | The value's line number | `ComfyUI_text-2_00001_.png` |
| Create List | The item's number, from 1 | `ComfyUI_text-2_00001_.png` |
| Load Image (from Folder) | The image's file name, without its extension | `ComfyUI_image-shoe_00001_.png` |

A list's name is the field it connects to, such as KSampler's `seed` or `cfg`, CLIP Text Encode's
`text` or Upscale Image By's `image`. A Load Image (from Folder) connected straight to Save Image's
**images** gives `ComfyUI_images-shoe_00001_.png`. Renaming a node doesn't change the name. A list
that connects to more than one field takes the name of the first, in the workflow's order. When two
lists connect to fields with the same name, such as the seeds of two KSamplers, the second is
`seed_2`, the third `seed_3`, and so on. Deadline Cloud monitor shows the same names.

With more than one list, the values are in the order of the inputs where the lists meet: the
fields of the node they meet at, such as KSampler's **seed** before its **cfg**. A node's fields,
such as **seed**, come before the inputs that only take a connection, such as **positive**. So
seeds on KSampler's **seed** and prompts that reach its **positive** through CLIP Text Encode give
`ComfyUI_seed-1_text-1_00001_.png`.

The `_00001_` counter is ComfyUI's own, counted for each prefix, so each value's first image ends
in `_00001_`.

A file name can be at most 255 bytes. When a task's values would add more than 100 bytes to it,
such as a long image name, one in a script whose letters take more than one byte each, or long
numbers in fields with long names, the task adds the values' numbers instead, from 1, in the same
order: the second image of a folder gives `ComfyUI_items-2_00001_.png`, and the first value of each
of three lists gives `ComfyUI_items-1-1-1_00001_.png`. A local **Run** names that run's files the
same way, and the task's log says which lists the numbers are for, such as
`Output files end in _items-2, for image.` A Text Values line, however long, adds only its number.

A Save node that none of the lists reach, such as a Save Image for an image that every value
shares, saves once, as it does in a local **Run**. The job's first task saves it, with ComfyUI's
own name, such as `ComfyUI_00001_.png`, and the other tasks skip it.

## Submit and follow the tasks

Submit as usual, with **Submit to Deadline Cloud** next to **Run** or from the **Deadline Cloud**
panel. You set values only on the nodes: the panel has nothing to set for them, and the popover
shows the job's name and ID, as for any job.

In Deadline Cloud monitor, the job's `RunWorkflow` step lists one task for each value, such as 4
tasks for the Int Values example. While a task runs, its status message says which values it
renders, such as `Running the workflow with seed=1, cfg=5.0`. Each task's parameters have the same
names and values as its file names:

| List | Task parameters in Deadline Cloud monitor |
|---|---|
| Int Values and Float Values | `seed=1` and `cfg=5.0`, the values |
| Text Values or Create List | `text=2`, the line's or the item's number |
| Load Image (from Folder) | `image=shoe`, the image's file name without its extension |

Numbers show as the file names write them, such as `cfg=5.0` and `seed=18446744073709551615`. For
a folder of more than 1,024 images, Deadline Cloud monitor shows each image's number, from 1, and
the file names still have the image's name.

Download the outputs with Deadline Cloud monitor or `deadline job download-output`, as for any
job.

## Workers don't need the nodes

Before a task runs, the job replaces each value node with a core Create List that holds the task's
value. For example, the task with `seed=3` runs the workflow with 3 reaching KSampler's **seed**,
and with no Int Values left in it. A job that runs as one task replaces each value node with a
Create List of all its values. Workers only need what the workflow needs without these nodes, so
the job doesn't attach this extension as a custom node pack, and
**Advanced settings > Attachments** doesn't list it.

Each value reaches its field through a connection, on the worker as in a local **Run**, so a value
that the field doesn't take, such as a seed of -5, renders or fails the same way in both.

To replace a value node, the submitter needs its values before the workflow runs. So type the
fields that a value node's mode uses, such as **start**, **end** and **step**, or **values**, on
the node itself. When one is connected to another node, the panel names the node, as in
`Int Values #5: a field it uses is connected to another node, …`, and **Submit** stays off. See
[Troubleshooting](#troubleshooting).

## Limits

A job can have up to:

- **10,000 tasks.**
- **16 lists.** Deadline Cloud allows 16 task parameters in a step, and each list is one.
- **1,024 values in a list**, unless they're an even range of whole numbers. An Int Values
  **Range** is one, and Text Values, Create List and Load Image (from Folder) number their values
  in a range, so on its own each of these can have more. Float Values can have up to 1,024. So
  can Int Values when its numbers aren't evenly spaced, or when one is bigger than
  9,007,199,254,740,992 or smaller than -9,007,199,254,740,992: Deadline Cloud keeps decimal
  numbers, and whole numbers that big, as text, and lists at most 1,024 text values. Lists matched
  one to one can make up to 1,024 tasks, unless each list's values in those tasks are an even
  range too, such as two Int Values ranges of the same length. A shorter list repeats its last
  value, so it isn't: a folder of 2,000 images matched with a Create List of 3 prompts is over the
  limit.

Over a limit, the panel shows this under **Job name**, the quick submit popover shows it too, and
**Submit** stays off:

```text
This job is over Deadline Cloud's limits: at most 10,000 tasks and 16 lists, and 1,024 values in a list. Use fewer values or lists.
```

<img src="images/tasks-over-the-limits.png" width="620" alt="The quick submit popover for a folder of 2,000 images matched with a Create List of 3 scale values, showing that the job is over Deadline Cloud's limits, with Submit turned off.">

Use fewer values, or split the work into more than one job. A local **Run** still renders every
value, and adds the values to the file names, up to 10,000 values.

A value node makes at most 100,000 values, locally too. Over that, its line shows
`More than 100,000 values`, and the workflow can't run or be submitted.

The value nodes vary whole numbers, decimal numbers and text. They don't vary a dropdown, such as
KSampler's **sampler_name** or Load Checkpoint's **ckpt_name**.

## When the job runs as one task

A workflow runs as one task, with every value in it, when its lists can't be split into tasks that
render exactly what a local **Run** does. That happens when:

- the lists are in branches of the workflow that never meet, and the branches' Save nodes save a
  different number of times
- a node takes the whole list at once, such as one that makes a batch or a video from a list of
  images
- another node outputs a list, such as a custom node's, or a Create List of lists
- the folder of a Load Image (from Folder) can't be attached: it isn't in ComfyUI's input
  directory, it's a link that leads outside it, it has no images the job can attach, or it has
  more than 10,000 files
- a Load Image (from Folder) folder with images that the job doesn't attach, such as images that
  link outside the input folder, is matched one to one with another list. Without those images,
  the job's tasks would pair the other images with different values than a local **Run** does.

The panel then shows this warning under **Job name**, and the quick submit popover counts it:

```text
This job runs as one task, because its lists can't be split into tasks that match a local Run. To get a task for each value, connect the lists so they meet at one node.
```

<img src="images/tasks-one-task-warning.png" width="438" alt="The Deadline Cloud panel with the job name ComfyUI - fox prompts and, under it, the warning that the job runs as one task.">

In this one task, ComfyUI on the worker renders every value, as a local **Run** does. The value
nodes are still replaced, with Create Lists of all their values, so workers don't need them. No
values are added to file names, locally or on the farm, so the outputs have ComfyUI's own names,
such as `ComfyUI_00001_.png` to `ComfyUI_00012_.png`.

A [custom job template](configuration.md#custom-job-templates) whose task script doesn't have the
`TASK_VALUES = {}` line, or whose step already has task parameters, can't split lists. The job
runs the lists whole, in one task, with this warning:

```text
This job template can't split lists into tasks, so the job runs as one task. Use the extension's job template to get a task for each value.
```

That task still names each output as a local **Run** does, such as `ComfyUI_text-1_00001_.png`,
unless a list is a Load Image (from Folder): the worker loads the folder in the order its own file
system lists it, which needn't be your machine's, so those outputs keep ComfyUI's own names. See
[Troubleshooting](#troubleshooting).

## Troubleshooting

Messages in the panel show under **Job name**. The quick submit popover shows a message that stops
**Submit** as its note, and counts warnings, as in
`This job has 1 warning. See Additional settings.`

A value node whose values aren't valid shows one of these messages in red on its line, and a local
**Run** stops at the node with the same message. When you submit, the panel and the popover show
the message after the node's title and its ID in the workflow, as in
`Int Values #8: '42' is repeated.`, and **Submit** stays off.

<img src="images/values-error.png" width="765" alt="An Int Values node in List mode with the values 42, 7, 42 and the red line '42' is repeated, next to the quick submit popover, which says Int Values #8: '42' is repeated. with Submit turned off.">

| Message | Causes and what to do |
|---|---|
| `Type at least one value` | **values** is empty, or has only commas or blank lines. Type the values, or remove the node. |
| `'1.5' isn't a valid value` | Int Values: an item isn't a whole number, or is outside -9223372036854775808 to 18446744073709551615. Float Values: an item isn't a number. Use Float Values for decimal numbers, or fix the item. |
| `'42' is repeated` | A value is in the list twice, such as `42, 7, 42`, or `5, 5.0` in Float Values. Remove one. |
| `More than 100,000 values` | The node makes more values than it can. Use a shorter range, a bigger **step**, or fewer values. |
| `Check the node's settings` | A field has a value the node doesn't take, such as a **step** of 0, from a workflow edited by hand or made through ComfyUI's API. Set the node's fields again in ComfyUI. |

When you submit:

| Message | Causes and what to do |
|---|---|
| `This job runs as one task, because its lists can't be split into tasks that match a local Run. …` | A warning: see [When the job runs as one task](#when-the-job-runs-as-one-task) for the causes. Connect the lists so they meet at one node. |
| `This job template can't split lists into tasks, so the job runs as one task. …` | A warning: the [custom job template](configuration.md#custom-job-templates) can't split lists. Base it on the extension's `comfy_cli_job_template.yaml`, or submit with the extension's template. |
| `This job is over Deadline Cloud's limits: at most 10,000 tasks and 16 lists, and 1,024 values in a list. …` | **Submit** stays off. The job has more than 10,000 tasks or 16 lists, a Float Values or Int Values list has more than 1,024 values that aren't an even range, or lists matched one to one make more than 1,024 tasks. See [Limits](#limits). |
| `Int Values #5: a field it uses is connected to another node, so Deadline Cloud can't make a task for each value. Type the values on the node.` | **Submit** stays off. A field of the named value node that its mode uses, such as **start** or **values**, is connected to another node, so the node's values aren't known until the workflow runs, and the job can't [replace the node](#workers-dont-need-the-nodes) for the workers. Type the values in the value node's own fields instead. |
| `Entries in the folder 'products' that link outside ComfyUI's input folder aren't attached: shoe.png.` | Those images are links to files outside the input directory. A local **Run** still renders them, but the job runs only the folder's other images, or runs as one task when the folder is matched one to one with another list. To render them on the farm, copy the images into the folder. |
| `Images in the folder 'products' aren't attached, so the job doesn't render them: shoe.png. …` | A warning after you submit. Those images weren't in the job's attachments: they were added to the folder after the panel read the workflow, or you removed them under **Attachments**. The job renders the folder's other images, or runs as one task when the folder is matched one to one with another list. To render them, click **Read the workflow again** at the top of the panel, check **Attachments**, and submit again. |

In a task's log:

| Message | Causes and what to do |
|---|---|
| `This task's values don't match its workflow. Submit the workflow again from ComfyUI's Deadline Cloud panel.` | The job bundle was edited, or the workflow was submitted some other way, without the submitter preparing it, such as with a value node left in it that the worker doesn't have. Submit it from ComfyUI, with **Submit to Deadline Cloud** or the **Deadline Cloud** panel. |
| `This task's image isn't in the job's input files: products/shoe.png` | The worker didn't get the task's image with the job's input files. Check that the image is under **Advanced settings > Attachments**, and submit again. |
| `A Save node's file name prefix is wired from another node, which needs ComfyUI 0.3.35 or later on the worker …` | The worker's ComfyUI can't add the task's values to a prefix that another node makes. Update ComfyUI on the workers, or type the prefix on the Save node. |
