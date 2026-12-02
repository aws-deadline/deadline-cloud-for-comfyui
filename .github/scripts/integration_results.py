# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
"""Retain selected integration evidence and reject a skipped or incomplete CI run."""

from __future__ import annotations

import argparse
import os
import shutil
import xml.etree.ElementTree as ET
from pathlib import Path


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
    for test_dir in sorted(state.iterdir()):
        if not test_dir.is_dir() or test_dir.is_symlink():
            continue
        # Keep pytest's unique directory names so parameters/browsers cannot overwrite
        # each other's diagnostics. Tests without render/worker artifacts are valid too.
        target = results / test_dir.name
        files = [(test_dir / "local.png", "local.png")]
        worker = test_dir / "worker"
        if not worker.is_symlink():
            files.extend(
                (worker / filename, filename)
                for filename in (
                    "command.json",
                    "parameters.json",
                    "path-mapping.json",
                    "runtime-environment.yaml",
                    "openjd.log",
                    "openjd-result.json",
                    "openjd-stderr.log",
                )
            )
            files.extend(
                (image, f"worker-{index}.png")
                for index, image in enumerate(sorted((worker / "output").rglob("*.png")), start=1)
            )
        for source, filename in files:
            if source.is_file() and not source.is_symlink():
                target.mkdir(exist_ok=True)
                shutil.copy2(source, target / filename)


def verify(results: Path) -> None:
    """Require a nonempty JUnit report in which every collected test passed."""
    report = results / "junit.xml"
    assert report.is_file(), "Pytest did not produce its JUnit report; see setup/pytest logs."
    try:
        root = ET.parse(report).getroot()
    except (ET.ParseError, OSError) as error:
        raise AssertionError(f"Cannot read the JUnit report: {error}") from error
    assert root.tag in ("testsuite", "testsuites"), f"Unexpected JUnit root: {root.tag}"
    cases = list(root.iter("testcase"))
    assert cases, "The JUnit report contains no integration test cases."
    unsuccessful = [
        case.get("name", "<unnamed>")
        for case in cases
        if any(case.find(tag) is not None for tag in ("skipped", "error", "failure"))
    ]
    assert not unsuccessful, f"Integration cases failed or skipped: {unsuccessful}"
    # Collection errors can be reported on a suite instead of an individual test.
    for suite in root.iter():
        if suite.tag in ("testsuite", "testsuites"):
            for outcome in ("failures", "errors", "skipped"):
                assert (
                    suite.get(outcome, "0") == "0"
                ), f"JUnit {suite.tag} reports {outcome}={suite.get(outcome)}."
    assert not any(
        list(root.iter(tag)) for tag in ("failure", "error", "skipped")
    ), "The JUnit report contains a failure, error, or skip."
    summary = f"All {len(cases)} collected integration tests passed, with zero skips.\n"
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
