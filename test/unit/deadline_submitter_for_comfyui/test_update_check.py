# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
"""
Tests for the panel's update check: /deadline/cloud/update-check, update-dismiss and
update-notifications-off. A stand-in replaces routes.py's _run_bridge, or the bridge's process, so
unlike test_routes.py, whose fake CLI is a shell script, they run on Windows too.
"""

import asyncio
import importlib.abc
import importlib.util
import json
import logging
import sys
import types
from pathlib import Path

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from deadline.comfyui_submitter import bridge as bridge_script
from deadline.comfyui_submitter.submit import SubmitError

INSTALLER_URL = (
    "https://downloads.deadlinecloud.amazonaws.com/submitters/latest/windows/"
    "DeadlineCloudSubmitter-windows-x64-installer.exe"
)
RELEASES = "https://github.com/aws-deadline/deadline-cloud-for-comfyui/releases"
NEWER = {
    "status": "success",
    "updateAvailable": True,
    "currentVersion": "0.2.0",
    "latestVersion": "0.3.0",
    "downloadUrl": INSTALLER_URL,
}
NO_UPDATE = {"updateAvailable": False}
UPDATE_COMMANDS = ("update-check", "update-dismiss", "update-notifications-off")
VERSION_MODULE = "deadline.comfyui_submitter._version"
REPO_ROOT = Path(__file__).resolve().parents[3]


class FakeBridge:
    """
    routes.py's _run_bridge, which answers each command with its result: a dict, an exception
    to raise, or a function that returns one.
    """

    def __init__(self, results: dict):
        self.results = results
        self.calls: list[tuple] = []

    async def __call__(self, command, request, timeout, quiet=False):
        self.calls.append((command, request, timeout))
        result = self.results[command]
        if callable(result):
            result = result()
        if isinstance(result, Exception):
            raise result
        return result


@pytest.fixture
def installed(comfy, monkeypatch, tmp_path):
    """routes.py as an installer installs it: in a folder that isn't a git checkout."""
    root = tmp_path / "Submitters" / "ComfyUI"
    root.mkdir(parents=True)
    monkeypatch.setattr(comfy.routes, "EXTENSION_ROOT", root)
    return comfy.routes


@pytest.fixture
def bridge(comfy, monkeypatch) -> FakeBridge:
    """A bridge that finds 0.3.0, for a submitter whose _version.py says 0.2.0."""
    fake = FakeBridge({"update-check": dict(NEWER), "update-notifications-off": {}})
    monkeypatch.setattr(comfy.routes, "_run_bridge", fake)
    monkeypatch.setattr(comfy.routes, "SUBMITTER_VERSION", "0.2.0")
    return fake


async def call(
    comfy,
    command,
    body=None,
    remote="127.0.0.1",
    headers=None,
    content_type="application/json",
):
    @web.middleware
    async def set_remote(request, handler):
        return await handler(request.clone(remote=remote))

    app = web.Application(middlewares=[set_remote])
    app.add_routes(comfy.server.routes)
    async with TestClient(TestServer(app)) as client:
        data = body if isinstance(body, str) else json.dumps({} if body is None else body)
        response = await client.post(
            f"/deadline/cloud/{command}",
            data=data,
            headers={"Content-Type": content_type, **(headers or {})},
        )
        return response.status, await response.json()


def run(coro):
    return asyncio.run(coro)


def test_update_check_offers_a_newer_submitter(comfy, bridge):
    status, body = run(call(comfy, "update-check"))
    assert (status, body) == (
        200,
        {
            "updateAvailable": True,
            "currentVersion": "0.2.0",
            "latestVersion": "0.3.0",
            "downloadUrl": INSTALLER_URL,
            "releaseNotesUrl": RELEASES,
        },
    )
    assert bridge.calls == [
        ("update-check", {"currentVersion": "0.2.0"}, comfy.routes.UPDATE_CHECK_TIMEOUT)
    ]


def test_update_check_sends_the_version_from_version_py_not_the_request(comfy, bridge):
    status, body = run(call(comfy, "update-check", {"currentVersion": "0.0.1", "region": 7}))
    assert (status, body["currentVersion"]) == (200, "0.2.0")
    assert bridge.calls[0][1] == {"currentVersion": "0.2.0"}


