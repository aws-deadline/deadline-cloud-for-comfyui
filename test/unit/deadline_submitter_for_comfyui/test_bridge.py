# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
"""
Tests for bridge.py, which runs in the Deadline Cloud CLI's Python. A stand-in for the deadline
client library records the calls.
"""

import enum
import io
import json
import sys
import types
from pathlib import Path

import pytest

from deadline.client.api import UpdateCheckResult, UpdateCheckStatus
from deadline.comfyui_submitter import bridge


class Status(enum.Enum):
    AUTHENTICATED = 2


class Source(enum.Enum):
    DEADLINE_CLOUD_MONITOR_LOGIN = 3


class FakeEvents:
    """A botocore client's event emitter, which keeps one handler per unique_id."""

    def __init__(self):
        self.handlers: dict[str, list] = {}

    def register(self, event_name, handler, unique_id=None):
        handlers = self.handlers.setdefault(event_name, [])
        if unique_id and any(existing_id == unique_id for existing_id, _ in handlers):
            return
        handlers.append((unique_id, handler))

    def emit(self, event_name, **kwargs):
        for _, handler in self.handlers.get(event_name, []):
            handler(**kwargs)


class FakeApi:
    def __init__(self):
        self.calls = []
        # The farm and region in the config of each call to a farm.
        self.farm_configs = []
        self.client = types.SimpleNamespace(meta=types.SimpleNamespace(events=FakeEvents()))
        # What the library does after CreateJob returns, such as waiting for the job.
        self.after_create_job = None

    def get_boto3_client(self, service_name, config=None):
        return self.client

    def get_credentials_source(self, config):
        return Source.DEADLINE_CLOUD_MONITOR_LOGIN

    def check_authentication_status(self, config):
        return Status.AUTHENTICATED

    def login(self, on_pending_authorization, on_cancellation_check, config=None, from_gui=False):
        # The AWS profile of the config it logs in with.
        self.calls.append(("login", config and config["defaults.aws_profile_name"]))
        on_pending_authorization(credentials_source=Source.DEADLINE_CLOUD_MONITOR_LOGIN)
        return "Logged in."

    def _farm_config(self, name, config):
        self.farm_configs.append(
            (name, config.get("defaults.farm_id"), config.get("defaults.farm_region"))
        )

    def list_farms(self, config):
        return {
            "farms": [
                {"farmId": "farm-1", "displayName": "Render", "region": "eu-west-1"},
                # A farm the library didn't name a region for, as with an endpoint override.
                {"farmId": "farm-2", "region": None},
            ]
        }

    def list_queues(self, config, farmId):
        self.calls.append(("list_queues", farmId))
        self._farm_config("list_queues", config)
        return {"queues": [{"queueId": "queue-1", "displayName": "GPU"}]}

    def get_queue_parameter_definitions(self, farmId, queueId, config):
        self._farm_config("get_queue_parameter_definitions", config)
        return [{"name": "CondaChannels", "type": "STRING", "default": "deadline-cloud"}]

    def list_storage_profiles_for_queue(self, config, farmId, queueId):
        self._farm_config("list_storage_profiles_for_queue", config)
        return {"storageProfiles": [{"storageProfileId": "sp-1", "displayName": "Mac"}]}

    def create_job_from_job_bundle(self, job_bundle_dir, **kwargs):
        self.calls.append(("create_job_from_job_bundle", job_bundle_dir, kwargs))
        metadata = types.SimpleNamespace(progress=50.0, progressMessage="Uploading 1 of 2")
        kwargs["hashing_progress_callback"](metadata)
        kwargs["upload_progress_callback"](metadata)
        kwargs["print_function_callback"]("Submitting")
        if not kwargs["interactive_confirmation_callback"]("Upload 2 files?", True):
            raise RuntimeError("Canceled")
        # As the library calls CreateJob, through a client from api.get_boto3_client.
        events = self.get_boto3_client("deadline", config=kwargs["config"]).meta.events
        events.emit("before-call.deadline.CreateJob", params={})
        events.emit("after-call.deadline.CreateJob", parsed={"jobId": "job-1"}, http_response=None)
        if self.after_create_job:
            self.after_create_job()
        return "job-1"


class FakeConfigFile:
    def __init__(self):
        self.settings = {
            "defaults.aws_profile_name": "studio",
            "defaults.farm_id": "farm-1",
            "defaults.queue_id": "queue-1",
            "settings.storage_profile_id": "",
            "defaults.job_attachments_file_system": "COPIED",
        }
        self.written = None

    def read_config(self):
        return dict(self.settings)

    def get_setting(self, name, config):
        return config[name]

    def set_setting(self, name, value, config):
        config[name] = value

    def write_config(self, config):
        self.written = config


class FakeBoto3:
    """This machine's AWS profiles, in the order of the AWS config files, or why they can't be read."""

    def __init__(self):
        self.available_profiles = ["studio", "default", "render"]
        self.error = None

    def Session(self):
        if self.error:
            raise self.error
        return types.SimpleNamespace(available_profiles=list(self.available_profiles))


@pytest.fixture
def deadline_api(monkeypatch):
    api = FakeApi()
    config_file = FakeConfigFile()
    boto3 = FakeBoto3()
    monkeypatch.setitem(sys.modules, "boto3", boto3)
    config = types.SimpleNamespace(config_file=config_file)
    client = types.SimpleNamespace(api=api, config=config)
    monkeypatch.setitem(sys.modules, "deadline.client", client)
    monkeypatch.setitem(sys.modules, "deadline.client.api", api)
    monkeypatch.setitem(sys.modules, "deadline.client.config", config)
    monkeypatch.setitem(sys.modules, "deadline.client.config.config_file", config_file)
    return types.SimpleNamespace(api=api, config_file=config_file, boto3=boto3)


