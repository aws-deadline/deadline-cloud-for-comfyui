# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
"""Reproduce model staging hash-cache misses without ComfyUI, AWS, or model weights.

Run with Python 3.13 and deadline-job-attachments==0.3.1 installed:
    python scripts/repro_model_hash_cache.py --output-dir /tmp/comfy-hash-repro

The output directory must not exist. Each case hashes in a new subprocess,
using the real job-attachments hashing path and persistent SQLite cache.
This tests cache behavior, not physical disk throughput or cloud submission.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import os
import platform
import sqlite3
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from time import perf_counter
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))


def hash_case(request: dict[str, Any]) -> dict[str, Any]:
    from deadline.job_attachments import upload
    from deadline.job_attachments.asset_manifests import hash_algorithms
    from deadline.job_attachments.caches.hash_cache import HashCache

    # Supplying an unused uploader prevents construction of an AWS session/client.
    manager = upload.S3AssetManager(asset_uploader=cast(upload.S3AssetUploader, object()))
    bytes_read = 0
    files: list[dict[str, Any]] = []

    @contextmanager
    def counted_open(file_path: str, mode: str) -> Iterator[Any]:
        nonlocal bytes_read
        with open(file_path, mode) as stream:

            def read(size: int) -> bytes:
                nonlocal bytes_read
                data = stream.read(size)
                bytes_read += len(data)
                return data

            yield SimpleNamespace(read=read)

    started = perf_counter()
    with (
        HashCache(cache_dir=request["cache_dir"]) as cache,
        patch.object(hash_algorithms, "open", counted_open, create=True),
        patch.object(upload, "hash_file", wraps=hash_algorithms.hash_file) as hasher,
    ):
        assert cache.enabled, "SQLite cache must be available for this reproduction"
        for filename in request["paths"]:
            path = Path(filename)
            status, size, manifest_path = manager._process_input_path(path, str(path.parent), cache)
            stat = path.stat()
            files.append(
                {
                    "path": str(path),
                    "status": status.name,
                    "hash": manifest_path.hash,
                    "size": size,
                    "device": stat.st_dev,
                    "file_id": stat.st_ino,
                    "mtime_ns": stat.st_mtime_ns,
                }
            )
        hash_calls = hasher.call_count

    with sqlite3.connect(Path(request["cache_dir"]) / "hash_cache.db") as connection:
        cache_paths = [
            bytes(row[0]).decode("utf-8", errors="surrogatepass")
            for row in connection.execute("SELECT file_path FROM hashesV4 ORDER BY file_path")
        ]
    result = {
        "case": request["case"],
        "pid": os.getpid(),
        "hash_calls": hash_calls,
        "bytes_read_by_hasher": bytes_read,
        "elapsed_seconds": perf_counter() - started,
        "files": files,
        "cache_paths": cache_paths,
    }
    assert hash_calls == request["expected_calls"], result
    assert bytes_read == request["expected_calls"] * request["file_bytes"], result
    return result


def reproduce(output_dir: Path, legacy_staging: bool = False) -> None:
    from deadline.comfyui_submitter.get_local_assets import stage_local_models
    from deadline.comfyui_submitter.model_paths import attach_model_paths
    from deadline.comfyui_submitter.submit import JOB_TEMPLATE, create_job_bundle

    output_dir.mkdir(parents=True, exist_ok=False)
    models_dir = output_dir / "models"
    models_dir.mkdir()
    file_bytes = 8 * 1024 * 1024
    # Distinct deterministic synthetic contents, written to ordinary files.
    sources: dict[str, Path] = {}
    for index, name in enumerate(("shared", "only_a", "only_b"), start=1):
        source = models_dir / f"{name}.safetensors"
        source.write_bytes(bytes([index]) * file_bytes)
        sources[f"checkpoints/{source.name}"] = source
    workflows = {
        "A": [key for key in sources if "only_b" not in key],
        "B": [key for key in sources if "only_a" not in key],
    }
    cases: list[dict[str, Any]] = []

    def run_case(label: str, paths: list[Path], cache: str, expected_calls: int) -> None:
        request = {
            "case": label,
            "paths": [str(path) for path in paths],
            "cache_dir": str(output_dir / cache),
            "expected_calls": expected_calls,
            "file_bytes": file_bytes,
        }
        request_path = output_dir / f"{len(cases):02d}-request.json"
        result_path = output_dir / f"{len(cases):02d}-result.json"
        request_path.write_text(json.dumps(request, indent=2), encoding="utf-8")
        subprocess.run(
            [
                sys.executable,
                str(Path(__file__).resolve()),
                "--worker-request",
                str(request_path),
                "--worker-result",
                str(result_path),
            ],
            check=True,
        )
        result = json.loads(result_path.read_text(encoding="utf-8"))
        cases.append(result)
        print(
            f"{label:32} calls={result['hash_calls']} "
            f"read={result['bytes_read_by_hasher'] // (1024 * 1024):2} MiB",
            flush=True,
        )

    for label, workflow, expected in (
        ("original A first", "A", 2),
        ("original A repeat", "A", 0),
        ("original B shares one model", "B", 1),
        ("original A after B", "A", 0),
    ):
        run_case(label, [sources[key] for key in workflows[workflow]], "original-cache", expected)

    def bundle_models(workflow: str) -> dict[str, Path]:
        bundle, _ = create_job_bundle(
            JOB_TEMPLATE, {}, f"synthetic-{workflow}", output_dir / "bundles"
        )
        selected = {key: sources[key] for key in workflows[workflow]}
        directories = {key: "checkpoints" for key in selected}
        mapped = (
            None
            if legacy_staging
            else attach_model_paths(selected, directories, bundle / "template.yaml")
        )
        staged = (
            mapped.filenames
            if mapped is not None
            else stage_local_models(selected, directories, bundle / "local_models")
        )
        assert len(staged) == 2
        for key, target in staged.items():
            assert target.samefile(selected[key]), "The underlying model file must be unchanged"
            assert target.stat().st_mtime_ns == selected[key].stat().st_mtime_ns
        return staged

    for index, workflow in enumerate(("A", "A", "B", "A")):
        staged = bundle_models(workflow)
        run_case(
            f"new bundle {workflow} submission {index + 1}",
            list(staged.values()),
            "staged-cache",
            2 if legacy_staging else (2, 0, 1, 0)[index],
        )
        if index == 0:
            run_case("same staged paths control", list(staged.values()), "staged-cache", 0)

    # Existing stable-path entries must invalidate when a file's contents/mtime change.
    shared = sources["checkpoints/shared.safetensors"]
    before = shared.stat()
    with shared.open("r+b") as stream:
        stream.write(b"changed")
    os.utime(shared, ns=(before.st_atime_ns, before.st_mtime_ns + 2_000_000_000))
    run_case(
        "original A modified shared",
        [sources[key] for key in workflows["A"]],
        "original-cache",
        1,
    )
    assert cases[-1]["files"][0]["hash"] != cases[0]["files"][0]["hash"]
    run_case(
        "new bundle A modified shared",
        list(bundle_models("A").values()),
        "staged-cache",
        2 if legacy_staging else 1,
    )
    replacement = models_dir / "replacement.tmp"
    replacement.write_bytes(b"r" * file_bytes)
    os.utime(replacement, ns=(before.st_atime_ns, before.st_mtime_ns + 4_000_000_000))
    replacement.replace(shared)
    previous_hash = cases[-1]["files"][1]["hash"]
    run_case(
        "new bundle A replaced shared",
        list(bundle_models("A").values()),
        "staged-cache",
        2 if legacy_staging else 1,
    )
    # Staging/model attachment dictionaries are sorted by model ID: only_a, then shared.
    assert cases[-1]["files"][1]["hash"] != previous_hash

    report = {
        "python": sys.version,
        "platform": platform.platform(),
        "job_attachments": importlib.metadata.version("deadline-job-attachments"),
        "submitter_commit": subprocess.check_output(
            ["git", "-C", str(REPO_ROOT), "rev-parse", "HEAD"], text=True
        ).strip(),
        "synthetic_file_bytes": file_bytes,
        "legacy_staging": legacy_staging,
        "source_sha256": {
            name: hashlib.sha256((REPO_ROOT / name).read_bytes()).hexdigest()
            for name in (
                "src/deadline/comfyui_submitter/model_paths.py",
                "src/deadline/comfyui_submitter/routes.py",
                "src/deadline/comfyui_submitter/comfy_cli_job_template.yaml",
                "scripts/repro_model_hash_cache.py",
            )
        },
        "cases": cases,
        "scope": "Local cache reproduction; no workflow execution, AWS calls, or disk benchmark.",
    }
    (output_dir / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"All assertions passed. Evidence: {output_dir / 'report.json'}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument(
        "--legacy-staging",
        action="store_true",
        help="Run the original bundle-per-submission staging",
    )
    parser.add_argument("--worker-request", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--worker-result", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker_request:
        if not args.worker_result:
            parser.error("--worker-result is required for a worker")
        result = hash_case(json.loads(args.worker_request.read_text(encoding="utf-8")))
        args.worker_result.write_text(json.dumps(result, indent=2), encoding="utf-8")
    elif args.output_dir:
        reproduce(args.output_dir.resolve(), args.legacy_staging)
    else:
        parser.error("--output-dir is required")


if __name__ == "__main__":
    main()
