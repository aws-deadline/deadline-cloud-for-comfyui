# Installation

You can install the extension with an installer or from source. The [README](../README.md#install)
covers the usual installer steps. This page has the details.

- [The installers](#the-installers)
  - [Choosing the ComfyUI folder](#choosing-the-comfyui-folder)
  - [Installing without prompts](#installing-without-prompts)
  - [What the installer installs](#what-the-installer-installs)
  - [When the installer needs the Deadline Cloud CLI](#when-the-installer-needs-the-deadline-cloud-cli)
  - [Upgrading](#upgrading)
  - [Uninstalling](#uninstalling)
- [Installing from source](#installing-from-source)

## The installers

| Platform | Installer |
|---|---|
| Linux x86_64 | `DeadlineCloudForComfyUISubmitter-linux-x64-installer.run` |
| Windows x64 | `DeadlineCloudForComfyUISubmitter-windows-x64-installer.exe` |
| macOS on Apple Silicon | `DeadlineCloudForComfyUISubmitter-osx-installer.app` |

Quit ComfyUI before you run an installer, and restart it afterwards. The installers run as your
regular user and don't need administrator rights. The extension isn't part of the Deadline Cloud
submitter installer, which installs the submitters for other applications: use these installers.

The Linux installer is for glibc-based x86_64 systems. Linux on ARM, and musl-based systems such as
Alpine, aren't supported. Make the installer executable before you run it:

```sh
chmod u+x DeadlineCloudForComfyUISubmitter-linux-x64-installer.run
./DeadlineCloudForComfyUISubmitter-linux-x64-installer.run
```

On a Linux machine without a desktop, pass `--mode text` to answer the installer's questions in the
terminal, or install [without prompts](#installing-without-prompts).

### Choosing the ComfyUI folder

The installer asks for the folder whose `custom_nodes` folder ComfyUI loads extensions from:

| How you run ComfyUI | Folder to choose |
|---|---|
| Comfy Desktop | The `ComfyUI` folder inside the build's folder, such as `~/ComfyUI-Installs/ComfyUI/ComfyUI` |
| A git clone or the Windows portable build | The `ComfyUI` folder that contains `main.py` |
| ComfyUI started with `--base-directory` | That folder |

The installer suggests a folder. It's the one this installation already uses, when you upgrade.
Otherwise it's `~/ComfyUI` when that folder has a `custom_nodes` folder, or else the first build
that Comfy Desktop lists, when that build's `ComfyUI/custom_nodes` folder exists. Comfy Desktop
lists its builds in this file:

| Platform | Comfy Desktop's list of builds |
|---|---|
| Linux | `~/.local/share/comfyui-desktop-2/installations.json`, Comfy Desktop's [default data directory](https://github.com/Comfy-Org/Comfy-Desktop/blob/v1.1.10/src/main/lib/paths.ts) |
| macOS | `~/Library/Application Support/Comfy Desktop/installations.json` |
| Windows | `%APPDATA%\Comfy Desktop\installations.json` |

If Comfy Desktop keeps its data somewhere else, choose the folder yourself.

### Installing without prompts

Pass `--mode unattended` and the ComfyUI folder. On Linux, for example:

```sh
./DeadlineCloudForComfyUISubmitter-linux-x64-installer.run \
  --mode unattended --comfyui-directory "$HOME/ComfyUI"
```

`--prefix` sets the installation folder. It's `~/DeadlineCloudForComfyUISubmitter` by default.

### What the installer installs

The installer keeps the extension in its installation folder, and adds a small loader to ComfyUI's
`custom_nodes` folder that points to it. It doesn't change ComfyUI's Python environment, its YAML
files or its application bundle. Keep the installation folder in place while the extension is
installed: if you move or delete it, ComfyUI can't load the extension.

The installation folder holds the extension, the compiled panel, the Deadline Cloud library and
its dependencies, and the uninstaller:

```text
<installation folder>/
├── uninstall, uninstall.exe or uninstall.app
├── installer_version.txt
├── comfyui_directory.txt              # the ComfyUI folder you chose
├── comfyui_loader_sha256.txt          # the loader's fingerprint, checked before an upgrade
├── registration/comfyui_loader.py
└── custom_nodes/deadline-cloud-for-comfyui/
    ├── __init__.py
    ├── LICENSE, NOTICE and THIRD_PARTY_LICENSES
    ├── deadline_cloud_submitter.json  # optional settings, if you create them
    ├── src/deadline/comfyui_submitter/
    │   └── web/                       # the compiled panel
    └── dependencies/                  # the Deadline Cloud library and its dependencies
```

The ComfyUI folder you chose gets only the loader:

```text
<ComfyUI folder>/custom_nodes/deadline-cloud-for-comfyui/
├── __init__.py                        # the loader
├── deadline_payload_path.txt          # the path of the extension in the installation folder
└── __pycache__/                       # written by Python when ComfyUI loads the loader
```

When ComfyUI loads the loader, it reads the path in `deadline_payload_path.txt` and loads the
extension and its panel from the installation folder.

The installer doesn't install the `deadline` command. The extension runs the Deadline Cloud library
from the `dependencies` folder with ComfyUI's Python, in a separate process, so ComfyUI's
environment doesn't need boto3 or the `deadline` package.

### When the installer needs the Deadline Cloud CLI

The `dependencies` folder has compiled modules for Python 3.13 and 3.14 on the operating system and
CPU that the installer was built for. When ComfyUI runs another Python version, or runs on another
CPU, such as an Intel Mac, the extension can't use them. It uses the Deadline Cloud CLI instead, as
a [source installation](#installing-from-source) does, and until it finds one, the panel's error
says why the dependencies weren't used:

1. Install the [Deadline Cloud CLI](https://github.com/aws-deadline/deadline-cloud) 0.60.8 or later
   into its own Python environment, not ComfyUI's, with botocore 1.43.105 or later:

   ```sh
   python -m venv ~/deadline-cli
   ~/deadline-cli/bin/python -m pip install "deadline[gui]>=0.60.8" "boto3>=1.43.105"
   ```

   On Windows, the environment's programs are in its `Scripts` folder instead of `bin`.

2. Tell the extension where it is: put its `deadline` on the `PATH` of the environment that starts
   ComfyUI, or set `COMFYUI_DEADLINE_CLI` to it, or set `deadline_cli` in the extension's
   [config file](configuration.md#the-config-file).
3. Restart ComfyUI.

The extension runs the CLI's own Python, so a standalone build of the CLI without a Python of its
own doesn't work.

### Upgrading

Run a newer installer with the same installation folder (`--prefix`). It uses the ComfyUI folder
saved in `comfyui_directory.txt`, replaces the extension and its dependencies, and keeps
`deadline_cloud_submitter.json`. Restart ComfyUI afterwards.

To use another ComfyUI folder, uninstall first, then install again and choose the new folder.

### Uninstalling

Run `uninstall` on Linux, `uninstall.exe` on Windows or `uninstall.app` on macOS, in the
installation folder. On Linux, add `--mode unattended` to uninstall without prompts.

The uninstaller removes the installation folder's extension, including its
`deadline_cloud_submitter.json`, and the loader in ComfyUI's `custom_nodes` folder. It keeps your
Deadline Cloud settings, such as your default farm and queue, a config file that
`COMFYUI_DEADLINE_CONFIG` points to, and any other files in ComfyUI's extension folder.

The installer and the uninstaller stop before they change anything when the loader in ComfyUI's
folder was edited, when that folder holds an extension that the installer didn't install, or when
another installation folder's loader is registered there.

## Installing from source

You need Python 3.13 or later and Node.js 22 or later with npm. The Python that runs the setup
script can be any Python on the machine; it doesn't have to be ComfyUI's. Get this repository, then
run the setup script with the ComfyUI folder that contains `custom_nodes`:

```sh
python install_submitter.py --comfyui /path/to/ComfyUI
```

On Windows, use `py` instead of `python` if `python` isn't on the `PATH`:

```bat
py install_submitter.py --comfyui C:\path\to\ComfyUI
```

The script:

1. Builds the panel: it runs `npm ci` and `npm run build` in `frontend/`, which compile the
   panel's TypeScript into the JavaScript that ComfyUI serves.
2. Copies the extension into `ComfyUI/custom_nodes/deadline-cloud-for-comfyui`. It copies only the
   files the extension runs: its Python package, the job template, the compiled panel, the setup
   script, `__init__.py`, `LICENSE`, `NOTICE` and `README.md`. Anything else in your checkout, such
   as `.npmrc`, credentials, logs or old builds, isn't copied. The script stops if one of those
   files is a symlink or a Windows junction, since a link can point anywhere. If you cloned the
   repository into `custom_nodes` yourself, it uses that copy where it is.
3. Finds the Deadline Cloud CLI. It uses the `deadline` on the `PATH` when it's 0.60.8 or later,
   its Python has botocore 1.43.105 or later, and it runs on a Python the extension can find, since
   the panel runs the CLI's own Python. A standalone build of the CLI without a Python of its own
   isn't used. Otherwise the script creates a Python environment in the extension folder, in
   `.deadline-cli`, and installs `deadline[gui,console]>=0.60.8,<0.61` and `boto3>=1.43.105` into
   it. Either way, the CLI stays out of ComfyUI's environment, so its Qt and AWS dependencies can't
   clash with ComfyUI's.
4. Writes [`deadline_cloud_submitter.json`](configuration.md#the-config-file) in the extension
   folder, with the CLI to run.
5. Checks the CLI. If no default farm and queue are set, it prints a reminder to run
   `deadline config gui`. You can also choose them in the panel.

Then restart ComfyUI. **Workflow > Submit to Deadline Cloud** and the **Submit to Deadline Cloud**
button next to **Run** appear. If they don't, see
[Troubleshooting](troubleshooting.md#the-button-or-the-panel-doesnt-appear).

| Option | Description |
|---|---|
| `--comfyui PATH` | Required. The ComfyUI folder that contains `custom_nodes`, the one with `main.py`. For Comfy Desktop, it's the `ComfyUI` folder inside the build's folder, such as `~/ComfyUI-Installs/ComfyUI/ComfyUI`. |
| `--conda-channels "..."` | Optional. The **Conda Channels** to use for every job instead of the queue's, such as your studio's own channel, then `conda-forge`. They're used as you give them, without `deadline-cloud-v2` added. The setting is kept when you run the script again without this option. Pass `""` to go back to the [default](configuration.md#conda-channels). |
| `--deadline-cli PATH` | Use this Deadline Cloud CLI, 0.60.8 or later. The default is the first `deadline` on the `PATH`. |
| `--private-cli` | Install a private copy of the CLI in the extension folder, even if one is on the `PATH`. |
| `--link` | Symlink this checkout into `custom_nodes` instead of copying it, for development. |
| `--force` | Replace a `custom_nodes/deadline-cloud-for-comfyui` folder that this script didn't make, such as another folder or a git checkout of the extension. Its files, including a checkout's history and uncommitted changes, are deleted. |

Run the script again to update the extension and the CLI. An update keeps the private CLI in
`.deadline-cli` and the `deadline_cloud_submitter.json` settings. The script doesn't prompt, so it
can run from configuration management such as Ansible. To uninstall, delete the extension folder
from `custom_nodes`.

The script and the extension both check that the CLI is version 0.60.8 or later. The job also needs
botocore 1.43.105 or later in the CLI's Python, which the CLI itself doesn't require. The script
checks it, and the panel stops before uploading if it's too old.