def run(monkeypatch, capsys, command, request=None, answers=()):
    lines = [json.dumps(request or {}), *map(json.dumps, answers)]
    monkeypatch.setattr(sys, "stdin", io.StringIO("\n".join(lines) + "\n"))
    code = bridge.main(["bridge.py", command])
    events = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    return code, events


def test_status(deadline_api, monkeypatch, capsys):
    code, events = run(monkeypatch, capsys, "status")
    assert code == 0
    assert events == [
        {
            "event": "result",
            "data": {
                "profile": "studio",
                "profiles": ["(default)", "studio", "render"],
                "profileNameUnusable": False,
                "farmId": "farm-1",
                "queueId": "queue-1",
                "storageProfileId": "",
                "jobAttachmentsFileSystem": "COPIED",
                "credentialsSource": "DEADLINE_CLOUD_MONITOR_LOGIN",
                "authenticationStatus": "AUTHENTICATED",
            },
        }
    ]


@pytest.mark.parametrize(
    "profile, unusable",
    [
        # On this machine, but with a name the panel leaves out of the list.
        ("a]\n[b", True),
        ("r" * 129, True),
        (" render", True),
        ("ls\u2028sep", True),
        # Not on this machine at all, or one the panel can use.
        ("gone", False),
        ("gone]", False),
        ("render", False),
        ("default", False),
    ],
)
def test_status_says_when_the_panel_cant_use_the_profiles_name(
    deadline_api, monkeypatch, capsys, profile, unusable
):
    deadline_api.boto3.available_profiles += ["a]\n[b", "r" * 129, " render", "ls\u2028sep"]
    deadline_api.config_file.settings["defaults.aws_profile_name"] = profile
    _, events = run(monkeypatch, capsys, "status")
    data = events[-1]["data"]
    assert data["profileNameUnusable"] is unusable
    if unusable:
        assert profile not in data["profiles"]


@pytest.mark.parametrize(
    "available, profiles",
    [
        # As deadline config gui lists them: (default), then the others in the files' order.
        (["render", "default", "studio"], ["(default)", "render", "studio"]),
        ([], ["(default)"]),
        (["default"], ["(default)"]),
        # A profile named (default) would be the same choice as the default credentials.
        (["(default)", "studio"], ["(default)", "studio"]),
        # The config names sections after a profile, so names it can't have are left out.
        (
            ["studio", "a]\n[b", "pct%name", " padded", "r" * 129, "Render Farm (2)"],
            ["(default)", "studio", "Render Farm (2)"],
        ),
        # Nor line separators, which end a line for a reader that splits lines as Python does.
        (["studio", "ls\u2028sep", "ps\u2029sep", "nel\x85sep"], ["(default)", "studio"]),
    ],
)
def test_status_lists_the_aws_profiles(deadline_api, monkeypatch, capsys, available, profiles):
    deadline_api.boto3.available_profiles = available
    _, events = run(monkeypatch, capsys, "status")
    assert events[-1]["data"]["profiles"] == profiles


def test_status_has_no_aws_profiles_when_they_cant_be_read(deadline_api, monkeypatch, capsys):
    """
    Such as when an AWS file changes after the library loaded. AWS_PROFILE naming a profile that
    isn't there fails the bridge sooner, as it imports the library.
    """
    from botocore.exceptions import ProfileNotFound

    deadline_api.boto3.error = ProfileNotFound(profile="gone")
    code, events = run(monkeypatch, capsys, "status")
    assert code == 0
    data = events[-1]["data"]
    assert data["profiles"] is None
    assert data["profileNameUnusable"] is False
    assert data["profile"] == "studio"
    assert data["authenticationStatus"] == "AUTHENTICATED"


def test_login_reports_that_its_waiting(deadline_api, monkeypatch, capsys):
    _, events = run(monkeypatch, capsys, "login", {"profile": "studio"})
    assert events[0]["event"] == "message"
    assert events[-1] == {"event": "result", "data": {"message": "Logged in."}}
    # With the config it checked, which names the profile the panel shows.
    assert deadline_api.api.calls == [("login", "studio")]


@pytest.mark.parametrize("profile", ["render", "(default)", "", None])
def test_login_refuses_another_profile_than_the_config_names(
    deadline_api, monkeypatch, capsys, profile
):
    """A panel that's out of date doesn't log in to the profile the config names now."""
    request = {} if profile is None else {"profile": profile}
    code, events = run(monkeypatch, capsys, "login", request)
    assert code == 1
    [error] = events
    if profile is None:
        # The routes always send it.
        assert error["type"] == "TypeError"
    else:
        assert error["code"] == "profile-changed"
        assert error["message"].startswith("The AWS profile changed to studio outside the panel.")
    assert deadline_api.api.calls == []


QUEUE_REQUEST = {"farmId": "farm-1", "queueId": "queue-1", "profile": "studio"}


def test_farms_and_queues(deadline_api, monkeypatch, capsys):
    _, events = run(monkeypatch, capsys, "farms", {"profile": "studio"})
    assert events[-1]["data"]["farms"] == [
        {"farmId": "farm-1", "displayName": "Render", "region": "eu-west-1"},
        {"farmId": "farm-2", "displayName": "farm-2"},
    ]
    _, events = run(monkeypatch, capsys, "queues", {"farmId": "farm-2", "profile": "studio"})
    assert events[-1]["data"]["queues"] == [{"queueId": "queue-1", "displayName": "GPU"}]
    assert deadline_api.api.calls == [("list_queues", "farm-2")]
    # Without a region, the farm's own config has the one the library calls it in.
    assert deadline_api.api.farm_configs == [("list_queues", "farm-2", None)]


