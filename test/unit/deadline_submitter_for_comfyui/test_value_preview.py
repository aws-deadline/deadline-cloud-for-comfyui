# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
"""
The preview line each value node shows, and the values the frontend counts for it. The panel's
TypeScript is compiled into a temporary folder, and value_preview.js runs in Node. Its values must
be the ones values.py makes, which the nodes output and the job's tasks run, or the preview would
say something a run doesn't do. Skipped without the build tools that `npm ci` in frontend/ installs.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

from deadline.comfyui_submitter import values

NODE = shutil.which("node")
FRONTEND = Path(__file__).resolve().parents[3] / "frontend"
TSC = FRONTEND / "node_modules" / ".bin" / ("tsc.cmd" if os.name == "nt" else "tsc")
MISSING_TOOLS = NODE is None or not TSC.exists()
if MISSING_TOOLS and os.environ.get("COMFYUI_DEADLINE_REQUIRE_PANEL_TESTS") == "1":
    raise RuntimeError("The preview tests need Node.js, and npm ci run in frontend/")
pytestmark = pytest.mark.skipif(MISSING_TOOLS, reason="Needs Node.js, and npm ci run in frontend/")

# Calls each case's function of value_preview.js, and prints each result or error as JSON. BigInts
# are printed as strings.
RUNNER = """
import { readFileSync } from "node:fs";
const preview = await import(process.argv[2]);
const cases = JSON.parse(readFileSync(process.argv[3], "utf-8"));
const results = cases.map(([name, args]) => {
  try {
    const value = preview[name](...args);
    return { value: JSON.parse(JSON.stringify(value, (key, item) => typeof item === "bigint" ? String(item) : item)) };
  } catch (error) {
    return { error: String(error.message ?? error) };
  }
});
console.log(JSON.stringify(results));
"""


@pytest.fixture(scope="module")
def compiled(tmp_path_factory) -> Path:
    """The compiled value_preview.js, built into a temporary folder, not the extension's."""
    out = tmp_path_factory.mktemp("preview-build")
    result = subprocess.run(
        [str(TSC), "-p", str(FRONTEND), "--outDir", str(out)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    (out / "package.json").write_text('{"type": "module"}')
    (out / "runner.mjs").write_text(RUNNER)
    return out


@pytest.fixture
def call(compiled, tmp_path):
    """Runs functions of value_preview.js with arguments, and returns each result or error."""

    def run(*cases: tuple[str, list[Any]]) -> list[dict[str, Any]]:
        file = tmp_path / "cases.json"
        file.write_text(json.dumps([[name, args] for name, args in cases]))
        result = subprocess.run(
            [
                str(NODE),
                str(compiled / "runner.mjs"),
                (compiled / "value_preview.js").as_uri(),
                str(file),
            ],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        assert result.returncode == 0, result.stderr
        return json.loads(result.stdout)

    return run


def preview(call, name: str, *args: Any) -> str:
    [result] = call((name, list(args)))
    assert "value" in result, result
    return result["value"]


@pytest.mark.parametrize(
    "name, args, shown",
    [
        # The approved mock's previews.
        ("intPreview", ["Range", 1, 4, 1, ""], "4 values: 1, 2, 3, 4"),
        ("intPreview", ["List", 1, 4, 1, "42, 1234, 9001"], "3 values: 42, 1234, 9001"),
        (
            "floatPreview",
            ["Range", 5.0, 8.0, 0.5, ""],
            "7 values: 5.0, 5.5, 6.0, 6.5, 7.0, 7.5, 8.0",
        ),
        ("floatPreview", ["List", 0, 0, 1, "5, 6.5, 8"], "3 values: 5.0, 6.5, 8.0"),
        ("textPreview", ["a, b\nc, d\ne, f"], "3 values: lines 1–3"),
        ("combinePreview", [[4, 3]], "4 × 3 = 12 combinations"),
        # Long lists are shortened.
        ("intPreview", ["Range", 1, 100, 1, ""], "100 values: 1, 2, 3, …, 100"),
        ("intPreview", ["List", 0, 0, 1, "7"], "1 value: 7"),
        ("textPreview", ["only"], "1 value: line 1"),
        ("combinePreview", [[1000, 20]], "1,000 × 20 = 20,000 combinations"),
        ("combinePreview", [[4, None]], "4 × ? combinations"),
        ("combinePreview", [[]], "Connect two or more lists"),
        # Seeds a JavaScript number can't hold, as typed in a list.
        (
            "intPreview",
            ["List", 0, 0, 1, "18446744073709551615"],
            "1 value: 18446744073709551615",
        ),
    ],
)
def test_previews_say_what_the_node_makes(call, name, args, shown):
    assert preview(call, name, *args) == shown


def test_previews_say_whats_wrong_with_the_values(call):
    assert preview(call, "intPreview", "List", 0, 0, 1, "1,,2") == (
        "Int Values has an empty value between commas."
    )
    assert preview(call, "floatPreview", "List", 0, 0, 1, "five") == (
        "Float Values: 'five' isn't a number."
    )
    assert preview(call, "textPreview", "\n\n") == (
        "Text Values has no values. Type one value on each line."
    )


# Widget values that the preview and the nodes must read alike, including ones they refuse.
INT_CASES = [
    ["Range", 1, 4, 1, ""],
    ["Range", 4, 1, 1, ""],
    ["Range", 1, 10, 3, ""],
    ["Range", 1, 9, 3, ""],
    ["Range", 1, 4, 0, ""],
    ["Range", 1, 100_001, 1, ""],
    ["List", 0, 0, 1, "42, 1234, 9001"],
    ["List", 0, 0, 1, " 1 ,2,   3 "],
    ["List", 0, 0, 1, "0, 18446744073709551615"],
    ["List", 0, 0, 1, "18446744073709551616"],
    ["List", 0, 0, 1, "-9223372036854775808"],
    ["List", 0, 0, 1, "1,,2"],
    ["List", 0, 0, 1, "1.5"],
    ["List", 0, 0, 1, ""],
    ["Pair", 0, 0, 1, "1"],
]
FLOAT_CASES = [
    ["Range", 5.0, 8.0, 0.5, ""],
    ["Range", 0.1, 0.5, 0.1, ""],
    ["Range", 0.0, 1.0, 0.1, ""],
    ["Range", 8.0, 5.0, 1.5, ""],
    ["Range", 1.0, 2.0, 0.3, ""],
    ["Range", 0.01, 0.05, 0.01, ""],
    ["Range", 5.0, 8.0, 0.0, ""],
    ["List", 0, 0, 1, "5, 6.5, 8"],
    ["List", 0, 0, 1, "1e-5, 1e16, -0, 0.1"],
    ["List", 0, 0, 1, "nan"],
    ["List", 0, 0, 1, "1e999"],
    ["List", 0, 0, 1, "5,,6"],
]
TEXT_CASES = [
    "a red car, studio\na red car, rain",
    "one\r\ntwo\rthree",
    "one\n\ntwo\n",
    "  indented  \nnext",
    "\n \n",
]


def _python(function, *args: Any) -> dict[str, Any]:
    try:
        return {"value": function(*args)}
    except ValueError as e:
        return {"error": str(e)}


def test_the_preview_counts_the_int_values_the_node_makes(call):
    results = call(*[("intValues", case) for case in INT_CASES])
    for case, result in zip(INT_CASES, results):
        expected = _python(values.int_values, *case)
        if "error" in expected:
            assert "error" in result, (case, result)
        else:
            assert result == {"value": [str(number) for number in expected["value"]]}, case


def test_the_preview_counts_the_float_values_the_node_makes(call):
    results = call(*[("floatValues", case) for case in FLOAT_CASES])
    for case, result in zip(FLOAT_CASES, results):
        expected = _python(values.float_values, *case)
        if "error" in expected:
            assert "error" in result, (case, result)
        else:
            assert result == expected, case


def test_the_preview_counts_the_lines_the_node_makes(call):
    results = call(*[("textValues", [case]) for case in TEXT_CASES])
    for case, result in zip(TEXT_CASES, results):
        expected = _python(values.text_values, case)
        assert ("error" in result) == ("error" in expected), (case, result)
        if "value" in expected:
            assert result == expected, case


@pytest.mark.parametrize(
    "number", [5.0, 6.5, 0.1, 0.30000000000000004, -2.25, 12.0, 1e-5, 1e16, 1.5e300, 123456.789]
)
def test_floats_are_shown_as_file_names_and_monitor_show_them(call, number):
    """The preview shows each float as the task's file names and Deadline Cloud monitor do."""
    assert preview(call, "formatFloat", number) == values.format_float(number)
