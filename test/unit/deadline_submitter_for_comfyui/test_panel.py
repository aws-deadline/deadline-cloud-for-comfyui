# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
"""
Compiles the panel's TypeScript and runs deadline_ui.js in Node with ComfyUI's app and api modules
stubbed out, to check how submitting orders itself against planning and the server's events. It
needs the build tools that `npm ci` in frontend/ installs, and is skipped without them.
"""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

from deadline.comfyui_submitter import submit

NODE = shutil.which("node")
FRONTEND = Path(__file__).resolve().parents[3] / "frontend"
TSC = FRONTEND / "node_modules" / ".bin" / ("tsc.cmd" if os.name == "nt" else "tsc")
MISSING_TOOLS = NODE is None or not TSC.exists()
# CI sets this so that the frontend job fails, rather than passing with no panel tests run.
if MISSING_TOOLS and os.environ.get("COMFYUI_DEADLINE_REQUIRE_PANEL_TESTS") == "1":
    raise RuntimeError("The panel tests need Node.js, and npm ci run in frontend/")
pytestmark = pytest.mark.skipif(MISSING_TOOLS, reason="Needs Node.js, and npm ci run in frontend/")

PANEL = Path(__file__).parent / "panel"


@pytest.fixture(scope="module")
def ui_source(tmp_path_factory) -> str:
    """The compiled deadline_ui.js. It's built into a temporary folder, not the extension's."""
    out = tmp_path_factory.mktemp("panel-build")
    result = subprocess.run(
        [str(TSC), "-p", str(FRONTEND), "--outDir", str(out)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return (out / "deadline_ui.js").read_text(encoding="utf-8")


@pytest.fixture
def run_scenario(tmp_path, ui_source):
    return lambda scenario: _run_scenario(tmp_path, ui_source, scenario)


def _run_scenario(tmp_path: Path, ui_source: str, scenario: str) -> dict:
    # deadline_ui.js imports ../../scripts/app.js and ../../scripts/api.js.
    (tmp_path / "scripts").mkdir()
    for name in ("app.js", "api.js"):
        shutil.copy(PANEL / name, tmp_path / "scripts" / name)
    shutil.copy(PANEL / "harness.mjs", tmp_path / "harness.mjs")
    web = tmp_path / "extension" / "web"
    web.mkdir(parents=True)
    # The harness reads the panel's state, and what a queue field shows, through these exports,
    # which only the copy has. Exporting the section helpers also makes the module fail to load,
    # and every scenario fail, if one of them is missing.
    exports = (
        "\nexport { state as __state, queueParameterValue as __queueParameterValue,"
        " RENDERERS as __renderers, formFromRequirements as __formFromRequirements,"
        " requirementsFromForm as __requirementsFromForm, editHostForm as __editHostForm,"
        " createView as __createView, renderQueueParameters as __renderQueueParameters,"
        " PANEL_SECTIONS as __panelSections, POPOVER_SECTIONS as __popoverSections,"
        " loadQueue as __loadQueue, loadQueues as __loadQueues, loadFarms as __loadFarms,"
        " attachmentEdits as __attachmentEdits, workflowEdits as __workflowEdits,"
        " answerConfirmation as __answerConfirmation, cancelSubmission as __cancelSubmission };\n"
    )
    (web / "deadline_ui.js").write_text(ui_source + exports, encoding="utf-8")
    (tmp_path / "package.json").write_text('{"type": "module"}')
    # Our job template's parameters, for the scenarios that lay out the panel as it shows them.
    template = yaml.safe_load(submit.JOB_TEMPLATE.read_text(encoding="utf-8"))
    (tmp_path / "template_parameters.json").write_text(json.dumps(template["parameterDefinitions"]))
    completed = subprocess.run(
        [str(NODE), "--no-warnings", str(tmp_path / "harness.mjs"), scenario],
        capture_output=True,
        # Node writes UTF-8, whatever the locale's encoding, such as cp1252 on Windows.
        encoding="utf-8",
        timeout=60,
        cwd=tmp_path,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    return json.loads(completed.stdout.strip().splitlines()[-1])


NEW = {"image": "new.png", "attachments": ["/input/new.png"]}


def test_submitting_an_edit_before_replanning_waits_for_the_new_plan(run_scenario):
    result = run_scenario("edited-before-replanning")
    assert result["jobsAfterEdit"] == []
    assert result["replanned"]
    # Only a newer plan from the same tab replaces a waiting one.
    assert result["planClientIds"] == ["tab-1", "tab-1"]
    [job] = result["jobs"]
    assert {key: job[key] for key in NEW} == NEW
    # The server sends the submission's events to this tab only.
    assert job["clientId"] == "tab-1"


def test_submitting_while_planning_waits_for_the_plan(run_scenario):
    result = run_scenario("edited-while-planning")
    assert result["canSubmitWhilePlanning"] is False
    assert result["jobsWhilePlanning"] == []
    [job] = result["jobs"]
    assert {key: job[key] for key in NEW} == NEW


def test_a_confirmation_before_the_response_is_shown(run_scenario):
    result = run_scenario("early-confirm")
    assert result["submission"]["confirm"] == {
        "message": "Upload 5 GB?",
        "default": True,
        "promptId": "prompt-1",
    }
    assert result["submission"]["starting"] is False


def answer(prompt_id: str, accept: bool) -> dict:
    return {"submissionId": "a" * 32, "clientId": "tab-1", "promptId": prompt_id, "accept": accept}


def test_confirmation_answers_name_their_prompt_and_the_submitting_client(run_scenario):
    """The server only takes an answer that names the prompt pending now."""
    result = run_scenario("answer-confirmation")
    assert result == {"answers": [answer("prompt-1", True)], "pending": None}


def test_a_new_confirmation_survives_an_earlier_answer_finishing(run_scenario):
    result = run_scenario("answer-while-next-prompt-arrives")
    assert result["answersWhileFirstPending"] == [answer("prompt-1", True)]
    assert result["nextPrompt"] == {
        "message": "Run hooks?",
        "default": False,
        "promptId": "prompt-2",
    }
    # Each answer names the prompt it was shown with, so the first can't answer the second.
    assert result["answers"] == [answer("prompt-1", True), answer("prompt-2", False)]
    assert result["pending"] is None


def test_cancel_requests_include_the_submitting_client(run_scenario):
    assert run_scenario("cancel-submission")["cancels"] == [
        {"submissionId": "a" * 32, "clientId": "tab-1"}
    ]


def test_a_submission_finished_before_the_response_is_cleared(run_scenario):
    result = run_scenario("early-submitted")
    assert result["submission"] is None
    assert result["canSubmit"] is True
    assert "success" in result["toasts"]


@pytest.mark.parametrize(
    ("scenario", "default"),
    [
        # The queue's Conda Channels with deadline-cloud-v2, which the job sends.
        ("queue-default", "deadline-cloud-v2 deadline-cloud"),
        # The submitter's configured channels win over the queue's.
        ("queue-configured", "s3://bucket/Conda/Default conda-forge"),
    ],
)
def test_a_queue_parameter_sends_its_default_until_edited_and_again_when_cleared(
    run_scenario, scenario, default
):
    """An empty value would replace the queue's default, such as its conda channels."""
    assert run_scenario(scenario) == {
        "unedited": default,
        "edited": "my-channel",
        "cleared": default,
    }


def test_a_queue_parameter_the_template_defines_defaults_to_the_templates_value(run_scenario):
    """Conda Packages goes back to the job's comfy, not the queue's empty default."""
    result = run_scenario("queue-template-value")
    assert result == {
        "shown": "comfy",
        "unedited": "comfy",
        "edited": "comfy my-nodes",
        "cleared": "comfy",
        "shownAfterClearing": "comfy",
    }


def test_every_attachment_is_listed_and_can_be_removed_or_restored(run_scenario):
    result = run_scenario("all-attachments")
    planned = [f"/input/image-{index}.png" for index in range(105)]
    external = "/outside/review-me.png"
    assert result["listed"] == [
        *planned,
        external,
        "/outside/frames",
        "/manual/clip.mov",
        "/manual/frames",
    ]
    assert result["removedRowClass"] == "dl-removed"
    assert result["sentAfterRemoving"] == {
        "filenames": [*planned, "/manual/clip.mov"],
        "directories": ["/outside/frames", "/manual/frames"],
    }
    assert result["listedAfterRemovingManual"] == [*planned, external, "/outside/frames"]
    assert result["sentAfterRestoring"] == {
        "filenames": [*planned, external],
        "directories": ["/outside/frames"],
    }


def test_attachment_lists_keep_independent_scroll_positions_when_updated(run_scenario):
    result = run_scenario("all-attachments")
    assert result["scrollAfterRemoving"] == 640
    assert result["scrollAfterRestoring"] == 640
    assert result["inputScrollAfterAddingModels"] == 640
    assert result["newModelScroll"] == 0
    assert result["scrollAfterRemovingModel"] == {"inputs": 640, "models": 320}
    assert result["scrollAfterRestoringModel"] == {"inputs": 640, "models": 320}
    assert result["inputScrollAfterModelsDisappear"] == 640
    assert result["attachmentsStillOpen"] is True


def test_a_custom_node_pack_can_be_removed_and_added_back(run_scenario):
    """A pack can hold keys in its settings, which anyone who can use the queue could read."""
    result = run_scenario("all-attachments")
    assert result["packRow"].startswith("studio-nodes (3.2 GB in 12,500 files)")
    # A job uploads a large pack until the artist removes it.
    assert (
        "The custom node pack studio-nodes is 3.2 GB in 12,500 files." in result["largePackStatus"]
    )
    assert "The custom node pack" not in result["packStatus"]
    assert result["packRowRemoved"] == "dl-removed"
    assert "Not attaching the custom nodes in studio-nodes." in result["packStatus"]
    assert result["excludedNodes"] == ["studio-nodes"]
    assert "Not attaching the custom nodes" not in result["packStatusAfterRestoring"]
    assert result["excludedNodesAfterRestoring"] == []


def test_a_model_is_removed_by_its_folder_and_name(run_scenario):
    """Two models with the same file name, in different folders, are removed one at a time."""
    result = run_scenario("same-name-models")
    assert result["excludedModels"] == ["loras/shared.safetensors"]


def test_host_requirement_values_without_a_checkbox_are_kept(run_scenario):
    """aarch64 has no checkbox, so CPU architecture stays a custom attribute with both values."""
    assert run_scenario("host-round-trip")["requirements"] == {
        "attributes": [
            {"name": "attr.worker.os.family", "anyOf": ["linux"]},
            {"name": "attr.worker.cpu.arch", "anyOf": ["x86_64", "aarch64"]},
        ],
        "amounts": [{"name": "amount.worker.gpu", "min": 1}],
    }


def test_bool_parameters_are_read_as_openjd_reads_them(run_scenario):
    """So the attachments agree with what the job does with Attach Custom Nodes."""
    assert run_scenario("parse-bool")["values"] == [True] * 6 + [False] * 6 + [None] * 5


def test_an_earlier_queues_details_dont_replace_the_chosen_queues(run_scenario):
    """The queue parameters and storage profiles sent are the chosen queue's."""
    assert run_scenario("late-queue-details") == {"queueParameters": ["Queue2Parameter"]}


def test_a_farm_or_queue_the_panel_doesnt_list_isnt_submitted_to(run_scenario):
    assert run_scenario("target-not-listed") == {
        "queueId": "",
        # Not chosen for the next queue, rather than None, so the account's default can fill it.
        "storageProfileId": None,
        "canSubmitUnlisted": False,
        "canSubmitWithoutFarms": False,
    }


def test_requests_for_a_farm_name_the_region_it_was_listed_in(run_scenario):
    """So its queues and jobs aren't looked for in the profile's region."""
    assert run_scenario("farm-region")["requests"] == [
        ["/deadline/cloud/queues", "farm-1", "eu-west-1"],
        ["/deadline/cloud/queue", "farm-1", "eu-west-1"],
        ["/deadline/jobs", "farm-1", "eu-west-1"],
        ["/deadline/cloud/queues", "farm-2", None],
        ["/deadline/cloud/set-defaults", "farm-2", None],
        ["/deadline/cloud/queue", "farm-2", None],
        ["/deadline/cloud/set-defaults", "farm-2", None],
        ["/deadline/jobs", "farm-2", None],
        ["/deadline/cloud/queues", "farm-1", "eu-west-1"],
        ["/deadline/cloud/set-defaults", "farm-1", "eu-west-1"],
    ]


def test_switching_queues_forgets_the_previous_queues_details(run_scenario):
    """Nothing from queue 1, its parameters or its storage profile, is shown or sent to queue 2."""
    result = run_scenario("switch-queue")
    assert result["queue1Sent"] == {
        "parameters": {"Queue1Parameter": "for queue 1", "Shared": "edited for queue 1"},
        "storageProfileId": "sp-1",
    }
    assert result["canSubmitBeforeSwitching"] is True
    assert result["queueWhileLoading"] is None
    assert result["queueParametersWhileLoading"] == []
    assert result["canSubmitWhileLoading"] is False
    assert result["blockerWhileLoading"] == "Loading the queue's details…"
    assert result["sentWhileLoading"] is None
    assert result["canSubmitLoaded"] is True
    # Shared has the same name on both queues, but its edit was for queue 1.
    assert result["queue2Sent"] == {
        "queueId": "queue-2",
        "parameters": {"Queue2Parameter": "for queue 2"},
        "storageProfileId": "",
    }


def test_submit_waits_for_the_latest_queue_details(run_scenario):
    result = run_scenario("pending-queue-details")
    assert result["canSubmitWhilePending"] is False
    assert result["blockerWhilePending"] == "Loading the queue's details…"
    assert result["sentWhilePending"] is None
    # An earlier answer for the same queue came last, and was ignored.
    assert result["parameters"] == ["Newer"]
    assert result["profiles"] == ["sp-new"]
    assert result["canSubmitLoaded"] is True
    assert result["blockerLoaded"] is None
    # Details that fail to load keep Submit off, and Submit says why.
    assert result["queueFailed"] is None
    assert result["canSubmitFailed"] is False
    assert result["blockerFailed"].startswith("Couldn't load the queue's details:")
    assert "ThrottlingException" in result["blockerFailed"]


def test_a_storage_profile_of_none_survives_reloading_the_account(run_scenario):
    """None is a choice, not a missing value that the account's default fills in again."""
    result = run_scenario("storage-profile-none")
    # The default isn't dropped while the queue's details load.
    assert result["whileLoading"] == {"storageProfileId": "sp-1", "canSubmit": False}
    assert result["defaultSent"] == "sp-1"
    assert result["afterReload"] == ""
    assert result["noneSent"] == ""
    assert result["savedDefaults"] == [""]


def test_a_default_storage_profile_the_queue_doesnt_list_needs_a_choice(run_scenario):
    """Submitting without it would upload files that are on shared storage, without saying so."""
    result = run_scenario("storage-profile-cleared")
    assert result["storageProfileId"] is None
    assert result["canSubmit"] is False
    assert "doesn't list the storage profile sp-gone" in result["blocker"]
    assert result["sentBeforeChoosing"] is None
    assert result["canSubmitAfterNone"] is True
    assert result["blockerAfterNone"] is None
    assert result["noneSent"] == ""


def test_attachment_changes_stay_with_their_workflow(run_scenario):
    """A file added to workflow A, or removed from it, doesn't change workflow B's job."""
    result = run_scenario("workflow-attachments")
    in_a = {
        "attachments": {"filenames": ["/manual/clip.mov"], "directories": []},
        "excludedModels": ["checkpoints/sd.safetensors"],
    }
    assert result["fromA"] == in_a
    assert result["fromB"] == {
        "attachments": {"filenames": ["/input/old.png"], "directories": []},
        "excludedModels": [],
    }
    # Back in A, its changes are as the artist left them.
    assert result["backInA"] == in_a


def test_a_file_dialog_that_closes_after_switching_workflows_adds_nothing(run_scenario):
    result = run_scenario("late-file-dialog")
    assert result["fromB"] == ["/input/old.png"]
    assert result["fromA"] == ["/input/old.png"]
    assert "warn" in result["toasts"]


FOLDER = "/input/cats"
FOLDER_FILES = [f"{FOLDER}/cat-{index}.png" for index in range(5000)]
LOOSE_FILES = ["/input/fox.png", "/input/mask.png", "/input/owl.png"]


def test_a_folder_loaders_folder_is_one_row_until_it_is_opened(run_scenario):
    """A dataset folder of thousands of files doesn't render a row for each until it's opened."""
    result = run_scenario("attachment-folders")
    collapsed = result["collapsed"]
    assert collapsed["listed"] == [*LOOSE_FILES, FOLDER]
    assert collapsed["folder"] == f"▸ {FOLDER} (5,000 files)✕"
    assert collapsed["expanded"] == "false"
    opened = result["opened"]
    assert opened["rows"] == 4 + 5000
    assert opened["folder"].startswith(f"▾ {FOLDER} (5,000 files)")
    assert opened["expanded"] == "true"
    # Each file is listed by its path in the folder.
    assert (opened["first"], opened["firstClass"]) == ("cat-0.png✕", "dl-nested")
    assert result["closed"]["rows"] == 4
    assert result["closed"]["expanded"] == "false"


def test_one_click_removes_a_folder_and_add_back_restores_every_file(run_scenario):
    result = run_scenario("attachment-folders")
    removed = result["folderRemoved"]
    assert removed["sent"] == {"filenames": LOOSE_FILES, "directories": []}
    assert removed["folder"] == f"▸ {FOLDER} (5,000 files)Add back"
    assert removed["folderClass"] == "dl-folder dl-removed"
    assert removed["rows"] == 4
    restored = result["folderRestored"]
    assert restored["sent"] == {"filenames": [*LOOSE_FILES, *FOLDER_FILES], "directories": []}
    assert restored["folderClass"] == "dl-folder"


def test_a_file_removed_from_an_open_folder_leaves_the_rest_attached(run_scenario):
    result = run_scenario("attachment-folders")
    removed = result["fileRemoved"]
    kept = [path for path in FOLDER_FILES if path != f"{FOLDER}/cat-42.png"]
    assert removed["sent"] == {"filenames": [*LOOSE_FILES, *kept], "directories": []}
    assert removed["folder"] == f"▾ {FOLDER} (4,999 of 5,000 files)✕"
    assert removed["fileRow"] == "cat-42.pngAdd back"
    assert removed["fileClass"] == "dl-nested dl-removed"
    # The list stays where the artist scrolled it.
    assert removed["scroll"] == 900
    # The folder's ✕ removes the rest, and Add back restores every file, with the one removed on
    # its own.
    assert result["removedWhileOpen"]["sent"] == {"filenames": LOOSE_FILES, "directories": []}
    assert result["removedWhileOpen"]["scroll"] == 900
    assert result["restoredWhileOpen"]["sent"] == {
        "filenames": [*LOOSE_FILES, *FOLDER_FILES],
        "directories": [],
    }


BUTTONS = "Additional settingsSubmit"
CHECKING = "Checking your Deadline Cloud credentials…"


def test_the_popover_shows_one_submission_and_then_the_job_it_created(run_scenario):
    result = run_scenario("popover")
    assert result["name"] == "Job name"
    assert result["uploading"] == [BUTTONS, "foxUploading input files · 42%Cancel"]
    # Until the next submit, and each time the popover opens. There's no list of jobs.
    assert result["submitted"] == [BUTTONS, "Submitted fox as job-1"]
    assert result["copied"] == ["job-1"]
    assert result["reopened"] == [BUTTONS, "Submitted fox as job-1"]
    assert result["next"] == [BUTTONS, "Submitted owl as job-2"]
    # A submit that fails or is canceled shows its toast, and leaves no row for the job before.
    assert result["afterFailure"] == [BUTTONS]
    assert result["afterCancel"] == [BUTTONS]
    assert result["partsWithoutTarget"] == [
        "Choose a farm and queue in Additional settings first.",
        BUTTONS,
    ]
    assert result["partsWhileChecking"] == [CHECKING, BUTTONS]


def test_a_workflow_that_cant_be_planned_doesnt_count_the_last_ones_warnings(run_scenario):
    result = run_scenario("stale-warnings")
    assert result["planned"] == ["This job has 1 warning. See Additional settings.", BUTTONS]
    assert result["failed"] == ["This job is over Deadline Cloud's limits.", BUTTONS]


def test_the_popover_shows_the_pairing_warning_in_full_and_counts_the_others(run_scenario):
    """Lists matched one to one are easy to miss, so the popover says so, not just a count."""
    result = run_scenario("pairing-warning")
    pairing = "Your lists are matched one to one."
    assert result["withOthers"] == [
        pairing,
        "This job has 2 warnings. See Additional settings.",
        BUTTONS,
    ]
    assert result["alone"] == [pairing, BUTTONS]
    assert result["without"] == ["This job has 1 warning. See Additional settings.", BUTTONS]
    # Nor does it show the last workflow's while this one can't be planned.
    assert result["failed"] == ["This job is over Deadline Cloud's limits.", BUTTONS]


def test_the_toolbar_button_opens_the_panel_unless_logged_in(run_scenario):
    """Logging in, or fixing the credentials, happens in the panel's Job submission settings."""
    result = run_scenario("toolbar-button")
    assert result["loggedIn"] == {"popover": BUTTONS, "panelOpened": 0}
    assert result["toggledAgain"] == {"popover": None, "panelOpened": 0}
    assert result["notLoggedIn"] == {"popover": None, "panelOpened": 1}
    assert result["whileChecking"] == {"popover": CHECKING, "panelOpened": 1}
    assert result["afterChecking"] == {"popover": None, "panelOpened": 2}
    assert result["panelDrawers"] == ["Job Properties", "Job submission settings"]
    assert result["loggedInAgain"] == {"popover": BUTTONS, "panelOpened": 2}
    assert result["afterFailedCheck"] == {"popover": None, "panelOpened": 3}


CUSTOM_REQUIREMENTS_TIP = (
    "Capabilities your farm defines on its workers, such as a license count or installed software."
)


def test_the_panel_opens_job_properties_and_keeps_manual_drawer_changes(run_scenario):
    """The names and labels of the Deadline Cloud submitter dialog that other DCCs share."""
    result = run_scenario("drawers")
    inner = [["Attachments", []], ["Timeouts", []], ["Host requirements", []]]
    assert result["tree"] == [
        ["Job Properties", []],
        ["Job submission settings", []],
        ["Advanced settings", inner],
    ]
    assert result["open"] == ["Job Properties"]
    assert result["afterCollapse"] == []
    assert result["afterReopen"] == ["Job Properties"]
    # A chevron and the title, with no icon or summary.
    assert result["summaries"] == [["chevron", "title"]] * 6
    assert result["labels"] == {
        "Job Properties": [
            "Description",
            "Priority",
            "Initial state",
            "Maximum retries per task",
            "Maximum failed tasks count",
            "Maximum worker count",
            "Output Directory",
        ],
        "Job submission settings": [
            "AWS profile",
            "Farm",
            "Queue",
            "Default storage profile",
            "Conda Packages",
            "Conda Channels",
            "Rez Packages",
        ],
        "Attachments": ["Job attachments"],
        "Timeouts": [
            "Server Start Timeout",
            "Hours",
            "Minutes",
            "Seconds",
            "Workflow Timeout",
            "Hours",
            "Minutes",
            "Seconds",
        ],
        "Host requirements": [
            "Operating system",
            "CPU architecture",
            "vCPUs",
            "Memory (GiB)",
            "GPUs",
            "GPU memory (GiB)",
            "Scratch space (GiB)",
        ],
    }
    # Each queue environment's parameters under its group label, as the library writes it.
    assert result["subheadings"] == {
        "Job submission settings": [
            ["Queue Environment: Conda", None],
            ["Queue Environment: Rez", None],
        ],
        "Host requirements": [["Custom host requirements", CUSTOM_REQUIREMENTS_TIP]],
    }
    assert result["placeholders"] == ["Default", "Default", "No limit"]
    assert result["account"] == "Logged in (default)"
    assert result["queueReset"] == ["Use the default"] * 3
    # A custom template's other visible parameters get a drawer of their own.
    assert result["customTree"] == [*inner, ["Job parameters", []]]
    assert result["customJobParameters"] == ["Sampler", "Seed"]


LOGGED_IN = {"account": "Logged in (default)", "dot": "dl-dot dl-ok"}
NOT_LOGGED_IN = {"blocker": "Log in to Deadline Cloud to submit.", "dot": "dl-dot dl-warn"}
CANT_LOG_IN = {"blocker": "Check your Deadline Cloud credentials to submit.", "dot": None}
SUBMISSION = ["Job submission settings"]
TIMEOUTS = ["Advanced settings", "Timeouts"]


def shown(opened: list[str], **fields: str | bool | None) -> dict:
    """What the panel shows: the drawers open, the account line, and why Submit is off."""
    blocker = fields.get("blocker")
    return {
        "open": list(dict.fromkeys(["Job Properties", *opened])),
        "blocker": None,
        "canSubmit": blocker is None,
        **fields,
    }


def test_drawers_open_themselves_for_the_account_and_for_values_submit_needs(run_scenario):
    result = run_scenario("auto-open")
    # Not while the account is checked, and Submit gives no reason for the account then.
    assert result["checking"] == shown([], account=CHECKING, dot=None, canSubmit=False)
    assert result["notLoggedIn"] == shown(
        SUBMISSION, account="Not logged in (default)Log in", **NOT_LOGGED_IN
    )
    assert result["loggingIn"] == shown(
        SUBMISSION, account="Finish logging in with Deadline Cloud monitor…", **NOT_LOGGED_IN
    )
    bad = (
        "The Deadline Cloud credentials (default) don't work (CONFIGURATION_ERROR). Check the AWS "
        "profile in Deadline Cloud monitor or the Deadline Cloud configuration.Check again"
    )
    assert result["badCredentials"] == shown(SUBMISSION, account=bad, **CANT_LOG_IN)
    failed = "Couldn't reach the ComfyUI server: Couldn't reach Deadline Cloud.Try again"
    assert result["failedCheck"] == shown(SUBMISSION, account=failed, **CANT_LOG_IN)
    no_target = "Choose a farm and a queue to submit to."
    assert result["noTarget"] == shown(SUBMISSION, blocker=no_target, **LOGGED_IN)
    # The Farm select it needs has a warning border.
    assert result["farmNeeded"] == ["select"]
    assert result["loggedIn"] == shown([], **LOGGED_IN)
    timeout = "Workflow Timeout must be from 1 minute to 23 hours."
    assert result["badTimeout"] == shown(TIMEOUTS, blocker=timeout, **LOGGED_IN)
    # A drawer never closes itself.
    assert result["fixedTimeout"] == shown(TIMEOUTS, **LOGGED_IN)
    priority = "Priority must be a whole number from 0 to 100."
    assert result["badPriority"] == shown(["Job Properties"], blocker=priority, **LOGGED_IN)
    # A check that fails after a successful one forgets the account, so Submit is off, and the
    # drawer shows only the notice.
    assert result["failedRecheck"] == shown(SUBMISSION, account=failed, **CANT_LOG_IN)
    assert result["failedRecheckLabels"] == []


def test_a_saved_output_directory_other_than_comfyuis_opens_job_properties(run_scenario):
    """So the artist sees where the job's outputs go."""
    assert run_scenario("saved-output-dir") == {
        "other": ["Job Properties"],
        "same": [],
        # The field wouldn't take it, so it isn't applied.
        "relative": [],
        "unsaved": [],
    }


def test_duration_controls_keep_seconds_exact_in_submissions_and_saved_workflows(run_scenario):
    result = run_scenario("duration-controls")
    assert result["defaults"] == {
        "ServerStartTimeout": {"hours": "0", "minutes": "10", "seconds": "0"},
        "WorkflowTimeout": {"hours": "6", "minutes": "0", "seconds": "0"},
    }
    assert (
        result["sent"]
        == result["saved"]
        == {
            "ServerStartTimeout": 3754,
            "WorkflowTimeout": 3723,
        }
    )
    reloaded = {
        "ServerStartTimeout": {"hours": "1", "minutes": "2", "seconds": "34"},
        "WorkflowTimeout": {"hours": "1", "minutes": "2", "seconds": "3"},
    }
    assert result["reloaded"] == result["backInSaved"] == reloaded
    startup, workflow = result["groups"]
    assert startup["tag"] == workflow["tag"] == "fieldset"
    assert startup["legend"] == "Server Start Timeout"
    assert workflow["legend"] == "Workflow Timeout"
    assert startup["help"].endswith("Allowed: from 30 seconds to 2 hours.")
    assert workflow["help"].endswith("Allowed: from 1 minute to 23 hours.")
    assert startup["labels"] == [
        f"Server Start Timeout {unit}" for unit in ("hours", "minutes", "seconds")
    ]
    assert workflow["labels"] == [
        f"Workflow Timeout {unit}" for unit in ("hours", "minutes", "seconds")
    ]
    assert startup["descriptions"] is workflow["descriptions"] is True


def test_duration_controls_validate_components_and_the_total_without_rounding(run_scenario):
    result = run_scenario("duration-validation")

    def invalid(message):
        return {"blocker": message, "error": [message], "invalid": "true"}

    assert result["minutesOverflow"] == invalid(
        "Workflow Timeout minutes must be a whole number from 0 to 59."
    )
    assert result["blockedRequest"] is None
    assert (
        result["aboveMaximum"]
        == result["zero"]
        == result["cleared"]
        == invalid("Workflow Timeout must be from 1 minute to 23 hours.")
    )
    assert result["maximum"] == 82800
    assert result["minimum"] == 60
    assert (
        result["fraction"]
        == result["negative"]
        == invalid("Workflow Timeout minutes must be a whole number from 0 to 59.")
    )
    assert result["badInputAfterRender"] == invalid("Enter a number for Workflow Timeout minutes.")
    assert result["corrected"] == {"blocker": None, "error": [], "invalid": "false"}
    assert (
        result["belowStartupMinimum"] == "Server Start Timeout must be from 30 seconds to 2 hours."
    )
    assert result["startupMinimum"] == 30
    assert result["startupMaximum"] == 7200
    assert (
        result["aboveStartupMaximum"] == "Server Start Timeout must be from 30 seconds to 2 hours."
    )


def test_studio_templates_can_show_days_without_losing_seconds(run_scenario):
    result = run_scenario("duration-custom-template")
    assert result["initial"] == {"days": "1", "hours": "1", "minutes": "1", "seconds": "1"}
    assert result["sent"] == 90064
    assert result["unsafeTotal"] == "Server Start Timeout is too large."


def test_drawers_stay_open_in_another_workflow(run_scenario):
    """Timeouts isn't there while the other workflow's plan loads, and comes back open."""
    assert run_scenario("drawers-across-workflows") == {
        "timeoutsWhilePlanning": False,
        "open": ["Advanced settings", "Timeouts"],
    }


def test_the_host_requirements_form_is_sent_only_once_edited(run_scenario):
    """Our template has none, so the form starts empty and the job runs on any worker."""
    result = run_scenario("host-form")
    assert result["empty"] == {
        "checked": 0,
        "values": [],
        "resetHidden": True,
        "labels": [
            "Operating system",
            "CPU architecture",
            "vCPUs",
            "Memory (GiB)",
            "GPUs",
            "GPU memory (GiB)",
            "Scratch space (GiB)",
        ],
        "options": ["linux", "macos", "windows", "x86_64", "arm64"],
        "buttons": ["Add amount", "Add attribute", "Reset all to defaults"],
        # The job template's host requirements apply.
        "sent": None,
    }
    gpu_memory = {"attributes": [], "amounts": [{"name": "amount.worker.gpu.memory", "min": 16384}]}
    assert result["edited"] == {"resetHidden": False, "sent": gpu_memory}
    assert result["reset"] == {"checked": 0, "values": [], "resetHidden": True, "sent": None}


def test_values_a_field_cant_submit_keep_submit_off_and_say_why(run_scenario):
    result = run_scenario("invalid-values")
    assert result["blockers"] == [
        None,
        "Priority must be a whole number from 0 to 100.",
        "Priority must be a whole number from 0 to 100.",
        "Priority must be a whole number from 0 to 100.",
        "Maximum worker count must be a whole number from 1 to 2147483647.",
        "Maximum retries per task must be a whole number from 0 to 2147483647.",
        "Steps must be a whole number from 1 to 100.",
        "OutputDir must be an absolute path.",
        "Enter a job name.",
        "The job name can be at most 128 characters.",
        "The job name can't have {{, }} or control characters.",
        "The description can't have control characters other than tabs and line breaks.",
        "Choose a value for Mode.",
        "Upscale must be true or false.",
        "Prompt can have at most 20 characters.",
        "The min and max of GPUs must be 0 or more.",
        (
            "Name worker.licenses with letters, numbers and underscores, separated by periods, not "
            "starting with worker, job, step or task."
        ),
        "Set a min or a max for license.nuke.",
        (
            "The values of software need letters, numbers, underscores and dashes, each starting "
            "with a letter or underscore."
        ),
        "Enter a number.",
    ]
    assert result["keptError"] == {"shown": ["Enter a number."], "blocker": "Enter a number."}
    # The first blocker is None with Output Directory's relative default, which the artist didn't set.
    assert result["paths"] == [None, None, None, "OutputDir can't be empty."]
    # An empty Input Directory, say, runs the job with an empty one.
    assert result["sentPaths"] == {"OutputDir": "/out", "Frames": ""}


def test_parameters_get_the_controls_openjd_gives_them(run_scenario):
    result = run_scenario("field-controls")
    assert result["controls"] == {
        "Upscale": {"tag": "input", "type": "checkbox", "browse": None},
        "Frames": {"tag": "input", "type": None, "browse": "Browse…"},
        # The file dialog only picks files that exist.
        "Movie": {"tag": "input", "type": None, "browse": None},
        "Mask": {"tag": "input", "type": None, "browse": "Browse…"},
        "Sampler": {"tag": "select", "type": None, "browse": None},
        "Denoise": {"tag": "input", "type": "checkbox", "browse": None},
        "InputDir": {"tag": "input", "type": None, "browse": "Browse…"},
    }
    # A default its choices don't have shows as Choose….
    assert result["samplerOptions"] == ["Choose…", "euler", "dpmpp"]
    assert result["denoise"] == "yes"
    assert result["chooseKind"] == "file"


def test_parameters_can_have_the_names_objects_have(run_scenario):
    assert run_scenario("prototype-names")["parameters"] == {
        "constructor": "a",
        "toString": 3,
        "__proto__": "q",
    }


def test_a_workflow_keeps_its_edits_when_it_is_saved_or_renamed(run_scenario):
    assert run_scenario("renamed-workflow") == {"afterSaving": "Mine", "atOldPath": None}


def test_a_re_render_keeps_the_focus_and_caret_in_the_job_name(run_scenario):
    assert run_scenario("focus")["focus"] == {
        "replaced": True,
        "focused": True,
        "selection": [2, 5],
    }


def test_a_path_chosen_after_another_workflow_opened_isnt_set(run_scenario):
    result = run_scenario("browse-after-switching")
    assert result["afterSwitching"] is None
    assert "warn" in result["toasts"]
    assert result["chosen"] == "/chosen/out"


SAVED = {
    "version": 1,
    "jobName": "My job",
    "description": "For the studio",
    "priority": 70,
    "targetTaskRunStatus": "READY",
    # Numbers, checkboxes, choices and Output Directory, as the absolute path the artist chose.
    # Not other paths, text or hidden parameters.
    "parameters": {"Steps": "30", "Upscale": "false", "OutputDir": "/Users/me/out"},
    "hostRequirements": {"attributes": [], "amounts": [{"name": "amount.worker.gpu", "min": 1}]},
}


def test_a_submission_saves_its_settings_in_the_workflow_and_saves_it_when_unchanged(run_scenario):
    """
    Workflows are shared, so text, paths other than Output Directory, the farm and queue, queue
    environment values and attachments aren't saved in them.
    ComfyUI saves the workflow only when it's in a file and had no other changes.
    """
    result = run_scenario("saved-settings-written")
    assert result["saved"] == {"saved": SAVED, "commands": ["Comfy.SaveWorkflow"]}
    # The settings are in the workflow for the artist's next save.
    for case in ("modified", "temporary", "olderFrontend"):
        assert result[case] == {"saved": SAVED, "commands": []}
    # A submission the server refused saves nothing.
    assert result["failed"] == {"saved": None, "commands": []}
    assert result["sameLayoutKey"] is True


UNSAVED: dict[str, object] = {
    "jobName": None,
    "description": "",
    "settings": {},
    "edits": {},
    "hostRequirements": None,
}


UPDATE_HEADLINE = "Version 0.3.0 of Deadline Cloud for ComfyUI submitter is now available."
UPDATE_VERSIONS = "Current: 0.2.0 \u2192 New: 0.3.0"
UPDATES_OFF_HELP = (
    "Turns off update notifications for every Deadline Cloud submitter on this computer. To turn"
    ' them back on, select "Show submitter update notifications" in deadline config gui.'
)
DONT_REMIND = {
    "text": "Don't remind me again",
    "className": "dl-link",
    "tip": UPDATES_OFF_HELP,
    "description": UPDATES_OFF_HELP,
}
DISMISS = {"title": "Dismiss", "label": "Dismiss", "icon": "icon-[lucide--x] dl-icon "}
# As the Qt dialog groups them: the versions with their release notes, then Download installer and
# Don't remind me again. Download installer isn't a primary button, which would rival Submit.
UPDATE_NOTICE = {
    "className": "dl-notice dl-update",
    # Announced when it arrives after the panel, and when it changes.
    "role": "status",
    "icon": "icon-[lucide--info] dl-icon ",
    "lines": [UPDATE_HEADLINE, UPDATE_VERSIONS],
    "actions": [
        {"text": "View release notes", "className": "dl-link", "tip": None, "description": None},
        {
            "text": "Download installer",
            "className": "dl-button dl-small",
            "tip": None,
            "description": None,
        },
        DONT_REMIND,
    ],
    "dismiss": DISMISS,
}
DOWNLOAD_URL = (
    "https://downloads.deadlinecloud.amazonaws.com/latest/windows/"
    "DeadlineCloudSubmitter-windows-x64-installer.exe"
)
RELEASE_NOTES_URL = "https://github.com/aws-deadline/deadline-cloud-for-comfyui/releases"
# A new tab that can't reach back into ComfyUI's.
NEW_TAB = ["_blank", "noopener,noreferrer"]
PANEL_SECTIONS = ["header", "status", "properties", "submission", "advanced", "submit"]
UPDATE_CHECK = "/deadline/cloud/update-check"


def test_the_panel_checks_for_a_newer_submitter_once_without_waiting(run_scenario):
    """The first time the panel opens after a page load. The popover doesn't check."""
    result = run_scenario("update-check")
    assert result["requestsAfterPopover"] == []
    assert result["requestsWhenOpened"] == [UPDATE_CHECK]
    # The panel renders before the check answers.
    assert result["whileChecking"] == {"sections": PANEL_SECTIONS, "notice": None}
    # Then the notice shows below the header, above Job name.
    assert result["checked"] == {
        "sections": ["header", "update", *PANEL_SECTIONS[1:]],
        "notice": UPDATE_NOTICE,
    }
    # Opened again, the panel shows what the check found, and doesn't check again.
    assert result["reopened"] == {"requests": [UPDATE_CHECK], "notice": UPDATE_NOTICE}
    assert result["popover"] == {
        "requests": [UPDATE_CHECK],
        "notice": None,
        "text": "Job nameAdditional settingsSubmit",
    }
    assert result["toasts"] == []
    assert result["debugged"] == []


@pytest.mark.parametrize(
    "answer, logged",
    [
        ("false", None),
        ("404", "The server returned 404."),
        ("502", "Couldn't reach the manifest."),
        ("unreachable", "Couldn't reach the ComfyUI server: Failed to fetch"),
    ],
)
def test_no_update_notice_without_a_newer_version_or_when_the_check_fails(
    run_scenario, answer, logged
):
    """An older server without the command answers 404. A failed check is only logged."""
    result = run_scenario(f"update-none-{answer}")
    assert result["requests"] == [UPDATE_CHECK]
    assert result["sections"] == PANEL_SECTIONS
    assert result["notice"] is None
    assert result["toasts"] == []
    assert result["debugged"] == (
        [f"Deadline Cloud: couldn't check for a newer submitter: {logged}"] if logged else []
    )


def test_download_installer_opens_it_and_says_to_restart_and_dismiss_hides_the_notice(
    run_scenario,
):
    result = run_scenario("update-actions")
    assert result["releaseNotesOpened"] == [[RELEASE_NOTES_URL, *NEW_TAB]]
    assert result["downloadOpened"] == [[DOWNLOAD_URL, *NEW_TAB]]
    # Downloading isn't a dismissal: the notice stays, with Dismiss.
    assert result["downloaded"] == {
        "notice": {
            **UPDATE_NOTICE,
            "lines": ["Please run the installer and then restart ComfyUI to use the new version."],
            "actions": [],
        },
        "sections": ["header", "update", *PANEL_SECTIONS[1:]],
        "requests": [UPDATE_CHECK],
    }
    # Dismiss hides it straight away, and the server remembers that until ComfyUI restarts.
    assert result["dismissed"] == {
        "notice": None,
        "sections": PANEL_SECTIONS,
        "requests": [UPDATE_CHECK, "/deadline/cloud/update-dismiss"],
    }
    # When the server can't, the notice stays hidden, and nothing more than a debug log says so.
    logged = (
        "Deadline Cloud: couldn't dismiss the update notice: Couldn't reach the ComfyUI server:"
        " The server stopped."
    )
    assert result["failedDismissal"] == {"notice": None, "toasts": [], "debugged": [logged]}


def test_dont_remind_me_again_turns_update_notifications_off(run_scenario):
    result = run_scenario("update-off")
    turn_off = "/deadline/cloud/update-notifications-off"
    assert result["hidden"] is None
    assert result["turnedOff"] == {
        "notice": None,
        "requests": [UPDATE_CHECK, turn_off],
        "toasts": [],
    }
    # When the setting can't be written, the notice is back, and a toast gives the server's reason.
    assert result["hiddenAgain"] is None
    assert result["failed"] == {
        "notice": UPDATE_NOTICE,
        "requests": [UPDATE_CHECK, turn_off, turn_off],
        "toasts": [
            {
                "severity": "error",
                "summary": "Deadline Cloud",
                "detail": "Couldn't turn off update notifications: Couldn't save the Deadline"
                " Cloud configuration.",
                "life": 10000,
            }
        ],
    }


def test_the_update_notice_only_shows_https_links(run_scenario):
    assert run_scenario("update-links")["notice"] == {**UPDATE_NOTICE, "actions": [DONT_REMIND]}


def test_a_workflows_saved_settings_load_without_what_no_longer_applies(run_scenario):
    result = run_scenario("saved-settings-loaded")
    assert result["loaded"] == {
        "jobName": "Saved name",
        "description": "Saved description",
        # A maximum worker count of 0 and a string for maximum retries per task are dropped.
        "settings": {"priority": 80, "targetTaskRunStatus": "SUSPENDED"},
        # Steps is over its max, Prompt is text, WorkflowFile is a path, the panel hides Attach
        # Custom Nodes now, and the template has no Gone.
        "edits": {"Mode": "b", "Upscale": "false", "OutputDir": "/tmp/out"},
        # Its min is more than its max.
        "hostRequirements": None,
    }
    assert result["sent"]["priority"] == 80
    assert result["sent"]["status"] == "SUSPENDED"
    assert result["sent"]["parameters"]["Mode"] == "b"
    assert result["sent"]["parameters"]["Steps"] == 20
    assert result["sent"]["parameters"]["OutputDir"] == "/tmp/out"
    # The job attaches the custom nodes, as the template's default says.
    assert result["sent"]["parameters"]["AttachCustomNodes"] == "true"
    # The artist couldn't set a relative one.
    assert result["relativeOutputDir"] == {}
    assert result["globalPriority"] == 50
    assert result["hosts"]["hostRequirements"] == {
        "attributes": [{"name": "attr.worker.os.family", "anyOf": ["linux"]}],
        "amounts": [{"name": "amount.worker.gpu", "min": 1}],
    }
    # More than 50 host requirements aren't loaded. Keys the form doesn't have are left out.
    assert result["tooMany"] is None
    assert result["otherShape"] == {
        "attributes": [],
        "amounts": [{"name": "amount.worker.gpu", "min": 1}],
    }
    for case in ("templateText", "unknownVersion", "malformed", "unsaved"):
        assert result[case] == UNSAVED
    # A tab keeps what the artist set, rather than what its file saved, when it's opened again.
    assert result["backAgain"] == "Edited"
    # A workflow closed and opened again starts afresh.
    assert result["reopened"] == "From the file"
    # A name typed while the first plan loads stays.
    assert result["typed"] == {"jobName": "Typed", "settings": {"priority": 90}}


PROFILES = ["(default)", "studio", "render"]
PROFILE_HELP = (
    "The AWS profile to use. The Deadline Cloud CLI and the other submitters on this machine use "
    "it too."
)
PROFILE_SAVED = (
    "Saved as your default. The Deadline Cloud CLI and other submitters on this machine use it too."
)
LOADING = "Loading\u2026"
STUDIO = {
    "profile": "studio",
    "shown": ["Studio farm", "Lookdev queue", "Studio workstation"],
    "account": "Logged in (studio)",
    "target": ["farm-1", "queue-1", "sp-1"],
    "canSubmit": True,
    "blocker": None,
}
RENDER = {
    "profile": "render",
    "shown": ["Render farm", "Nightly renders", "Render workstation"],
    "account": "Logged in (render)",
    "target": ["farm-2", "queue-2", "sp-2"],
    "canSubmit": True,
    "blocker": None,
}
# What the Deadline Cloud config keeps for each AWS profile in the harness.
SAVED_DEFAULTS = {
    "(default)": {"farmId": "farm-3", "queueId": "queue-3"},
    "studio": {"farmId": "farm-1", "queueId": "queue-1", "storageProfileId": "sp-1"},
    "render": {"farmId": "farm-2", "queueId": "queue-2", "storageProfileId": "sp-2"},
}


def subset(shown: dict, expected: dict) -> dict:
    """The keys of what the panel shows that expected names."""
    return {key: shown[key] for key in expected}


def test_the_aws_profile_select_comes_first_logged_in_or_not(run_scenario):
    """In the AWS config files' order, as deadline config gui lists them."""
    result = run_scenario("profile-select")
    options = [[name, False] for name in PROFILES]
    logged_in = result["loggedIn"]
    assert logged_in["labels"][:4] == ["AWS profile", "Farm", "Queue", "Default storage profile"]
    assert logged_in["options"] == options
    assert logged_in["tip"] == PROFILE_HELP
    assert subset(logged_in, STUDIO) == STUDIO
    not_logged_in = result["notLoggedIn"]
    assert not_logged_in["labels"] == ["AWS profile"]
    assert not_logged_in["options"] == options
    assert not_logged_in["account"] == "Not logged in (studio)Log in"
    assert not_logged_in["open"] is True


def test_the_aws_profile_select_shows_with_only_the_default_credentials(run_scenario):
    """However the config names them, they show once as (default)."""
    result = run_scenario("profile-select")
    for case in ("onlyDefault", "namedDefault", "emptyDefault"):
        shown = result[case]
        assert shown["options"] == [["(default)", False]], case
        assert shown["profile"] == "(default)", case
        assert shown["account"] == "Logged in (default)", case
    assert result["onlyDefault"]["labels"] == ["AWS profile", "Farm", "Queue"]


def test_a_profile_that_isnt_on_this_machine_is_listed_first_and_cant_be_chosen(run_scenario):
    result = run_scenario("profile-select")
    missing = result["missing"]
    assert missing["options"] == [
        ["[NOT VALID] old-render", True],
        *([name, False] for name in PROFILES),
    ]
    assert missing["profile"] == "[NOT VALID] old-render"
    # The warning border of a choice that Submit needs.
    assert missing["className"] == "dl-input dl-needs"
    assert missing["account"] == (
        "The AWS profile old-render isn't on this machine. Choose another AWS profile."
    )
    assert missing["blocker"] == "Choose an AWS profile to submit."
    assert missing["canSubmit"] is False
    assert missing["open"] is True
    assert result["missingChoseItself"] == []


def test_a_profile_whose_name_the_panel_cant_use_says_so(run_scenario):
    """It's on this machine, but not listed, as its name has characters the panel can't save."""
    unusable = run_scenario("profile-select")["unusable"]
    assert unusable["options"] == [
        ["[NOT VALID] render]1", True],
        *([name, False] for name in PROFILES),
    ]
    assert unusable["account"] == (
        "The panel can't use the AWS profile render]1 because of the characters in its name. "
        "Choose another AWS profile."
    )
    assert unusable["blocker"] == "Choose an AWS profile to submit."
    assert unusable["canSubmit"] is False


def test_the_aws_profile_select_is_left_out_when_the_profiles_cant_be_read(run_scenario):
    unreadable = run_scenario("profile-select")["unreadable"]
    assert unreadable["profile"] is None
    assert unreadable["labels"][0] == "Farm"
    assert unreadable["account"] == "Logged in (studio)"


def test_switching_the_aws_profile_shows_its_own_farm_queue_and_storage_profile(run_scenario):
    """The library keeps them for each profile. Switching back brings the first ones back."""
    result = run_scenario("profile-switch")
    assert subset(result["before"], STUDIO) == STUDIO
    # While it's saved and its account checked, nothing can be submitted, and Farm and Queue keep
    # their places.
    switching = result["whileSwitching"]
    assert switching["profile"] == "render"
    assert switching["disabled"] is True
    assert switching["labels"] == ["AWS profile", "Farm", "Queue"]
    assert switching["loading"] == [LOADING, LOADING]
    assert switching["account"] == "Checking your Deadline Cloud credentials\u2026"
    assert switching["target"] == ["", "", None]
    assert (switching["canSubmit"], switching["blocker"], switching["sent"]) == (False, None, None)
    switched = result["switched"]
    assert subset(switched, RENDER) == RENDER
    assert switched["disabled"] is False
    assert switched["notes"] == [PROFILE_SAVED]
    assert result["sent"] == ["farm-2", "queue-2", "sp-2"]
    # Queue parameters edited for studio's queue don't go with render's.
    assert result["queueEdits"] == []
    assert subset(result["back"], STUDIO) == STUDIO
    # Only the profiles are saved: never the farm and queue shown before, nor empty ones.
    assert result["requests"] == [
        ["set-profile", {"profile": "render"}],
        ["set-profile", {"profile": "studio"}],
    ]
    assert result["savedDefaults"] == SAVED_DEFAULTS


def test_a_failed_switch_says_why_and_keeps_the_profile_in_use(run_scenario):
    result = run_scenario("profile-switch")
    assert result["errors"] == [
        "Couldn't switch to the AWS profile render: The AWS profile render isn't on this machine."
    ]
    failed = result["failed"]
    assert subset(failed, STUDIO) == STUDIO
    assert failed["notes"] == []


def test_the_note_that_the_profile_was_saved_lasts_until_the_panel_closes(run_scenario):
    result = run_scenario("profile-switch")
    assert result["noteBeforeClosing"] == [PROFILE_SAVED]
    assert result["noteAfterClosing"] == []


def test_choosing_the_profile_in_use_changes_nothing(run_scenario):
    result = run_scenario("profile-same")
    assert result["studio"]["calls"] == []
    assert subset(result["studio"]["panel"], STUDIO) == STUDIO
    # (default) is the profile in use when the config names it default.
    assert result["named"] == []


def test_the_aws_profile_cant_change_while_submitting_or_logging_in(run_scenario):
    result = run_scenario("profile-blocked")
    submitting = result["submitting"]
    assert submitting["disabled"] is True
    assert submitting["notes"] == ["You can switch profiles when the submission ends."]
    assert result["submittingCalls"] == []
    submitted = result["submitted"]
    assert (submitted["disabled"], submitted["notes"]) == (False, [])
    logging_in = result["loggingIn"]
    assert logging_in["disabled"] is True
    assert logging_in["account"] == "Finish logging in with Deadline Cloud monitor\u2026"
    assert result["loggingInCalls"] == []
    assert result["loggedIn"]["disabled"] is False


def test_opening_the_panel_finds_a_profile_changed_outside_it(run_scenario):
    """Such as with deadline config gui. Without a change, the farms aren't listed again."""
    result = run_scenario("profile-outside-change")
    unchanged = result["unchanged"]
    assert subset(unchanged, STUDIO) == STUDIO
    assert (unchanged["checks"], unchanged["farmLists"], unchanged["saves"]) == (1, 0, 0)
    changed = result["changed"]
    assert subset(changed, RENDER) == RENDER
    assert (changed["checks"], changed["farmLists"], changed["saves"]) == (1, 1, 0)
    # Not the note: the panel didn't save it.
    assert changed["notes"] == []


def changed_to(profile: str) -> str:
    return (
        f"The AWS profile changed to {profile} outside the panel. Check the farm and queue it shows "
        "now, then try again."
    )


def test_the_popover_cant_submit_the_farm_of_a_profile_changed_outside_it(run_scenario):
    """
    Submit doesn't wait for the check on opening. A job sent for the profile before is refused, as
    the bridge refuses it, and the check then shows the new profile's farm and queue.
    """
    result = run_scenario("profile-outside-change")
    assert result["popoverChecking"] == {
        "canSubmit": True,
        "sent": ["render", "farm-2", "queue-2", "sp-2"],
    }
    assert result["popoverChecked"] == {
        "target": ["farm-1", "queue-1", "sp-1"],
        "sent": ["studio", "farm-1", "queue-1", "sp-1"],
        "farmLists": 1,
        "errors": [f"Couldn't submit fox. {changed_to('studio')}"],
        "refused": [["jobs", "render"]],
        "jobs": [
            {
                "profile": "studio",
                "farmId": "farm-1",
                "queueId": "queue-1",
                "storageProfileId": "sp-1",
            }
        ],
    }
    assert result["popoverReopened"] == {
        "checks": 1,
        "farmLists": 0,
        "target": ["farm-1", "queue-1", "sp-1"],
    }


def test_logging_in_is_for_the_profile_the_panel_shows(run_scenario):
    """
    So a panel that's out of date doesn't log in to another profile. The refusal is said once, and
    the panel then shows the profile that the config names, without the farm and queue before.
    """
    result = run_scenario("profile-login")
    logged_in = result["loggedIn"]
    assert logged_in["sent"] == [["login", {"profile": "studio"}]]
    assert logged_in["toasts"] == [["success", "Logged in to Deadline Cloud."]]
    assert (logged_in["checks"], logged_in["refused"]) == (1, [])
    assert subset(logged_in, STUDIO) == STUDIO
    before = result["beforeStale"]
    assert before["profile"] == "studio"
    assert before["blocker"] == "Log in to Deadline Cloud to submit."
    stale = result["stale"]
    assert stale["sent"] == [["login", {"profile": "studio"}]]
    assert stale["refused"] == [["login", "studio"]]
    assert stale["toasts"] == [["error", changed_to("render")]]
    assert stale["checks"] == 1
    assert subset(stale, RENDER) == RENDER
    assert result["studioStatus"] == "NEEDS_LOGIN"


def test_a_check_on_opening_that_fails_keeps_the_popover(run_scenario):
    """The account stays logged in, and Submit says what's wrong if it is."""
    failed = run_scenario("profile-outside-change")["failedRecheck"]
    assert failed == {
        "popover": True,
        "panelOpened": 0,
        "account": "AUTHENTICATED",
        "accountError": None,
        "canSubmit": True,
    }


def test_a_profile_changed_while_the_panel_is_open_saves_and_submits_nothing(run_scenario):
    """
    The panel's requests for the profile before are refused, as the bridge refuses them. The panel
    then shows the new profile's farm and queue, and nothing is saved for either profile.
    """
    result = run_scenario("profile-changed-while-open")
    # Choosing studio's farm, with render in the config: its queues aren't listed.
    assert subset(result["farmChosen"], RENDER) == RENDER
    assert result["farmChosen"]["errors"] == [changed_to("render")]
    # Choosing render's storage profile, with studio in the config: it isn't saved, and it says so
    # once.
    assert subset(result["storageChosen"], STUDIO) == STUDIO
    assert result["storageChosen"]["errors"][1:] == [changed_to("studio")]
    assert result["storageChosen"]["warnings"] == []
    # Submitting studio's farm and queue, with render in the config.
    submitted = result["submitted"]
    assert submitted["sent"] == ["studio", "farm-1", "queue-1", "sp-1"]
    assert subset(submitted, RENDER) == RENDER
    assert submitted["errors"][2:] == [f"Couldn't submit fox. {changed_to('render')}"]
    assert result["resent"] == ["render", "farm-2", "queue-2", "sp-2"]
    assert result["refused"] == [
        ["queues", "studio"],
        ["set-defaults", "render"],
        ["jobs", "studio"],
    ]
    assert result["saves"] == [
        [
            "set-defaults",
            {"farmId": "farm-2", "queueId": "queue-2", "storageProfileId": "", "profile": "render"},
        ]
    ]
    assert result["jobs"] == [
        {"profile": "render", "farmId": "farm-2", "queueId": "queue-2", "storageProfileId": "sp-2"}
    ]
    assert result["savedDefaults"] == SAVED_DEFAULTS


def test_the_profile_select_stays_when_the_check_after_a_switch_fails(run_scenario):
    result = run_scenario("profile-switch-check-fails")
    options = [[name, False] for name in PROFILES]
    for case in ("failed", "failedAgain"):
        failed = result[case]
        assert failed["labels"] == ["AWS profile"], case
        assert (failed["profile"], failed["disabled"], failed["options"]) == (
            "render",
            False,
            options,
        )
        assert (
            failed["account"] == "The Deadline Cloud library took longer than 120 seconds.Try again"
        )
        assert failed["canSubmit"] is False
    assert subset(result["back"], STUDIO) == STUDIO


def test_a_check_that_ends_while_submitting_stops_the_job(run_scenario):
    """
    It shows another profile's farm and queue, whose details haven't loaded, so the job would go
    without its queue parameters or storage profile.
    """
    result = run_scenario("profile-recheck-during-submit")
    assert result["jobs"] == []
    assert result["notes"] == [
        "The AWS profile, farm or queue changed while the job was read. Check them, then submit again."
    ]
    assert result["submitting"] is False
    assert result["whileLoading"]["canSubmit"] is False
    assert subset(result["after"], RENDER) == RENDER
    assert result["resent"] == ["render", "farm-2", "queue-2", "sp-2"]


def test_the_profile_select_works_again_when_the_check_after_a_switch_throws(run_scenario):
    result = run_scenario("profile-switch-throws")
    assert result["thrown"] == "Broken account"
    assert (result["switching"], result["disabled"]) == (None, False)
    assert subset(result["recovered"], RENDER) == RENDER


def test_what_was_asked_for_the_profile_before_a_switch_is_ignored(run_scenario):
    """An account check, the farms and a farm's queues that answer after the switch."""
    result = run_scenario("profile-stale-loads")
    for case in ("afterCheck", "afterFarms", "afterQueues"):
        assert subset(result[case], RENDER) == RENDER, case
    assert result["afterFarms"]["farms"] == ["farm-2"]
    assert result["afterQueues"]["queues"] == ["queue-2"]
    # The farm chosen for studio isn't saved for render, nor the empty one shown while switching.
    assert result["afterQueues"]["saves"] == []
    assert result["afterQueues"]["savedDefaults"] == SAVED_DEFAULTS


def test_a_switch_after_a_failed_one_isnt_ended_by_it(run_scenario):
    """The failed switch's check ends while the next switch saves its profile."""
    result = run_scenario("profile-switch-overlap")
    assert result["errors"] == [
        "Couldn't switch to the AWS profile render: Couldn't write the config."
    ]
    saving = result["whileSaving"]
    assert (saving["switching"], saving["profile"], saving["disabled"]) == (
        "(default)",
        "(default)",
        True,
    )
    assert (saving["canSubmit"], saving["target"]) == (False, ["", "", None])
    switched = result["switched"]
    assert switched["shown"] == ["Demo farm", "Demo queue"]
    assert switched["account"] == "Logged in (default)"
    assert (switched["disabled"], switched["canSubmit"]) == (False, True)


def test_a_refusal_for_a_profile_the_panel_already_left_is_ignored(run_scenario):
    """
    The panel switched itself, or a check already found the change, so it neither says the profile
    changed outside it nor checks again, and keeps the farm and queue it shows.
    """
    result = run_scenario("profile-stale-refusal")
    after_switch = result["afterSwitch"]
    assert after_switch["refused"] == [["farms", "studio"]]
    assert subset(after_switch, RENDER) == RENDER
    assert (after_switch["errors"], after_switch["checks"]) == ([], 0)
    after_job = result["afterJob"]
    assert after_job["sent"] == ["render", "farm-2", "queue-2", "sp-2"]
    assert subset(after_job, STUDIO) == STUDIO
    # The job's own failure, and no check after it.
    assert after_job["errors"] == [f"Couldn't submit fox. {changed_to('studio')}"]
    assert after_job["checks"] == 0


def test_opening_again_keeps_a_storage_profile_the_queue_doesnt_list_cleared(run_scenario):
    """
    The check on opening finds the same profile, so the saved storage profile that the queue
    doesn't list stays cleared. Submit keeps waiting for a choice, rather than uploading every
    input file.
    """
    result = run_scenario("profile-recheck-cleared-storage-profile")
    blocked = {
        "target": ["farm-2", "queue-2", None],
        "canSubmit": False,
        "blocker": (
            "The queue doesn't list the storage profile sp-gone, so it isn't used. Choose a storage "
            "profile, or None to upload every input file."
        ),
    }
    assert subset(result["switched"], blocked) == blocked
    reopened = result["reopened"]
    assert subset(reopened, blocked) == blocked
    assert reopened["checks"] == 2
    assert result["sent"] is None


def test_opening_again_keeps_a_farm_that_isnt_listed_cleared(run_scenario):
    """The panel asks for a farm and a queue, rather than loading the cleared farm's queues."""
    result = run_scenario("profile-recheck-unlisted-farm")
    choose = {
        "target": ["", "", None],
        "loading": [],
        "canSubmit": False,
        "blocker": "Choose a farm and a queue to submit to.",
    }
    assert subset(result["switched"], choose) == choose
    reopened = result["reopened"]
    assert subset(reopened, choose) == choose
    assert "Choose a farm and queue in Additional settings first." in reopened["popover"]
    assert (reopened["checks"], reopened["farmLists"]) == (2, 0)


def test_opening_while_a_check_lists_the_farms_doesnt_check_and_list_them_again(run_scenario):
    """
    The check under way lists them. Once it has, it checks the account once more for the opens
    meanwhile, and lists nothing for the same profile. Opening the panel then checks it again.
    """
    result = run_scenario("profile-recheck-while-listing")
    listed = result["listed"]
    assert listed["requests"] == {"status": 2, "farms": 1, "queues": 1, "queue": 1}
    assert subset(listed, RENDER) == RENDER
    assert result["reopened"] == {"status": 2, "farms": 0, "queues": 0, "queue": 0}


def test_a_profile_changed_while_a_check_loads_is_found_once_it_has(run_scenario):
    """
    The check had read the config before the change, so the panel opening meanwhile checks the
    account again once its loads end, and shows the profile the config names before Submit.
    """
    result = run_scenario("profile-recheck-during-last-load")
    assert result["whileLoading"] == {"profile": "render", "checks": 0}
    loaded = result["loaded"]
    assert subset(loaded, STUDIO) == STUDIO
    assert (loaded["checks"], loaded["farmLists"]) == (1, 1)
    assert (loaded["errors"], loaded["refused"]) == ([], [])
    assert result["sent"] == ["studio", "farm-1", "queue-1", "sp-1"]
    assert result["jobs"] == [
        {"profile": "studio", "farmId": "farm-1", "queueId": "queue-1", "storageProfileId": "sp-1"}
    ]


def test_a_profile_changed_during_the_check_after_a_refusal_is_shown(run_scenario):
    """
    The check found render, whose farms are refused once (default) is switched to. The panel says
    so too, and shows (default), rather than loading render's farms until it opens again. A
    refusal of what was asked for studio before the check is still ignored.
    """
    result = run_scenario("profile-changed-during-its-check")
    assert result["whileChecking"] == {
        "errors": [changed_to("render")],
        "refused": [["farms", "studio"], ["queue", "studio"]],
    }
    checked = result["checked"]
    assert checked["errors"] == [changed_to("render"), changed_to("(default)")]
    assert checked["refused"] == [["farms", "studio"], ["queue", "studio"], ["farms", "render"]]
    assert checked["checks"] == 2
    assert (checked["profile"], checked["account"]) == ("(default)", "Logged in (default)")
    assert checked["shown"] == ["Demo farm", "Demo queue"]
    assert (checked["loading"], checked["canSubmit"]) == ([], True)


def test_a_check_that_ends_after_a_newer_one_started_leaves_it_under_way(run_scenario):
    """
    Render's queue is refused, which starts a newer check as the first one ends. Opening the panel
    while the newer check reads the config waits for it, rather than checking at the same time,
    and checks again once it ends, without listing the farms again.
    """
    result = run_scenario("profile-refused-during-a-check")
    assert result["whileChecking"] == {"checking": True, "checks": 0}
    checked = result["checked"]
    assert (checked["profile"], checked["account"]) == ("(default)", "Logged in (default)")
    assert checked["shown"] == ["Demo farm", "Demo queue"]
    assert checked["errors"] == [changed_to("(default)")]
    assert checked["refused"] == [["queue", "render"]]
    assert (checked["checks"], checked["farmLists"]) == (3, 2)


def test_loading_the_same_queue_again_while_submitting_sends_the_job(run_scenario):
    """Its details are another object, but for the same queue, so the job isn't stopped."""
    result = run_scenario("profile-relist-while-submitting")
    assert result["queueLoads"] == 1
    assert result["jobs"] == [
        {"profile": "studio", "farmId": "farm-1", "queueId": "queue-1", "storageProfileId": "sp-1"}
    ]
    assert result["notes"] == []


def test_a_queued_save_refused_for_a_profile_the_panel_left_is_ignored(run_scenario):
    """
    A check found the new profile while the save waited its turn. The panel neither says the
    profile changed nor loads it again, and keeps the storage profile chosen since.
    """
    result = run_scenario("profile-queued-saves-refused")
    assert subset(result["found"], RENDER) == RENDER
    stale = result["stale"]
    assert (stale["errors"], stale["warnings"]) == ([], [])
    assert stale["requests"] == [["set-defaults", "studio"], ["set-defaults", "render"]]
    assert stale["profile"] == "render"
    assert stale["target"] == ["farm-2", "queue-2", ""]
    assert result["refused"] == [["set-defaults", "studio"], ["set-defaults", "studio"]]
    render = {"farmId": "farm-2", "queueId": "queue-2", "storageProfileId": ""}
    assert result["savedDefaults"] == {**SAVED_DEFAULTS, "render": render}
    # A queued save refused while the panel still shows the profile says so once, and the panel
    # loads the new profile.
    current = result["current"]
    assert current["errors"] == [changed_to("studio")]
    assert subset(current, STUDIO) == STUDIO
    assert result["refusedAgain"] == [["set-defaults", "render"], ["set-defaults", "render"]]


def test_a_profile_changed_outside_the_panel_during_a_switch_is_shown(run_scenario):
    """
    The switched-to profile's farms are refused, as the config names another by then. The panel
    says so and shows the new profile, rather than waiting for the farms until it opens again.
    """
    switched = run_scenario("profile-changed-during-switch")["switched"]
    assert switched["errors"] == [changed_to("(default)")]
    assert switched["refused"] == [["farms", "render"]]
    assert switched["checks"] == 2
    assert (switched["profile"], switched["account"]) == ("(default)", "Logged in (default)")
    assert switched["shown"] == ["Demo farm", "Demo queue"]
    assert (switched["notes"], switched["loading"]) == ([], [])
    assert (switched["disabled"], switched["canSubmit"]) == (False, True)


def test_a_refusal_during_a_switch_of_what_was_asked_before_it_is_ignored(run_scenario):
    """It was for the profile the panel is leaving, which the switch's own check replaces."""
    result = run_scenario("profile-stale-refusal-during-switch")
    assert result["whileSwitching"] == {
        "switching": "render",
        "refused": [["farms", "studio"]],
        "errors": [],
    }
    switched = result["switched"]
    assert subset(switched, RENDER) == RENDER
    assert (switched["errors"], switched["checks"]) == ([], 1)
    assert switched["notes"] == [PROFILE_SAVED]