def test_queues_and_queue_call_the_farm_in_its_region(deadline_api, monkeypatch, capsys):
    """
    The library lists farms in every region, but calls a farm in the region the config has for
    it, or the profile's.
    """
    request = {"farmId": "farm-2", "queueId": "queue-1", "region": "eu-west-1", "profile": "studio"}
    run(monkeypatch, capsys, "queues", request)
    run(monkeypatch, capsys, "queue", request)
    assert deadline_api.api.farm_configs == [
        ("list_queues", "farm-2", "eu-west-1"),
        ("get_queue_parameter_definitions", "farm-2", "eu-west-1"),
        ("list_storage_profiles_for_queue", "farm-2", "eu-west-1"),
    ]
    # Only for the call. Choosing the farm saves it.
    assert deadline_api.config_file.written is None


def test_queue(deadline_api, monkeypatch, capsys):
    _, events = run(monkeypatch, capsys, "queue", QUEUE_REQUEST)
    assert events[-1]["data"] == {
        "parameters": [{"name": "CondaChannels", "type": "STRING", "default": "deadline-cloud"}],
        "values": {"CondaChannels": "deadline-cloud-v2 deadline-cloud"},
        "storageProfiles": [{"storageProfileId": "sp-1", "displayName": "Mac", "osFamily": None}],
    }


V2 = "deadline-cloud-v2 deadline-cloud"


@pytest.mark.parametrize(
    ("parameter", "channels"),
    [
        # Just before the deadline-cloud channel, wherever it is in the list.
        ({"default": "conda-forge deadline-cloud"}, "conda-forge deadline-cloud-v2 deadline-cloud"),
        (
            {"default": "deadline-cloud  conda-forge"},
            "deadline-cloud-v2 deadline-cloud conda-forge",
        ),
        # Before each one, as the library does.
        (
            {"default": "deadline-cloud conda-forge deadline-cloud"},
            "deadline-cloud-v2 deadline-cloud conda-forge deadline-cloud-v2 deadline-cloud",
        ),
        # Once.
        ({"default": V2}, None),
        ({"default": "deadline-cloud deadline-cloud-v2"}, None),
        # Only for the deadline-cloud channel, not a channel with it in its name or path.
        ({"default": "my-deadline-cloud s3://bucket/deadline-cloud"}, None),
        ({"default": ""}, None),
        ({}, None),
        # Not when the parameter would refuse the value.
        ({"default": "deadline-cloud", "maxLength": len(V2)}, V2),
        ({"default": "deadline-cloud", "maxLength": len(V2) - 1}, None),
        ({"default": "deadline-cloud", "allowedValues": ["deadline-cloud", V2]}, V2),
        ({"default": "deadline-cloud", "allowedValues": ["deadline-cloud"]}, None),
        # Only Conda Channels.
        ({"name": "CondaPackages", "default": "deadline-cloud"}, None),
    ],
)
def test_queue_adds_deadline_cloud_v2_to_the_conda_channels(
    deadline_api, monkeypatch, capsys, parameter, channels
):
    """The job sends it as the value, as the other Deadline Cloud submitters do."""
    definition = {"name": "CondaChannels", "type": "STRING", **parameter}
    monkeypatch.setattr(
        deadline_api.api, "get_queue_parameter_definitions", lambda **kwargs: [definition]
    )
    _, events = run(monkeypatch, capsys, "queue", QUEUE_REQUEST)
    data = events[-1]["data"]
    assert data["values"] == ({definition["name"]: channels} if channels else {})
    # The parameter keeps the queue's own default.
    assert data["parameters"] == [definition]


FARM_ID, QUEUE_ID, PROFILE_ID = "farm-" + "a" * 32, "queue-" + "b" * 32, "sp-" + "c" * 32


def test_set_defaults_saves_the_farm_queue_and_storage_profile(deadline_api, monkeypatch, capsys):
    request = {
        "farmId": FARM_ID,
        "region": "eu-west-1",
        "queueId": QUEUE_ID,
        "storageProfileId": PROFILE_ID,
        "profile": "studio",
    }
    code, _ = run(monkeypatch, capsys, "set-defaults", request)
    assert code == 0
    written = deadline_api.config_file.written
    assert written["defaults.farm_id"] == FARM_ID
    assert written["defaults.farm_region"] == "eu-west-1"
    assert written["defaults.queue_id"] == QUEUE_ID
    assert written["settings.storage_profile_id"] == PROFILE_ID


def test_set_defaults_saves_the_region_for_its_farm(monkeypatch, capsys):
    """In the library's own config, where each farm has its own region."""
    from configparser import ConfigParser

    from deadline.client.config import config_file

    written: list[ConfigParser] = []
    monkeypatch.setattr(config_file, "read_config", ConfigParser)
    monkeypatch.setattr(config_file, "write_config", written.append)
    request = {
        "farmId": FARM_ID,
        "region": "eu-west-1",
        "queueId": QUEUE_ID,
        "profile": "(default)",
    }
    code, _ = run(monkeypatch, capsys, "set-defaults", request)
    assert code == 0
    [config] = written
    assert config_file.get_setting("defaults.farm_id", config=config) == FARM_ID
    assert config_file.get_setting("defaults.farm_region", config=config) == "eu-west-1"
    assert config_file.get_setting("defaults.queue_id", config=config) == QUEUE_ID
    config_file.set_setting("defaults.farm_id", "farm-" + "d" * 32, config=config)
    assert config_file.get_setting("defaults.farm_region", config=config) == ""


def test_set_defaults_keeps_the_farms_saved_region_without_one(deadline_api, monkeypatch, capsys):
    """As the library's own dialog does, for a farm it didn't list in a region."""
    deadline_api.config_file.settings["defaults.farm_region"] = "eu-west-1"
    request = {"farmId": FARM_ID, "queueId": QUEUE_ID, "profile": "studio"}
    code, _ = run(monkeypatch, capsys, "set-defaults", request)
    assert code == 0
    assert deadline_api.config_file.written["defaults.farm_region"] == "eu-west-1"


