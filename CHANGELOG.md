## 0.1.2 (2026-12-14)

### Bug Fixes
* Fixed a bug where submitting a workflow that uses local models failed with "Hidden parameters \"ComfyModelRoot0\" ... are missing values" on Deadline Cloud 0.61.0. These submissions now pass validation and keep their mapped model paths. (#55)
* Unchanged models no longer get hashed again on every submission. Models are now attached at their original paths, so cached hashes are reused across submissions and when you switch workflows. This makes repeat submissions faster. (#53)
## 0.1.1 (2026-12-04)

### Features

* Initial AWS Deadline Cloud submitter for ComfyUI.
* Linux x86_64, Windows x64 and macOS Apple Silicon submitter installers.
