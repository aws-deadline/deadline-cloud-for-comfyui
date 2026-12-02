# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
"""Linux packaging contracts without invoking InstallBuilder or installing anything."""

import importlib.util
import sys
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


def test_linux_build_selects_native_target_and_returns_run_file(builder, monkeypatch, tmp_path):
    monkeypatch.setattr(builder.platform, "system", lambda: "Linux")
    monkeypatch.setattr(builder.platform, "machine", lambda: "x86_64")
    monkeypatch.setattr(builder.platform, "libc_ver", lambda: ("glibc", "2.39"))
    monkeypatch.setattr(builder, "setup_install_builder", lambda **kwargs: tmp_path)
    monkeypatch.setattr(builder, "build_panel", lambda root: None)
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


@pytest.mark.parametrize(
    ("system", "machine", "libc"),
    [
        ("Darwin", "arm64", ""),
        ("Linux", "aarch64", "glibc"),
        ("Linux", "x86_64", "musl"),
        ("Linux", "x86_64", ""),
    ],
)
def test_linux_build_rejects_incompatible_host_before_bundling(
    builder, monkeypatch, tmp_path, system, machine, libc
):
    monkeypatch.setattr(builder.platform, "system", lambda: system)
    monkeypatch.setattr(builder.platform, "machine", lambda: machine)
    monkeypatch.setattr(builder.platform, "libc_ver", lambda: (libc, ""))
    monkeypatch.setattr(
        builder, "build_panel", lambda root: pytest.fail("must reject before building")
    )
    monkeypatch.setattr(
        builder, "build_deps_bundle", lambda: pytest.fail("must reject before bundling")
    )

    with pytest.raises(RuntimeError, match="glibc-based Linux x86_64 host"):
        builder.build_installer(
            tmp_path, tmp_path / "project.xml", tmp_path, "Linux", True, "0.0.0"
        )
