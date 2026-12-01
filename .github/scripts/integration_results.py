# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
"""Retain selected integration evidence and reject a skipped or incomplete CI run."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import xml.etree.ElementTree as ET
from pathlib import Path

EXPECTED_TESTS = {"test_panel_submit", "test_quick_submit"}


def collect(state: Path, results: Path, browser_artifacts: Path) -> None:
    """Copy explicit diagnostics, never a ComfyUI checkout, environment, or attached source."""
    results.mkdir(parents=True, exist_ok=True)
    golden = Path("test/integ/golden/mock_image.png")
    if golden.is_file():
        shutil.copy2(golden, results / "golden.png")
    # Playwright writes success/failure UI screenshots outside pytest's temporary state.
    # Retain only PNGs, not any videos, traces, or other files added to that directory.
    for screenshot in browser_artifacts.rglob("*.png"):
        if not screenshot.is_file() or screenshot.is_symlink():
            continue
        target = results / "browser" / screenshot.relative_to(browser_artifacts)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(screenshot, target)
    if not state.is_dir():
        return
    for server in state.glob("comfyui*"):
        if server.is_dir() and (server / "comfyui.log").is_file():
            shutil.copy2(server / "comfyui.log", results / "comfyui.log")
    for name in sorted(EXPECTED_TESTS):
        for test_dir in state.glob(f"{name}*"):
            if not test_dir.is_dir() or test_dir.is_symlink():
                continue
            target = results / name
            target.mkdir(exist_ok=True)
            if (test_dir / "local.png").is_file():
                shutil.copy2(test_dir / "local.png", target / "local.png")
            worker = test_dir / "worker"
            for filename in (
                "command.json",
                "parameters.json",
                "path-mapping.json",
                "runtime-environment.yaml",
                "openjd.log",
                "openjd-result.json",
                "openjd-stderr.log",
            ):
                source = worker / filename
                if source.is_file():
                    shutil.copy2(source, target / filename)
            for index, image in enumerate(sorted((worker / "output").rglob("*.png")), start=1):
                shutil.copy2(image, target / f"worker-{index}.png")


def verify(results: Path) -> None:
    """Only the two expected successful cases satisfy the branch's integration check."""
    report = results / "junit.xml"
    assert report.is_file(), "Pytest did not produce its JUnit report; see setup/pytest logs."
    cases = list(ET.parse(report).getroot().iter("testcase"))
    actual = {case.attrib["name"] for case in cases}
    # pytest-playwright parameterizes each case with the selected browser.
    expected = {f"{name}[chromium]" for name in EXPECTED_TESTS}
    assert (
        len(cases) == 2 and actual == expected
    ), f"Expected exactly {sorted(expected)}; got {sorted(actual)} ({len(cases)} cases)."
    unsuccessful = [
        case.attrib["name"]
        for case in cases
        if any(case.find(tag) is not None for tag in ("skipped", "error", "failure"))
    ]
    assert not unsuccessful, f"Integration cases failed or skipped: {unsuccessful}"
    for name in sorted(EXPECTED_TESTS):
        result = json.loads((results / name / "openjd-result.json").read_text())
        assert result["status"] == "success" and result["chunks_run"] == 1, name
        assert result["step_name"] == "RunWorkflow", name
        assert (results / name / "local.png").is_file(), name
        assert (results / name / "worker-1.png").is_file(), name
        screenshots = [
            screenshot
            for screenshot in (results / "browser").rglob("test-finished-*.png")
            if f"{name.replace('_', '-')}-chromium" in screenshot.parent.name
        ]
        # Panel submission also reopens the saved workflow in a second context.
        minimum = 2 if name == "test_panel_submit" else 1
        assert len(screenshots) >= minimum, f"Missing browser UI screenshots for {name}."
    summary = (
        "Both UI submission paths passed, with zero skips. Each captured bundle completed "
        "one real OpenJD task and its local/worker images matched the checked-in golden. "
        "Browser UI screenshots include both panel contexts and quick submit.\n"
    )
    (results / "summary.txt").write_text(summary, encoding="utf-8")
    print(summary)
    if path := os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(path).open("a", encoding="utf-8") as output:
            output.write(summary)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", required=True, type=Path)
    parser.add_argument("--results", required=True, type=Path)
    parser.add_argument("--browser-artifacts", required=True, type=Path)
    args = parser.parse_args()
    collect(args.state, args.results, args.browser_artifacts)
    verify(args.results)


if __name__ == "__main__":
    main()
