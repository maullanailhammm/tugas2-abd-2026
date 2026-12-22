"""Processed dataset and production backend integrity."""

import json
import unittest
import hashlib
import os
import platform
from importlib import metadata as package_metadata
from copy import deepcopy

import polars as pl
import pyarrow.parquet as pq

from ._support import (
    ROOT,
    PROCESSED_DIR,
    DATASET_PATHS,
    EXPECTED_SIGNATURES,
    EXPECTED_DIMENSIONS,
    EXPECTED_DATASET_BYTES,
    EXPECTED_DATASET_FINGERPRINT,
    EXPECTED_BACKEND_SOURCE_SHA256,
    EXPECTED_CACHE_POLICIES,
    cache,
    file_sha256,
)


class TestDataIntegrity(unittest.TestCase):

    @classmethod
    def setUpClass(cls):

        cls.metadata = json.loads(
            (PROCESSED_DIR / "metadata.json")
            .read_text(encoding="utf-8")
        )

    def test_protected_file_hashes(self):

        self.assertEqual(len(EXPECTED_SIGNATURES), 4)

        for filename, expected in EXPECTED_SIGNATURES.items():

            with self.subTest(file=filename):

                path = ROOT / filename

                self.assertTrue(path.is_file())

                self.assertEqual(
                    file_sha256(path),
                    expected,
                )

        self.assertEqual(len(EXPECTED_BACKEND_SOURCE_SHA256), 4)

        for filename, expected in EXPECTED_BACKEND_SOURCE_SHA256.items():
            with self.subTest(file=filename):
                path = ROOT / filename
                self.assertTrue(path.is_file())
                normalized = path.read_bytes().replace(b"\r\n", b"\n")
                self.assertEqual(hashlib.sha256(normalized).hexdigest(), expected)

    def test_dashboard_source_compiles(self):
        # app.py is intentionally evolving in Phase 3; no stale hash assertion.
        path = ROOT / "app.py"
        self.assertTrue(path.is_file())
        compile(path.read_bytes(), str(path), "exec")

    def test_parquet_dimensions(self):

        for name, path in DATASET_PATHS.items():

            with self.subTest(dataset=name):

                footer = pq.read_metadata(path)

                schema = pl.scan_parquet(path).collect_schema()

                self.assertEqual(
                    (footer.num_rows, len(schema)),
                    EXPECTED_DIMENSIONS[name],
                )

    def test_parquet_schema(self):

        for path in DATASET_PATHS.values():

            with self.subTest(dataset=path.name):

                actual = [
                    {"name": name, "dtype": str(dtype)}
                    for name, dtype in (
                        pl.scan_parquet(path)
                        .collect_schema()
                        .items()
                    )
                ]

                self.assertEqual(
                    actual,
                    self.metadata["files"][path.name]["schema"],
                )

    def test_metadata_file_reconciliation(self):

        for name, path in DATASET_PATHS.items():

            with self.subTest(dataset=name):

                reference = self.metadata["files"][path.name]

                rows, columns = EXPECTED_DIMENSIONS[name]

                self.assertEqual(reference["records"], rows)

                self.assertEqual(reference["columns"], columns)

                self.assertEqual(
                    path.stat().st_size,
                    EXPECTED_DATASET_BYTES[name],
                )

                self.assertEqual(
                    reference["size_bytes"],
                    path.stat().st_size,
                )

                self.assertEqual(
                    reference["sha256"],
                    EXPECTED_SIGNATURES[
                        path.relative_to(ROOT).as_posix()
                    ],
                )

    def test_metadata_version(self):

        self.assertEqual(
            self.metadata["metadata_version"],
            "1.0.0",
        )

    def test_backend_fingerprint(self):
        cache.ensure_active_cache_snapshot()
        info = cache.get_cache_info()
        snapshot = cache.ACTIVE_CACHE_SNAPSHOT
        data = {name: file_sha256(ROOT / name) for name in EXPECTED_SIGNATURES}
        backend = {
            name: file_sha256(ROOT / name)
            for name in EXPECTED_BACKEND_SOURCE_SHA256
        }
        runtime = expected_runtime()
        expected = independent_fingerprints(data, backend, runtime)

        self.assertEqual(info["module_version"], "1.1.0")
        self.assertEqual(info["key_schema_version"], "1.0.0")
        self.assertEqual(data, EXPECTED_SIGNATURES)
        self.assertEqual(expected["dataset"], EXPECTED_DATASET_FINGERPRINT)
        self.assertEqual(snapshot["data_manifest"], data)
        self.assertEqual(snapshot["backend_manifest"], backend)
        self.assertEqual(snapshot["runtime"], runtime)
        self.assertEqual(info["runtime"], runtime)
        self.assertEqual(snapshot["fingerprints"], expected)
        self.assertEqual(info["fingerprints"], expected)
        self.assertEqual(cache.ACTIVE_CACHE_FINGERPRINT, expected["combined"])
        key = json.loads(cache.build_group_cache_key("kpi_temporal"))
        self.assertEqual(key["fingerprint"], expected["combined"])
        self.assertEqual(key["options"]["implementation_version"], "1.1.0")

    def test_backend_policy(self):
        info = cache.get_cache_info()
        profile = expected_runtime()["runtime_profile"]
        policies = deepcopy(EXPECTED_CACHE_POLICIES)
        for group, capacity in profile["cache_entries"].items():
            policies[group]["max_entries"] = capacity
        self.assertEqual(info["runtime_profile"], profile)
        self.assertEqual(cache.DUCKDB_MEMORY_LIMIT, profile["memory_limit"])
        self.assertEqual(cache.DUCKDB_THREADS, profile["threads"])
        self.assertEqual(info["policies"], policies)
        self.assertEqual(set(info["active_groups"]), set(profile["cache_entries"]))
        self.assertEqual(info["max_entries"], sum(profile["cache_entries"].values()))
        self.assertEqual(info["max_payload_bytes"], profile["max_payload_bytes"])

    def test_fingerprint_change_isolation(self):
        # Synthetic manifests only: never mutate the real source or dataset.
        data = {"data/file.parquet": "a" * 64}
        backend = {"src/cache.py": "b" * 64}
        runtime = {"python": "test", "runtime_profile": {"name": "local"}}
        reference = independent_fingerprints(data, backend, runtime)
        self.assertEqual(cache.fingerprint_from_manifests(data, backend, runtime), reference)
        cases = (
            ({"data/file.parquet": "c" * 64}, backend, runtime, "dataset"),
            (data, {"src/cache.py": "d" * 64}, runtime, "backend"),
            (data, backend, {"python": "test", "runtime_profile": {"name": "constrained"}}, "backend"),
        )
        for new_data, new_backend, new_runtime, changed in cases:
            with self.subTest(changed=changed):
                expected = independent_fingerprints(new_data, new_backend, new_runtime)
                actual = cache.fingerprint_from_manifests(new_data, new_backend, new_runtime)
                self.assertEqual(actual, expected)
                self.assertNotEqual(actual[changed], reference[changed])
                self.assertNotEqual(actual["combined"], reference["combined"])
                other = "backend" if changed == "dataset" else "dataset"
                self.assertEqual(actual[other], reference[other])