def test_set_defaults_clears_a_default_set_to_an_empty_string(deadline_api, monkeypatch, capsys):
    request = {"farmId": FARM_ID, "queueId": QUEUE_ID, "storageProfileId": "", "profile": "studio"}
    code, _ = run(monkeypatch, capsys, "set-defaults", request)
    assert code == 0
    assert deadline_api.config_file.written["settings.storage_profile_id"] == ""


@pytest.mark.parametrize(
    "request_ids",
    [
        {"farmId": "farm-x]\n[other", "queueId": QUEUE_ID},
        {"farmId": FARM_ID, "queueId": "queue-2"},
        {"farmId": FARM_ID, "queueId": QUEUE_ID, "storageProfileId": "sp-1"},
        {"farmId": QUEUE_ID},
        {"farmId": 7},
        {"farmId": FARM_ID, "region": "eu-west-1\nfarm_id = farm-1"},
        {"farmId": FARM_ID, "region": "eu-west-1]\n[other"},
        {"farmId": FARM_ID, "region": ""},
        {"farmId": FARM_ID, "region": 7},
    ],
)
def test_set_defaults_saves_nothing_when_an_id_or_the_region_is_malformed(
    deadline_api, monkeypatch, capsys, request_ids
):
    code, events = run(monkeypatch, capsys, "set-defaults", {**request_ids, "profile": "studio"})
    assert code == 1
    assert events[-1]["event"] == "error"
    assert deadline_api.config_file.written is None


@pytest.mark.parametrize("profile", ["render", "(default)"])
def test_set_profile_saves_the_aws_profile(deadline_api, monkeypatch, capsys, profile):
    code, events = run(monkeypatch, capsys, "set-profile", {"profile": profile})
    # With the profiles as they're listed now, which the panel keeps if checking the account fails.
    data = {"profiles": ["(default)", "studio", "render"]}
    assert (code, events) == (0, [{"event": "result", "data": data}])
    written = deadline_api.config_file.written
    assert written["defaults.aws_profile_name"] == profile
    # Only the profile: the config keeps a farm, queue and storage profile for each one.
    assert {key: value for key, value in written.items() if key != "defaults.aws_profile_name"} == {
        key: value
        for key, value in deadline_api.config_file.settings.items()
        if key != "defaults.aws_profile_name"
    }


@pytest.mark.parametrize(
    "profile",
    [
        "",
        # The default credentials are (default) in the list, as the library's setting names them.
        "default",
        "gone",
        None,
        7,
        ["render"],
        "a]\n[b",
        "pct%name",
        " render",
        "render ",
        "r" * 129,
        "ls\u2028sep",
        "ps\u2029sep",
        "nel\x85sep",
    ],
)
def test_set_profile_saves_nothing_unless_this_machine_lists_the_profile(
    deadline_api, monkeypatch, capsys, profile
):
    # Each of them an AWS profile, so the name is what's refused.
    deadline_api.boto3.available_profiles += ["a]\n[b", "pct%name", " render", "r" * 129]
    deadline_api.boto3.available_profiles += ["ls\u2028sep", "ps\u2029sep", "nel\x85sep"]
    code, events = run(monkeypatch, capsys, "set-profile", {"profile": profile})
    assert code == 1
    assert events[-1]["event"] == "error"
    assert deadline_api.config_file.written is None


@pytest.mark.parametrize("profile", [None, "a]\n[b", " render", "ls\u2028sep", "r" * 129])
def test_set_profile_says_what_an_aws_profile_name_cant_have(
    deadline_api, monkeypatch, capsys, profile
):
    """As the routes say it, which check the name before the bridge does."""
    deadline_api.boto3.available_profiles += ["a]\n[b", " render", "ls\u2028sep", "r" * 129]
    code, events = run(monkeypatch, capsys, "set-profile", {"profile": profile})
    assert code == 1
    assert events[-1] == {
        "event": "error",
        "message": (
            "profile must be an AWS profile name of 1 to 128 characters, without spaces around "
            "it, control characters, line separators, brackets or %."
        ),
        "type": "ValueError",
    }
    assert deadline_api.config_file.written is None


def test_set_profile_says_that_default_is_listed_as_the_default_credentials(
    deadline_api, monkeypatch, capsys
):
    """This machine has a default profile, which status lists as (default)."""
    assert "default" in deadline_api.boto3.available_profiles
    code, events = run(monkeypatch, capsys, "set-profile", {"profile": "default"})
    assert code == 1
    assert events[-1] == {
        "event": "error",
        "message": "The AWS profile default is listed as (default).",
        "type": "ValueError",
    }
    assert deadline_api.config_file.written is None


def test_set_profile_saves_nothing_when_the_profiles_cant_be_read(
    deadline_api, monkeypatch, capsys
):
    from botocore.exceptions import ProfileNotFound

    deadline_api.boto3.error = ProfileNotFound(profile="gone")
    code, events = run(monkeypatch, capsys, "set-profile", {"profile": "(default)"})
    assert code == 1
    assert events[-1] == {
        "event": "error",
        "message": "Couldn't read the AWS profiles on this machine.",
        "type": "ValueError",
    }
    assert deadline_api.config_file.written is None


