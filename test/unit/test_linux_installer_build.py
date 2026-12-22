# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
"""Linux packaging contracts without invoking InstallBuilder or installing anything."""

import importlib.util
import os
import sys
import tomllib
from pathlib import Path
from types import ModuleType

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"


@pytest.fixture
def builder(monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    # These tests supply a local builder, so AWS tool discovery is outside their scope.
    discovery = ModuleType("find_installbuilder")
    discovery.__dict__.update(
        InstallBuilderSelection=object, get_builder_exe_name=lambda: "builder"
    )
    monkeypatch.setitem(sys.modules, "find_installbuilder", discovery)
    spec = importlib.util.spec_from_file_location(
        "linux_installer_build_fixture", SCRIPTS / "build_installer.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_panel_build_isolates_npm_config_without_changing_parent_env(
    builder, monkeypatch, tmp_path
):
    inherited_user = tmp_path / "user.npmrc"
    inherited_global = tmp_path / "global.npmrc"
    for config in (inherited_user, inherited_global):
        config.write_text("//registry.npmjs.org/:_authToken=unused-fixture-token\n")
    monkeypatch.setenv("NPM_CONFIG_USERCONFIG", str(inherited_user))
    monkeypatch.setenv("nPm_CoNfIg_GlobalConfig", str(inherited_global))
    monkeypatch.setenv("NPM_CONFIG_REGISTRY", "https://registry.invalid/")
    monkeypatch.setenv("npm_config_//registry.npmjs.org/:_authToken", "unused-fixture-token")
    monkeypatch.setenv("PATH", "build-tool-path")
    monkeypatch.setenv("SYSTEMROOT", r"C:\Windows")
    parent_env = dict(os.environ)
    commands = []
    config_paths = []

    def run(command, cwd, env=None):
        assert cwd == tmp_path / "frontend"
        if command == ["node", "--version"]:
            return "v22.17.0"
        commands.append(command)
        assert env is not None
        assert env["PATH"] == parent_env["PATH"]
        assert env["SYSTEMROOT"] == parent_env["SYSTEMROOT"]
        assert {key for key in env if key.lower().startswith("npm_config_")} == {
            "npm_config_userconfig",
            "npm_config_globalconfig",
            "npm_config_registry",
        }
        assert env["npm_config_registry"] == "https://registry.npmjs.org/"
        user_config = Path(env["npm_config_userconfig"])
        global_config = Path(env["npm_config_globalconfig"])
        assert user_config != global_config
        assert user_config != inherited_user
        assert global_config != inherited_global
        assert user_config.read_text() == global_config.read_text() == ""
        config_paths.append((user_config, global_config))
        return ""

    monkeypatch.setattr(builder, "run", run)

    builder.build_panel(tmp_path)

    assert commands == ["npm ci --ignore-scripts --no-audit --no-fund", "npm run build"]
    assert config_paths[0] == config_paths[1]
    assert dict(os.environ) == parent_env


def test_linux_build_selects_native_target_and_returns_run_file(builder, monkeypatch, tmp_path):
    monkeypatch.setattr(builder.platform, "machine", lambda: "x86_64")
    monkeypatch.setattr(builder.platform, "libc_ver", lambda: ("glibc", "2.39"))
    monkeypatch.setattr(builder, "setup_install_builder", lambda **kwargs: tmp_path)
    monkeypatch.setattr(builder, "build_panel", lambda root: None)
    monkeypatch.setattr(builder, "write_version_file", lambda root: None)
    monkeypatch.setattr(builder, "build_deps_bundle", lambda: None)
    commands = []

    def run(command):
        commands.append(command)
        output = Path(command[-2].removeprefix("project.outputDirectory="))
        output.mkdir()
        (output / "DeadlineCloudForComfyUISubmitter-linux-x64-installer.run").write_text("fixture")
        return builder.EVALUATION_VERSION_STRING

    monkeypatch.setattr(builder, "run", run)
    destination = tmp_path / "artifacts"
    builder.main(
        True, tmp_path, None, None, None, destination, "Linux", tmp_path / "project.xml", "0.0.0"
    )

    assert commands[0][3] == "linux-x64"
    assert (
        destination / "DeadlineCloudForComfyUISubmitter-linux-x64-installer.run"
    ).read_text() == "fixture"


@pytest.mark.parametrize("machine,libc", [("aarch64", "glibc"), ("x86_64", "musl")])
def test_linux_build_rejects_incompatible_hosts_before_bundling(
    builder, monkeypatch, tmp_path, machine, libc
):
    monkeypatch.setattr(builder.platform, "machine", lambda: machine)
    monkeypatch.setattr(builder.platform, "libc_ver", lambda: (libc, ""))
    monkeypatch.setattr(
        builder, "build_panel", lambda root: pytest.fail("must reject before building")
    )
    monkeypatch.setattr(
        builder, "write_version_file", lambda root: pytest.fail("must reject before versioning")
    )
    monkeypatch.setattr(
        builder, "build_deps_bundle", lambda: pytest.fail("must reject before bundling")
    )

    with pytest.raises(RuntimeError, match="glibc-based x86_64 host"):
        builder.build_installer(
            tmp_path, tmp_path / "project.xml", tmp_path, "Linux", True, "0.0.0"
        )


def test_the_installer_packs_the_version_file_that_hatch_vcs_writes(builder, monkeypatch, tmp_path):
    """The panel's update check reads it, and the installer doesn't build the wheel."""
    commands = []

    def run(command, cwd):
        commands.append((command, cwd))
        (cwd / builder.VERSION_FILE).parent.mkdir(parents=True)
        (cwd / builder.VERSION_FILE).write_text("version_tuple = (0, 2, 0)\n")
        return ""

    monkeypatch.setattr(builder, "run", run)
    builder.write_version_file(tmp_path)
    assert commands == [(["hatch", "build", "--hooks-only", "--target", "wheel"], tmp_path)]
    # Where install_builder/deadline-cloud-for-comfyui.xml packs the extension from, and the
    # version file that pyproject.toml has hatch-vcs write.
    component = (SCRIPTS.parent / "install_builder" / "deadline-cloud-for-comfyui.xml").read_text(
        encoding="utf-8"
    )
    assert "<origin>../src/*</origin>" in component
    assert '"*/deadline/comfyui_submitter/*"' in component
    project = tomllib.loads((SCRIPTS.parent / "pyproject.toml").read_text(encoding="utf-8"))
    version_file = project["tool"]["hatch"]["build"]["hooks"]["vcs"]["version-file"]
    assert Path(version_file) == builder.VERSION_FILE


def test_the_installer_build_fails_without_the_version_file(builder, monkeypatch, tmp_path):
    monkeypatch.setattr(builder, "run", lambda command, cwd: "")
    with pytest.raises(
        RuntimeError, match="didn't write src/deadline/comfyui_submitter/_version.py"
    ):
        builder.write_version_file(tmp_path)