def expected_runtime():
    """Independent policy reference, not derived from production diagnostics."""
    name = os.environ.get("ABD_RUNTIME_PROFILE", "local")
    groups = ("metadata_options", "kpi_temporal", "distribution_quality", "spatial", "explorer")
    if name == "local":
        memory, threads, entries, payload, serialize = (
            "4GB", min(4, os.cpu_count() or 1), (8, 32, 32, 16, 32), 16 * 1024**2, False
        )
    elif name == "constrained":
        memory, threads, entries, payload, serialize = (
            "512MB", 1, (2, 4, 2, 2, 4), 4 * 1024**2, True
        )
    else:
        raise ValueError(f"Unexpected runtime profile: {name}")
    return {
        "python": platform.python_version(),
        **{name: package_metadata.version(name) for name in ("duckdb", "polars", "pyarrow", "streamlit", "numpy")},
        "runtime_profile": {
            "name": name, "memory_limit": memory, "threads": threads,
            "cache_entries": dict(zip(groups, entries)),
            "max_payload_bytes": payload, "serialize_queries": serialize,
        },
    }


def independent_fingerprints(data, backend, runtime):
    """Reference implementation of the documented canonical SHA-256 contract."""
    def digest(value):
        encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)
        return hashlib.sha256(encoded.encode("utf-8")).hexdigest()
    data_id = digest(data)
    backend_id = digest({"files": backend, "runtime": runtime})
    return {
        "dataset": data_id,
        "backend": backend_id,
        "combined": digest({"dataset": data_id, "backend": backend_id}),
    }


if __name__ == "__main__":
    unittest.main()