def test_each_aws_profile_keeps_its_own_farm_queue_and_storage_profile(
    tmp_path, monkeypatch, capsys
):
    """
    In the library's own config, and with the AWS profiles of a real AWS config file: switching
    shows the other profile's defaults, and switching back brings the first one's back.
    """
    from configparser import ConfigParser

    from deadline.client import api

    aws_config = tmp_path / "aws-config"
    aws_config.write_text(
        "[profile render]\nregion = eu-west-1\n[default]\nregion = us-west-2\n"
        "[profile studio]\nregion = us-west-2\n",
        encoding="utf-8",
    )
    for name in ("AWS_PROFILE", "AWS_DEFAULT_PROFILE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("AWS_CONFIG_FILE", str(aws_config))
    monkeypatch.setenv("AWS_SHARED_CREDENTIALS_FILE", str(tmp_path / "aws-credentials"))
    deadline_config = tmp_path / "deadline-config"
    monkeypatch.setenv("DEADLINE_CONFIG_FILE_PATH", str(deadline_config))
    # The account isn't checked: only the config is real here.
    monkeypatch.setattr(
        api, "get_credentials_source", lambda config: Source.DEADLINE_CLOUD_MONITOR_LOGIN
    )
    monkeypatch.setattr(api, "check_authentication_status", lambda config: Status.AUTHENTICATED)

    def call(command, request=None):
        code, events = run(monkeypatch, capsys, command, request)
        assert code == 0, events
        return events[-1]["data"]

    def shown():
        data = call("status")
        return [data[key] for key in ("profile", "farmId", "queueId", "storageProfileId")]

    studio = ["studio", FARM_ID, QUEUE_ID, PROFILE_ID]
    render = ["render", "farm-" + "1" * 32, "queue-" + "2" * 32, "sp-" + "3" * 32]
    assert call("status")["profiles"] == ["(default)", "render", "studio"]
    for profile, farm_id, queue_id, storage_profile_id in (studio, render):
        call("set-profile", {"profile": profile})
        assert shown() == [profile, "", "", ""]
        ids = {"farmId": farm_id, "queueId": queue_id, "storageProfileId": storage_profile_id}
        call("set-defaults", {**ids, "profile": profile})
    assert shown() == render
    call("set-profile", {"profile": "studio"})
    assert shown() == studio
    call("set-profile", {"profile": "render"})
    assert shown() == render
    call("set-profile", {"profile": "(default)"})
    assert shown() == ["(default)", "", "", ""]
    saved = ConfigParser()
    saved.read(deadline_config, encoding="utf-8")
    assert saved["defaults"]["aws_profile_name"] == "(default)"
    assert saved["profile-studio defaults"]["farm_id"] == FARM_ID
    assert saved["profile-render defaults"]["farm_id"] == render[1]
    # With AWS_PROFILE naming a profile that isn't there, boto3 can't list the profiles. The
    # library is imported already here; the bridge's own process fails as it imports it.
    monkeypatch.setenv("AWS_PROFILE", "gone")
    assert call("status")["profiles"] is None


def test_a_request_for_the_profile_before_a_switch_changes_nothing(tmp_path, monkeypatch, capsys):
    """
    In the library's own config: with render switched to outside the panel, a farm and queue
    chosen for studio aren't saved for either profile, and a job for them isn't submitted.
    """
    from deadline.client import api
    from deadline.client.config import config_file

    deadline_config = tmp_path / "deadline-config"
    monkeypatch.setenv("DEADLINE_CONFIG_FILE_PATH", str(deadline_config))
    config = config_file.read_config()
    for profile, farm_id in (("studio", FARM_ID), ("render", "farm-" + "1" * 32)):
        config_file.set_setting("defaults.aws_profile_name", profile, config=config)
        config_file.set_setting("defaults.farm_id", farm_id, config=config)
    config_file.write_config(config)
    saved = deadline_config.read_text(encoding="utf-8")

    def library_call(*args, **kwargs):
        raise AssertionError("The library was called for the profile before.")

    for name in ("list_farms", "list_queues", "create_job_from_job_bundle"):
        monkeypatch.setattr(api, name, library_call)
    monkeypatch.setattr(bridge, "_check_sdk_has_bool", library_call)
    stale = {"farmId": FARM_ID, "queueId": QUEUE_ID, "profile": "studio"}
    for command, request in (
        ("farms", {"profile": "studio"}),
        ("queues", stale),
        ("set-defaults", stale),
        ("submit", {**SUBMISSION, **stale}),
    ):
        code, events = run(monkeypatch, capsys, command, request)
        assert code == 1, command
        assert events == [
            {
                "event": "error",
                "message": "The AWS profile changed to render outside the panel. Check the farm and "
                "queue it shows now, then try again.",
                "type": "ProfileChanged",
                "code": "profile-changed",
            }
        ], command
    assert deadline_config.read_text(encoding="utf-8") == saved


SUBMISSION = {
    "bundleDir": "/bundles/fox",
    "profile": "studio",
    "farmId": "farm-2",
    "region": "eu-west-1",
    "queueId": "queue-2",
    "storageProfileId": "sp-1",
    "parameters": {"OutputDir": "/out", "SeedItems": "1-4"},
    "settings": {
        "name": "ComfyUI - fox",
        "priority": 70,
        "targetTaskRunStatus": "suspended",
        "maxWorkerCount": "",
        "jobAttachmentsFileSystem": "VIRTUAL",
        "requirePathsExist": True,
    },
}


@pytest.mark.parametrize(
    "command, request_body",
    [
        ("farms", {}),
        ("queues", {"farmId": "farm-2"}),
        ("queue", {"farmId": "farm-1", "queueId": "queue-1"}),
        ("set-defaults", {"farmId": FARM_ID, "queueId": QUEUE_ID}),
        ("submit", {key: value for key, value in SUBMISSION.items() if key != "profile"}),
    ],
)
@pytest.mark.parametrize("profile", ["render", "(default)", "", "default", None])
def test_requests_for_another_profile_list_save_and_submit_nothing(
    deadline_api, monkeypatch, capsys, command, request_body, profile
):
    """
    The config names studio. "", default and (default) are other profiles: the config keeps other
    farms and queues for each of them.
    """

    def library_call(*args, **kwargs):
        raise AssertionError("The library was called for another profile.")

    for name in (
        "list_farms",
        "list_queues",
        "get_queue_parameter_definitions",
        "list_storage_profiles_for_queue",
        "create_job_from_job_bundle",
    ):
        monkeypatch.setattr(deadline_api.api, name, library_call)
    monkeypatch.setattr(bridge, "_check_sdk_has_bool", library_call)
    request = request_body if profile is None else {**request_body, "profile": profile}
    code, events = run(monkeypatch, capsys, command, request)
    assert code == 1
    [error] = events
    if profile is None:
        # The routes always send it.
        assert error["type"] == "TypeError"
        assert "code" not in error
    else:
        assert error["code"] == "profile-changed"
        assert error["message"].startswith("The AWS profile changed to studio outside the panel.")
    assert deadline_api.config_file.written is None


@pytest.mark.parametrize(
    "configured, shown", [("render", "render"), ("", "(default)"), ("default", "(default)")]
)
def test_a_refused_request_names_the_profile_the_config_has(
    deadline_api, monkeypatch, capsys, configured, shown
):
    deadline_api.config_file.settings["defaults.aws_profile_name"] = configured
    _, events = run(monkeypatch, capsys, "farms", {"profile": "studio"})
    assert events[-1]["message"] == (
        f"The AWS profile changed to {shown} outside the panel. Check the farm and queue it shows "
        "now, then try again."
    )


@pytest.mark.parametrize(
    "configured, sent",
    [
        ("", "(default)"),
        ("default", "(default)"),
        ("(default)", ""),
        ("(default)", "default"),
        ("", "default"),
    ],
)
def test_a_refusal_for_another_name_of_the_default_profile_doesnt_name_a_change_of_profile(
    deadline_api, monkeypatch, capsys, configured, sent
):
    """The panel shows each of them as (default), but the config keeps a farm and queue for each."""
    deadline_api.config_file.settings["defaults.aws_profile_name"] = configured
    code, events = run(monkeypatch, capsys, "set-defaults", {"profile": sent, "farmId": FARM_ID})
    assert code == 1
    assert events == [
        {
            "event": "error",
            "message": "The Deadline Cloud configuration changed outside the panel. Check the farm "
            "and queue it shows now, then try again.",
            "type": "ProfileChanged",
            "code": "profile-changed",
        }
    ]
    assert deadline_api.config_file.written is None


def test_submit_streams_progress_and_asks_to_confirm(deadline_api, monkeypatch, capsys):
    code, events = run(monkeypatch, capsys, "submit", SUBMISSION, answers=[{"accept": True}])
    assert code == 0
    assert [event["event"] for event in events] == [
        "progress",
        "progress",
        "message",
        "confirm",
        "creating",
        "created",
        "result",
    ]
    assert events[5] == {
        "event": "created",
        "jobId": "job-1",
        "farmId": "farm-2",
        "queueId": "queue-2",
    }
    assert events[0] == {
        "event": "progress",
        "stage": "hashing",
        "progress": 50.0,
        "message": "Uploading 1 of 2",
    }
    assert events[3] == {"event": "confirm", "message": "Upload 2 files?", "default": True}
    assert events[-1]["data"] == {"jobId": "job-1", "farmId": "farm-2", "queueId": "queue-2"}

    _, bundle_dir, kwargs = deadline_api.api.calls[-1]
    assert bundle_dir == "/bundles/fox"
    assert kwargs["job_parameters"] == [
        {"name": "OutputDir", "value": "/out"},
        {"name": "SeedItems", "value": "1-4"},
    ]
    assert kwargs["name"] == "ComfyUI - fox"
    assert kwargs["priority"] == 70
    assert kwargs["target_task_run_status"] == "SUSPENDED"
    assert kwargs["job_attachments_file_system"] == "VIRTUAL"
    assert kwargs["require_paths_exist"] is True
    # An empty setting leaves the queue's default.
    assert "max_worker_count" not in kwargs
    assert kwargs["submitter_name"] == "ComfyUI"
    config = kwargs["config"]
    assert (config["defaults.farm_id"], config["defaults.queue_id"]) == ("farm-2", "queue-2")
    # The library creates the job, and uploads with the queue's role, in the farm's region.
    assert config["defaults.farm_region"] == "eu-west-1"
    assert config["settings.storage_profile_id"] == "sp-1"
    # The farm and queue are for this job only, not saved as the defaults.
    assert deadline_api.config_file.written is None


@pytest.mark.parametrize(
    "answers",
    [
        [{"accept": False}],
        [],
        ["not an object"],
        # Only true is a yes, not other values that are truthy.
        [{"accept": "yes"}],
        [{"accept": 1}],
        [{"accept": "false"}],
    ],
)
def test_submit_stops_unless_confirmed(deadline_api, monkeypatch, capsys, answers):
    code, events = run(monkeypatch, capsys, "submit", SUBMISSION, answers=answers)
    assert code == 1
    assert events[-1] == {"event": "error", "message": "Canceled", "type": "RuntimeError"}


def test_rejects_unknown_commands_and_bad_requests(deadline_api, monkeypatch, capsys):
    code, events = run(monkeypatch, capsys, "delete-farm")
    assert code == 2
    assert events[0]["event"] == "error"
    monkeypatch.setattr(sys, "stdin", io.StringIO("[1]\n"))
    assert bridge.main(["bridge.py", "farms"]) == 1
    assert "isn't a JSON object" in capsys.readouterr().out


def test_submit_keeps_library_output_off_the_events(deadline_api, monkeypatch, capsys):
    create = deadline_api.api.create_job_from_job_bundle

    def noisy(job_bundle_dir, **kwargs):
        print("Submitting to Queue: GPU")
        return create(job_bundle_dir, **kwargs)

    monkeypatch.setattr(deadline_api.api, "create_job_from_job_bundle", noisy)
    lines = [json.dumps(SUBMISSION), json.dumps({"accept": True})]
    monkeypatch.setattr(sys, "stdin", io.StringIO("\n".join(lines) + "\n"))
    assert bridge.main(["bridge.py", "submit"]) == 0
    out, err = capsys.readouterr()
    assert all(json.loads(line)["event"] for line in out.splitlines())
    assert "Submitting to Queue: GPU" in err


INSTALLER_URL = "https://downloads.deadlinecloud.amazonaws.com/submitters/latest/windows/x.exe"


def fake_update_check(deadline_api, monkeypatch, result: UpdateCheckResult) -> list[dict]:
    """The library's update check, returning result. Returns the arguments of each call."""
    calls: list[dict] = []

    def safe_check_for_updates(**kwargs):
        calls.append(kwargs)
        return result

    monkeypatch.setattr(
        deadline_api.api, "safe_check_for_updates", safe_check_for_updates, raising=False
    )
    return calls


def test_update_check_asks_the_library_about_this_submitter(deadline_api, monkeypatch, capsys):
    newer = UpdateCheckResult(
        status=UpdateCheckStatus.SUCCESS,
        current_version="0.2.0",
        update_available=True,
        latest_version="0.3.0",
        download_url=INSTALLER_URL,
    )
    calls = fake_update_check(deadline_api, monkeypatch, newer)
    code, events = run(monkeypatch, capsys, "update-check", {"currentVersion": "0.2.0"})
    assert code == 0
    assert events == [
        {
            "event": "result",
            "data": {
                "status": "success",
                "updateAvailable": True,
                "currentVersion": "0.2.0",
                "latestVersion": "0.3.0",
                "downloadUrl": INSTALLER_URL,
            },
        }
    ]
    # The name the Deadline Cloud submitters' manifest lists it by.
    assert calls == [{"integration_name": "deadline-cloud-for-comfyui", "current_version": "0.2.0"}]


@pytest.mark.parametrize(
    "status",
    [
        UpdateCheckStatus.NETWORK_ERROR,
        UpdateCheckStatus.TIMEOUT_ERROR,
        UpdateCheckStatus.PARSE_ERROR,
        UpdateCheckStatus.INVALID_VERSION,
        UpdateCheckStatus.INTEGRATION_NOT_FOUND,
        UpdateCheckStatus.UNEXPECTED_ERROR,
    ],
)
def test_update_check_reports_the_librarys_status(deadline_api, monkeypatch, capsys, status):
    """The library returns a failure rather than raising, and routes.py shows nothing for it."""
    failed = UpdateCheckResult(status=status, current_version="0.2.0", error_message="Offline")
    fake_update_check(deadline_api, monkeypatch, failed)
    code, events = run(monkeypatch, capsys, "update-check", {"currentVersion": "0.2.0"})
    assert code == 0
    assert events[-1]["data"] == {
        "status": status.value,
        "updateAvailable": False,
        "currentVersion": "0.2.0",
        "latestVersion": None,
        "downloadUrl": None,
    }


@pytest.mark.parametrize(
    "request_version",
    [{}, {"currentVersion": None}, {"currentVersion": 2}, {"currentVersion": ""}]
    + [
        {"currentVersion": version}
        for version in ("latest", "0.2.0\n", " 0.2.0", "0.2.0.post1+g1234", "1.2.3.4.5", "0..2")
    ],
)
def test_update_check_needs_a_release_version(deadline_api, monkeypatch, capsys, request_version):
    calls = fake_update_check(
        deadline_api,
        monkeypatch,
        UpdateCheckResult(status=UpdateCheckStatus.SUCCESS, current_version=""),
    )
    code, events = run(monkeypatch, capsys, "update-check", request_version)
    assert code == 1
    assert events[-1]["event"] == "error"
    assert "currentVersion" in events[-1]["message"]
    assert calls == []


def test_update_notifications_off_saves_the_setting(deadline_api, monkeypatch, capsys):
    code, events = run(monkeypatch, capsys, "update-notifications-off")
    assert code == 0
    assert events == [{"event": "result", "data": {}}]
    written = deadline_api.config_file.written
    assert written["settings.submitter_update_notification"] == "false"
    # The rest of the config stays as it was.
    assert written["defaults.farm_id"] == "farm-1"


def test_update_notifications_off_turns_off_every_submitters_check(monkeypatch, capsys):
    """
    In the library's own config, the setting is in [settings], not a profile's section, and
    the library's check then makes no request.
    """
    from configparser import ConfigParser

    from deadline.client.api import _update_checker
    from deadline.client.config import config_file

    config = ConfigParser()
    config["defaults"] = {"aws_profile_name": "studio"}
    written: list[ConfigParser] = []
    monkeypatch.setattr(config_file, "read_config", lambda: config)
    monkeypatch.setattr(config_file, "write_config", written.append)
    code, _ = run(monkeypatch, capsys, "update-notifications-off")
    assert code == 0
    assert written == [config]
    assert config.get("settings", "submitter_update_notification") == "false"
    assert dict(config["defaults"]) == {"aws_profile_name": "studio"}

    def fetch_manifest():
        raise AssertionError("The update check got the manifest after it was turned off.")

    monkeypatch.setattr(_update_checker, "_fetch_manifest", fetch_manifest)
    result = _update_checker.safe_check_for_updates("deadline-cloud-for-comfyui", "0.0.1")
    assert (result.status, result.update_available) == (UpdateCheckStatus.SUCCESS, False)


def test_progress_events_are_throttled(monkeypatch, capsys):
    clock = iter([0.0, 0.5, 1.2, 1.3])
    monkeypatch.setattr(bridge.time, "monotonic", lambda: next(clock))
    monkeypatch.setattr(bridge, "_protocol", sys.stdout)
    report = bridge._progress("uploading")
    for progress in (10, 20, 30, 100):
        assert report(types.SimpleNamespace(progress=progress, progressMessage=""))
    reported = [json.loads(line)["progress"] for line in capsys.readouterr().out.splitlines()]
    # 20 came too soon after 10, but 100 always shows.
    assert reported == [10, 30, 100]


def _bundle(tmp_path, parameter_type):
    (tmp_path / "template.yaml").write_text(
        f"parameterDefinitions:\n- name: Attach\n  type: {parameter_type}\n"
    )
    return str(tmp_path)


def _fake_sdk(monkeypatch, members):
    model = types.SimpleNamespace(
        shape_for=lambda name: types.SimpleNamespace(members=members),
    )
    session = types.SimpleNamespace(get_service_model=lambda name: model)
    sdk_session = types.SimpleNamespace(get_session=lambda: session)
    botocore = types.SimpleNamespace(__version__="1.2.3", session=sdk_session)
    monkeypatch.setitem(sys.modules, "botocore", botocore)
    monkeypatch.setitem(sys.modules, "botocore.session", sdk_session)


@pytest.mark.parametrize("parameter_type", ["BOOL", "bool"])
def test_submit_stops_before_uploading_if_the_sdk_cant_send_bool(
    deadline_api, monkeypatch, capsys, tmp_path, parameter_type
):
    _fake_sdk(monkeypatch, ["int", "float", "string", "path"])
    request = {**SUBMISSION, "bundleDir": _bundle(tmp_path, parameter_type)}
    code, events = run(monkeypatch, capsys, "submit", request)
    assert code == 1
    assert "botocore 1.2.3" in events[-1]["message"]
    assert "pip install --upgrade boto3" in events[-1]["message"]
    assert deadline_api.api.calls == []


def test_submit_goes_ahead_when_the_sdk_can_send_bool(deadline_api, monkeypatch, capsys, tmp_path):
    _fake_sdk(monkeypatch, ["int", "float", "string", "path", "bool"])
    request = {**SUBMISSION, "bundleDir": _bundle(tmp_path, "BOOL")}
    code, _ = run(monkeypatch, capsys, "submit", request, answers=[{"accept": True}])
    assert code == 0


def test_submit_doesnt_need_a_newer_sdk_without_a_bool_parameter(
    deadline_api, monkeypatch, capsys, tmp_path
):
    _fake_sdk(monkeypatch, ["int", "float", "string", "path"])
    request = {**SUBMISSION, "bundleDir": _bundle(tmp_path, "STRING")}
    code, _ = run(monkeypatch, capsys, "submit", request, answers=[{"accept": True}])
    assert code == 0


def test_submit_reports_a_created_job_before_a_later_failure(deadline_api, monkeypatch, capsys):
    """Waiting for the job or a hook can fail after CreateJob, and the job still runs."""

    def timed_out():
        raise RuntimeError("Timed out waiting for the job to be created")

    deadline_api.api.after_create_job = timed_out
    code, events = run(monkeypatch, capsys, "submit", SUBMISSION, answers=[{"accept": True}])
    assert code == 1
    assert [event["event"] for event in events][-3:] == ["creating", "created", "error"]
    assert events[-2]["jobId"] == "job-1"


def test_submit_registers_its_job_creation_events_once(deadline_api, monkeypatch, capsys):
    """A cached client gets the handlers once, however often the library asks for it."""
    run(monkeypatch, capsys, "submit", SUBMISSION, answers=[{"accept": True}])
    deadline_api.api.get_boto3_client("deadline")
    run(monkeypatch, capsys, "submit", SUBMISSION, answers=[{"accept": True}])
    handlers = deadline_api.api.client.meta.events.handlers
    assert len(handlers["before-call.deadline.CreateJob"]) == 1
    assert len(handlers["after-call.deadline.CreateJob"]) == 1


def _embedded_python_path(tmp_path: Path) -> list[str]:
    """sys.path of ComfyUI portable's embedded Python, after its ._pth file imported site."""
    python = tmp_path / "python_embeded"
    site_packages = python / "Lib" / "site-packages"
    return [
        str(python / "python313.zip"),
        str(python),
        str(tmp_path / "ComfyUI"),
        str(site_packages),
        # pywin32.pth in ComfyUI's site-packages adds folders inside it.
        str(site_packages / "win32" / "lib"),
    ]


def _dependencies(tmp_path: Path) -> Path:
    dependencies = tmp_path / "dependencies"
    (dependencies / "win32").mkdir(parents=True)
    (dependencies / "pywin32.pth").write_text("win32\n")
    return dependencies


def test_dependencies_replace_comfyuis_site_packages_when_site_ran(monkeypatch, tmp_path):
    """On ComfyUI portable, a ._pth file runs site despite -S, so ComfyUI's packages are dropped."""
    path = _embedded_python_path(tmp_path)
    monkeypatch.setattr(sys, "path", list(path))
    dependencies = _dependencies(tmp_path)

    bridge._use_dependencies(str(dependencies), site_ran=True)

    assert sys.path == [*path[:3], str(dependencies), str(dependencies / "win32")]


def test_dependencies_are_added_after_the_path_when_site_didnt_run(monkeypatch, tmp_path):
    """-S kept site from running, so sys.path has no site-packages to drop."""
    path = _embedded_python_path(tmp_path)[:3]
    monkeypatch.setattr(sys, "path", list(path))
    dependencies = _dependencies(tmp_path)

    bridge._use_dependencies(str(dependencies), site_ran=False)

    assert sys.path == [*path, str(dependencies), str(dependencies / "win32")]