@pytest.mark.parametrize(
    "result",
    [
        # This is the latest.
        {**NEWER, "updateAvailable": False, "latestVersion": "0.2.0"},
        # The setting turned the notification off.
        {"status": "success", "updateAvailable": False, "currentVersion": "0.2.0"},
        # Whatever else the result says, the check failed.
        *(
            {**NEWER, "status": status}
            for status in (
                "network_error",
                "timeout_error",
                "parse_error",
                "invalid_version",
                "integration_not_found",
                "unexpected_error",
                None,
            )
        ),
        {**NEWER, "updateAvailable": "true"},
        {**NEWER, "latestVersion": None},
        {},
    ],
)
def test_update_check_offers_nothing_unless_the_library_found_a_newer_submitter(
    comfy, bridge, result
):
    bridge.results["update-check"] = result
    assert run(call(comfy, "update-check")) == (200, NO_UPDATE)


@pytest.mark.parametrize(
    "url",
    [
        "http://downloads.deadlinecloud.amazonaws.com/submitters/x.exe",
        "https://downloads.deadlinecloud.amazonaws.com.example.com/x.exe",
        "https://downloads.deadlinecloud.amazonaws.com@example.com/x.exe",
        "https://example.com/https://downloads.deadlinecloud.amazonaws.com/x.exe",
        "javascript:alert(1)//https://downloads.deadlinecloud.amazonaws.com/",
        "https://downloads.deadlinecloud.amazonaws.com",
        "",
        None,
        7,
    ],
)
def test_update_check_only_offers_installers_from_the_deadline_cloud_downloads(comfy, bridge, url):
    bridge.results["update-check"] = {**NEWER, "downloadUrl": url}
    assert run(call(comfy, "update-check")) == (200, NO_UPDATE)


@pytest.mark.parametrize(
    "error",
    [
        SubmitError("The Deadline Cloud library took longer than 30 seconds."),
        SubmitError("Couldn't find the Deadline Cloud CLI."),
        SubmitError("The Deadline Cloud library failed. ModuleNotFoundError: deadline"),
        # Anything else, too: the check never fails the panel.
        BrokenPipeError("Broken pipe"),
        RuntimeError("Unexpected"),
    ],
)
def test_update_check_offers_nothing_when_the_bridge_fails(comfy, bridge, error):
    bridge.results["update-check"] = error
    assert run(call(comfy, "update-check")) == (200, NO_UPDATE)


def test_update_check_logs_failures_at_debug_level_without_aws_ids(comfy, bridge, caplog):
    caplog.set_level(logging.DEBUG, logger=comfy.routes.logger.name)
    bridge.results["update-check"] = SubmitError(
        "AccessDenied for arn:aws:iam::123456789012:role/Artist with AKIAIOSFODNN7EXAMPLE\nnext"
    )
    assert run(call(comfy, "update-check")) == (200, NO_UPDATE)
    bridge.results["update-check"] = {**NEWER, "status": "network_error"}
    assert run(call(comfy, "update-check")) == (200, NO_UPDATE)
    bridge.results["update-check"] = {**NEWER, "downloadUrl": "https://example.com/x.exe"}
    assert run(call(comfy, "update-check")) == (200, NO_UPDATE)

    records = [record for record in caplog.records if record.name == comfy.routes.logger.name]
    assert len(records) == 3
    assert {record.levelno for record in records} == {logging.DEBUG}
    text = "\n".join(record.getMessage() for record in records)
    assert "123456789012" not in text
    assert "AKIAIOSFODNN7EXAMPLE" not in text
    assert "network_error" in text
    # A line break in the error can't start a log entry of its own.
    assert "\nnext" not in text


class FakeProcess:
    """A bridge process that writes stderr and exits without a result, or never finishes."""

    def __init__(self, stderr: bytes = b"", hangs: bool = False):
        self.stderr = stderr
        self.hangs = hangs
        self.returncode: int | None = None
        self.killed = False

    async def communicate(self, input=None):
        if self.hangs:
            await asyncio.sleep(60)
        self.returncode = 1
        return b"not an event\n", self.stderr

    def kill(self):
        self.killed = True
        self.returncode = -9

    async def wait(self):
        return self.returncode


def test_a_crashed_update_check_is_only_logged_at_debug_level(comfy, monkeypatch, caplog):
    """The other commands log a bridge that exits without an error event as an error."""
    caplog.set_level(logging.DEBUG, logger=comfy.routes.logger.name)
    monkeypatch.setattr(comfy.routes, "SUBMITTER_VERSION", "0.2.0")
    stderr = b"Traceback\nPermissionError: arn:aws:sts::123456789012:assumed-role/Artist/me\n"

    async def bridge_process(command, cli=None):
        assert command == "update-check"
        return FakeProcess(stderr)

    monkeypatch.setattr(comfy.routes, "_bridge_process", bridge_process)
    assert run(call(comfy, "update-check")) == (200, NO_UPDATE)

    records = [record for record in caplog.records if record.name == comfy.routes.logger.name]
    assert records
    assert {record.levelno for record in records} == {logging.DEBUG}
    assert "123456789012" not in "\n".join(record.getMessage() for record in records)


