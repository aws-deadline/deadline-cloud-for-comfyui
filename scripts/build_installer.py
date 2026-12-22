# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
"""Script to create platform-specific ComfyUI submitter installers using InstallBuilder."""

import os
import platform
import shutil
import sys
import tempfile
from pathlib import Path

from common import EvaluationBuildError, get_version_string, run
from deps_bundle import build_deps_bundle
from find_installbuilder import InstallBuilderSelection, get_builder_exe_name

# This is derived from <installerFilename> in installer/DeadlineCloudForComfyUISubmitter.xml
# See "Supported Platforms" table in https://releases.installbuilder.com/installbuilder/docs/installbuilder-userguide.html
INSTALLER_FILENAMES = {
    "Linux": "DeadlineCloudForComfyUISubmitter-linux-x64-installer.run",
    "Windows": "DeadlineCloudForComfyUISubmitter-windows-x64-installer.exe",
    "MacOS": "DeadlineCloudForComfyUISubmitter-osx-installer.app",
}
EVALUATION_VERSION_STRING = "Built with an evaluation version of InstallBuilder"
# The submitter's version, which the panel's update check reads. The installer packs it with the
# extension's other files under src/.
VERSION_FILE = Path("src", "deadline", "comfyui_submitter", "_version.py")


def setup_install_builder(
    workdir: Path,
    install_builder_location: Path | None,
    license_file_path: Path | None,
    install_builder_s3_bucket: str | None = None,
    install_builder_s3_key: str | None = None,
) -> Path:
    """
    Ensure installbuilder is installed in some way and return the path
    to the installation directory.
    The method of installing/finding installbuilder is based on the inputs:
        - If `install_builder_location` is provided, look for an installbuilder installation at that path
        - Else if `install_builder_s3_bucket` is provided, attempt to download and unpack install builder from that bucket
        - Else search for it at the default installation path (handy for dev mode)
    """
    if install_builder_location is not None:
        selection = InstallBuilderSelection.from_path(install_builder_location)
    elif install_builder_s3_bucket is not None:
        selection = InstallBuilderSelection.from_s3(
            install_builder_s3_bucket, workdir, install_builder_s3_key
        )
    else:
        selection = InstallBuilderSelection.from_search()

    install_builder_path = selection.resolve_install_builder_installation(workdir)

    if (
        not install_builder_path.is_dir()
        or not (install_builder_path / "bin" / get_builder_exe_name()).is_file()
    ):
        raise FileNotFoundError(
            f"InstallBuilder path '{install_builder_path}' must be a directory containing 'bin/{get_builder_exe_name()}'."
        )

    if license_file_path is not None:
        shutil.copy(license_file_path, install_builder_path / "license.xml")

    return install_builder_path


def build_panel(root: Path) -> None:
    """Compile the panel's TypeScript into the web folder that the installer packs."""
    frontend = root / "frontend"
    node_version = run(["node", "--version"], cwd=frontend).strip()
    if int(node_version.removeprefix("v").split(".", 1)[0]) < 22:
        raise RuntimeError(f"The installer build needs Node.js 22 or later; found {node_version}.")
    # These dependencies are public; do not inherit npm registry credentials from the host.
    with tempfile.TemporaryDirectory() as config_dir:
        user_config = Path(config_dir) / "user.npmrc"
        global_config = Path(config_dir) / "global.npmrc"
        user_config.touch()
        global_config.touch()
        npm_env = {
            key: value
            for key, value in os.environ.items()
            if not key.lower().startswith("npm_config_")
        }
        npm_env.update(
            npm_config_userconfig=str(user_config),
            npm_config_globalconfig=str(global_config),
            npm_config_registry="https://registry.npmjs.org/",
        )
        # The panel only needs TypeScript, so no package's install scripts have to run.
        run("npm ci --ignore-scripts --no-audit --no-fund", cwd=frontend, env=npm_env)
        run("npm run build", cwd=frontend, env=npm_env)


def write_version_file(root: Path) -> None:
    """
    Writes the submitter's version file from git, as building the wheel does. The installer doesn't
    build the wheel, so this runs only Hatch's build hooks, whose hatch-vcs hook writes it. A Hatch
    environment writes it too, but only when it's created, so it can be an older commit's.
    """
    run(["hatch", "build", "--hooks-only", "--target", "wheel"], cwd=root)
    if not (root / VERSION_FILE).is_file():
        raise RuntimeError(f"hatch build didn't write {VERSION_FILE.as_posix()}.")


