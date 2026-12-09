"""Processed dataset and production backend integrity."""

import json
import unittest

import polars as pl
import pyarrow.parquet as pq

from ._support import (
    ROOT,
    PROCESSED_DIR,
    DATASET_PATHS,
    EXPECTED_SIGNATURES,
    EXPECTED_DIMENSIONS,
    EXPECTED_DATASET_BYTES,
    EXPECTED_FINGERPRINTS,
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

        self.assertEqual(len(EXPECTED_SIGNATURES), 8)

        for filename, expected in EXPECTED_SIGNATURES.items():

            with self.subTest(file=filename):

                path = ROOT / filename

                self.assertTrue(path.is_file())

                self.assertEqual(
                    file_sha256(path),
                    expected,
                )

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

    def test_backend_fingerprint_and_policy(self):

        cache.ensure_active_cache_snapshot()

        info = cache.get_cache_info()

        self.assertEqual(info["module_version"], "1.0.0")

        self.assertEqual(
            info["fingerprints"],
            EXPECTED_FINGERPRINTS,
        )

        self.assertEqual(
            info["policies"],
            EXPECTED_CACHE_POLICIES,
        )

        self.assertEqual(info["max_entries"], 120)

        self.assertEqual(
            info["max_payload_bytes"],
            16 * 1024**2,
        )


if __name__ == "__main__":
    unittest.main()
