## 0.3.0 (2026-12-28)

### Features
* You can now choose the AWS profile from an **AWS profile** select at the top of **Job submission settings**. The profile you pick becomes the default for the Deadline Cloud CLI and the other submitters. The panel also stops saving farm and queue settings into the wrong profile, and stops submitting with the wrong credentials, when the profile changes while the panel is open. (#78)
* When the Deadline Cloud submitter installer has a newer version of Deadline Cloud for ComfyUI, the panel shows a notice at the top. The notice links to the release notes and the installer download. (#77)
* Before you submit, the panel now warns you if no output in the workflow saves files into ComfyUI's output folder, for example when the workflow ends only in preview nodes. Without this warning, tasks failed only after the whole workflow had rendered. (#69)

### Bug Fixes
* Models named inside nested inputs are now attached to the job and checked for warnings. This includes each LoRA in rgthree's Power Lora Loader and each line of a Text Values node. Before, these LoRAs were silently skipped on workers and renders were missing them. LoRAs that are switched off or set to strength 0 are not attached. (#75)
* Jobs no longer fail validation when a custom node pack registers a model folder inside an attached one, such as Impact Subpack's `ultralytics/bbox`. These nested folders are now mapped on the worker. (#71)
* Jobs no longer fail validation on workers when a workflow holds a widget value of the wrong type, for example after a node gained or lost a widget. Each value is sent the way your local ComfyUI reads it, so the job runs the same thing as a local **Run**. (#70)
* When you submit from Windows, model names in subfolders are now written with `/` in the job's workflow. Before, Linux workers rejected names written with `\` before any node ran. (#68)
* The upload approval's **Continue** button is now named **OK**, to match the message that says "Press OK to approve." (#79)
## 0.2.0 (2026-12-21)

### Features
* Workflows that build lists with the core Create List or Load Image (from Folder) nodes now run one Deadline Cloud task per item instead of one task for the whole workflow. Tasks run in parallel and retry on their own, and output files have the item in their names, the same as a local Run. You don't have to turn anything on. (#59)
* Added the Int Values, Float Values, Text Values and Combine Values nodes in the Deadline Cloud category. Use them to run a workflow across different seeds, settings or prompts, or every combination of them. Each value or combination runs as its own task, and output file names include the values (for example `ComfyUI_seed-1_cfg-5.0_00001_.png`). Workers don't need these nodes installed. (#63)
* When several lists feed a workflow without a Combine Values node, the panel and the quick submit popover now tell you that the lists are matched one to one. (#63)

### Bug Fixes
* Fixed queue lookups, queue parameters, storage profiles and job submission going to your AWS profile's region instead of the selected farm's region. Picking a farm in a different region now works. (#60)
## 0.1.2 (2026-12-14)

### Bug Fixes
* Fixed a bug where submitting a workflow that uses local models failed with "Hidden parameters \"ComfyModelRoot0\" ... are missing values" on Deadline Cloud 0.61.0. These submissions now pass validation and keep their mapped model paths. (#55)
* Unchanged models no longer get hashed again on every submission. Models are now attached at their original paths, so cached hashes are reused across submissions and when you switch workflows. This makes repeat submissions faster. (#53)
## 0.1.1 (2026-12-04)

### Features

* Initial AWS Deadline Cloud submitter for ComfyUI.
* Linux x86_64, Windows x64 and macOS Apple Silicon submitter installers.