def build_installer(
    workdir: Path,
    component_file_path: Path,
    install_builder_location: Path,
    installer_platform: str,
    dev: bool,
    override_installer_version: str | None,
) -> Path:
    """
    Actually build the installer
    """
    if install_builder_location is None:
        raise FileNotFoundError(
            "Could not find a default InstallBuilder path. Please specify one with '--install-builder-location'."
        )

    if not install_builder_location.is_dir():
        raise FileNotFoundError(
            f"InstallBuilder path '{install_builder_location}' must be a directory containing 'bin/builder'."
        )

    if installer_platform == "Linux":
        # Native dependencies are resolved for the build host, not cross-compiled.
        if platform.machine().lower() != "x86_64" or platform.libc_ver()[0] != "glibc":
            raise RuntimeError(
                "Linux installers must be built on a glibc-based x86_64 host "
                "so the bundled native dependencies match the target."
            )
        installbuilder_platform = "linux-x64"
    elif installer_platform == "MacOS":
        installbuilder_platform = "osx"
    elif installer_platform == "Windows":
        installbuilder_platform = "windows-x64"
    else:
        raise ValueError(f"Unknown platform '{installer_platform}'")

    root = Path(__file__).resolve().parent.parent
    build_panel(root)
    write_version_file(root)
    build_deps_bundle()

    install_builder_cli = install_builder_location / "bin" / "builder"
    out_dir = workdir / "out"
    if override_installer_version is not None:
        installer_version = override_installer_version
    else:
        installer_version = get_version_string(cwd=root)
    output = run(
        [
            install_builder_cli,
            "build",
            str(component_file_path),
            installbuilder_platform,
            "--setvars",
            f"project.outputDirectory={out_dir}",
            f"project.version={installer_version}",
        ]
    )
    sys.stdout.write(
        f"{'-' * 30}\nBegin Install Builder Output\n{'-' * 30}\n"
        f"{output}\n"
        f"{'-' * 30}\nEnd Install Builder Output\n{'-' * 30}\n"
    )

    if EVALUATION_VERSION_STRING in output and not dev:
        raise EvaluationBuildError("InstallBuilder was detected using an evaluation version.")
    elif dev and EVALUATION_VERSION_STRING not in output:
        raise EvaluationBuildError(
            "InstallBuilder was not detected using an evaluation version when running a dev build. "
            "This could indicate that the error messaging when using an evaluation version has changed.\n"
            "Please check the InstallBuilder logs to confirm if the error messaging has changed from "
            f"'{EVALUATION_VERSION_STRING}' and update the build_installer.py script accordingly."
        )
    return out_dir


def main(
    dev: bool,
    install_builder_location: Path | None,
    install_builder_license_path: Path | None,
    install_builder_s3_bucket: str | None,
    install_builder_s3_key: str | None,
    output_dir: Path | None,
    installer_platform: str,
    installer_source_path: Path,
    override_installer_version: str | None,
) -> None:
    with tempfile.TemporaryDirectory() as wd:
        workdir = Path(wd)
        print(f"cwd: {os.getcwd()}")
        print(f"working directory: {workdir!s}")

        installbuilder_path = setup_install_builder(
            workdir=workdir,
            install_builder_location=install_builder_location,
            license_file_path=install_builder_license_path,
            install_builder_s3_bucket=install_builder_s3_bucket,
            install_builder_s3_key=install_builder_s3_key,
        )
        installer_dir = build_installer(
            workdir=workdir,
            component_file_path=installer_source_path,
            install_builder_location=installbuilder_path,
            dev=dev,
            installer_platform=installer_platform,
            override_installer_version=override_installer_version,
        )

        installer_filename = INSTALLER_FILENAMES[installer_platform]
        installer_path = installer_dir / installer_filename

        # The macOS .app installer will always be a directory, not a file.
        # Other OS installers will be files.
        if (
            not installer_path.is_dir()
            if installer_platform == "MacOS"
            else not installer_path.is_file()
        ):
            raise FileNotFoundError(
                f"Expected installer file {installer_filename} not found in {installer_dir}.\n"
                f"Found:\n\t{os.linesep.join([str(i) for i in installer_dir.iterdir()])}"
            )

        output_path = Path(installer_filename)
        if output_dir:
            output_dir.mkdir(exist_ok=True)
            output_path = output_dir / output_path
        shutil.move(installer_path, output_path)