def test_a_hung_update_check_is_stopped(comfy, monkeypatch):
    monkeypatch.setattr(comfy.routes, "SUBMITTER_VERSION", "0.2.0")
    monkeypatch.setattr(comfy.routes, "UPDATE_CHECK_TIMEOUT", 0.1)
    processes: list[FakeProcess] = []

    async def bridge_process(command, cli=None):
        processes.append(FakeProcess(hangs=True))
        return processes[-1]

    monkeypatch.setattr(comfy.routes, "_bridge_process", bridge_process)
    assert run(call(comfy, "update-check")) == (200, NO_UPDATE)
    [process] = processes
    assert process.killed


def test_update_check_doesnt_run_the_bridge_without_version_py(comfy, bridge, monkeypatch):
    """A git clone has no _version.py, so an installation from source isn't offered updates."""
    monkeypatch.setattr(comfy.routes, "SUBMITTER_VERSION", None)
    assert run(call(comfy, "update-check")) == (200, NO_UPDATE)
    assert bridge.calls == []


def test_a_dismissed_notice_stays_dismissed_without_running_the_bridge(comfy, bridge):
    assert run(call(comfy, "update-check"))[1]["updateAvailable"] is True
    assert run(call(comfy, "update-dismiss")) == (200, {})
    # For every tab, until ComfyUI restarts.
    for _ in range(3):
        assert run(call(comfy, "update-check")) == (200, NO_UPDATE)
    assert [command for command, _, _ in bridge.calls] == ["update-check"]
    assert comfy.routes._update_dismissed is True


def test_dismissing_doesnt_run_the_bridge(comfy, bridge):
    assert run(call(comfy, "update-dismiss", {"anything": True})) == (200, {})
    assert bridge.calls == []


def test_a_notice_dismissed_while_the_check_runs_isnt_offered(comfy, bridge):
    def dismissed_meanwhile():
        comfy.routes._dismiss_update()
        return dict(NEWER)

    bridge.results["update-check"] = dismissed_meanwhile
    assert run(call(comfy, "update-check")) == (200, NO_UPDATE)


def test_update_notifications_off_saves_the_setting_and_dismisses_the_notice(comfy, bridge):
    assert run(call(comfy, "update-notifications-off", {"farmId": "farm-1"})) == (200, {})
    # Only the command reaches the bridge, not the request.
    assert bridge.calls == [("update-notifications-off", {}, comfy.routes.BRIDGE_TIMEOUT)]
    assert run(call(comfy, "update-check")) == (200, NO_UPDATE)
    assert len(bridge.calls) == 1


def test_update_notifications_off_reports_a_bridge_failure(comfy, bridge):
    error = "The Deadline Cloud library failed. PermissionError: config"
    bridge.results["update-notifications-off"] = SubmitError(error)
    assert run(call(comfy, "update-notifications-off")) == (502, {"error": error})
    # Nothing changed, so the panel can still offer the update.
    assert comfy.routes._update_dismissed is False
    assert run(call(comfy, "update-check"))[1]["updateAvailable"] is True


@pytest.mark.parametrize(
    ("request_options", "status"),
    [
        ({"remote": "10.0.0.5"}, 403),
        ({"headers": {"X-Forwarded-For": "10.0.0.5"}}, 403),
        ({"headers": {"Sec-Fetch-Site": "cross-site"}}, 403),
        ({"headers": {"Sec-Fetch-Site": "same-site"}}, 403),
        ({"headers": {"Origin": "http://other.example"}}, 403),
        ({"headers": {"Host": "attacker.example:8188"}}, 403),
        ({"content_type": "text/plain"}, 415),
        ({"body": "{not json"}, 400),
        ({"body": "[1]"}, 400),
    ],
)
@pytest.mark.parametrize("command", UPDATE_COMMANDS)
def test_the_update_commands_check_requests_like_the_others(
    comfy, bridge, command, request_options, status
):
    got, body = run(call(comfy, command, **request_options))
    assert got == status
    assert "error" in body
    assert bridge.calls == []
    assert comfy.routes._update_dismissed is False


def test_the_update_commands_are_cloud_commands_and_the_bridge_runs_them(comfy):
    assert set(UPDATE_COMMANDS) == set(comfy.routes.UPDATE_COMMANDS)
    # update-dismiss is the server's own, so every other cloud command is the bridge's.
    assert "update-dismiss" not in bridge_script.COMMANDS
    assert set(comfy.routes.CLOUD_COMMANDS + comfy.routes.UPDATE_COMMANDS) - {
        "update-dismiss"
    } <= set(bridge_script.COMMANDS)


@pytest.mark.parametrize(
    ("version_tuple", "version"),
    [
        ((0, 2, 0), "0.2.0"),
        ((1, 10, 3), "1.10.3"),
        # A build after the release tag, or with changes, as hatch-vcs's post-release scheme
        # numbers it: the release it follows.
        ((0, 2, 0, "post3", "gb02580ddb.d20261222"), "0.2.0"),
        # Before the first tag.
        ((0, 0, "post1", "gb02580ddb"), None),
        ((0, 2), None),
        ("0.2.0", None),
        (None, None),
    ],
)
def test_the_version_comes_from_version_py(installed, monkeypatch, version_tuple, version):
    module = types.SimpleNamespace(version_tuple=version_tuple)
    monkeypatch.setitem(sys.modules, VERSION_MODULE, module)
    assert installed._submitter_version() == version


@pytest.mark.parametrize("module", [None, types.SimpleNamespace()])
def test_without_version_py_there_is_no_version(installed, monkeypatch, module):
    """None in sys.modules makes the import fail, as it does without the file."""
    monkeypatch.setitem(sys.modules, VERSION_MODULE, module)
    assert installed._submitter_version() is None


@pytest.mark.parametrize("git", ["folder", "file"])
def test_a_git_checkout_has_no_version(installed, monkeypatch, git):
    """
    A Hatch environment writes _version.py when it's created, so in a checkout, used in place,
    cloned into custom_nodes or linked there, it can be an older commit's. A worktree's .git is a
    file.
    """
    module = types.SimpleNamespace(version_tuple=(0, 2, 0))
    monkeypatch.setitem(sys.modules, VERSION_MODULE, module)
    if git == "folder":
        (installed.EXTENSION_ROOT / ".git").mkdir()
    else:
        (installed.EXTENSION_ROOT / ".git").write_text("gitdir: /elsewhere/.git/worktrees/x\n")
    assert installed._submitter_version() is None


def test_the_extension_root_is_the_folder_with_the_entry_point(comfy):
    """The folder whose .git marks a checkout: here, this repository."""
    assert comfy.routes.EXTENSION_ROOT == REPO_ROOT
    assert (comfy.routes.EXTENSION_ROOT / "__init__.py").is_file()
    assert comfy.routes.INSTALLED_DEPENDENCIES == REPO_ROOT / "dependencies"


@pytest.mark.skipif(not (REPO_ROOT / ".git").exists(), reason="Not a git checkout")
def test_this_checkout_isnt_offered_updates(comfy):
    """Even when a Hatch environment has written _version.py here."""
    assert comfy.routes.SUBMITTER_VERSION is None


class VersionFile(importlib.abc.MetaPathFinder):
    """Finds the package's _version.py at path, such as one that a failed build left."""

    def __init__(self, path: Path):
        self.path = path

    def find_spec(self, name, path, target=None):
        if name != VERSION_MODULE:
            return None
        return importlib.util.spec_from_file_location(name, self.path)


def read_version_file(monkeypatch, tmp_path: Path, source: str) -> None:
    """
    Makes the next import of _version.py read a file with source in it. sys.modules is put back
    afterwards.
    """
    path = tmp_path / "_version.py"
    path.write_bytes(source.encode())
    monkeypatch.setitem(sys.modules, VERSION_MODULE, None)
    monkeypatch.delitem(sys.modules, VERSION_MODULE)
    monkeypatch.setattr(sys, "meta_path", [VersionFile(path), *sys.meta_path])


@pytest.mark.parametrize(
    "source",
    [
        # Truncated.
        "__version__ = version = '0.2.0'\n__version_tuple__ = version_tuple = (0, 2",
        "version_tuple = (0, 2, 0)\n\x00",
        "version_tuple = 1 / 0\n",
        "raise RuntimeError('corrupt')\n",
    ],
)
def test_a_corrupt_version_py_is_no_version(installed, monkeypatch, tmp_path, caplog, source):
    """
    It's logged at debug level rather than raised, so routes.py, which reads it when it's
    imported, still registers the routes.
    """
    caplog.set_level(logging.DEBUG, logger=installed.logger.name)
    read_version_file(monkeypatch, tmp_path, source)
    assert installed._submitter_version() is None
    [record] = [record for record in caplog.records if record.name == installed.logger.name]
    assert record.levelno == logging.DEBUG
    assert record.exc_info is not None


def test_the_corrupt_version_py_stand_in_reads_a_good_one(installed, monkeypatch, tmp_path):
    read_version_file(monkeypatch, tmp_path, "version_tuple = (0, 2, 0)\n")
    assert installed._submitter_version() == "0.2.0"
