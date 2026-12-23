"""Configuration and safety tests for local and remote data sources."""

import tempfile
import unittest
from pathlib import Path

from src.data_source import (
    DEFAULT_HF_DATASET,
    DEFAULT_HF_REVISION,
    DataSource,
    DataSourceError,
    apply_streamlit_secret_settings,
    resolve_data_source,
)


class TestDataSource(unittest.TestCase):
    def test_streamlit_secrets_configure_remote_source(self):
        settings = {}
        apply_streamlit_secret_settings(
            {
                "ABD_DATA_SOURCE": "remote",
                "ABD_HF_DATASET": DEFAULT_HF_DATASET,
                "ABD_HF_REVISION": DEFAULT_HF_REVISION,
                "ABD_RUNTIME_PROFILE": "constrained",
                "HF_TOKEN": "not-copied",
            },
            environ=settings,
        )

        self.assertEqual(
            settings,
            {
                "ABD_DATA_SOURCE": "remote",
                "ABD_HF_DATASET": DEFAULT_HF_DATASET,
                "ABD_HF_REVISION": DEFAULT_HF_REVISION,
                "ABD_RUNTIME_PROFILE": "constrained",
            },
        )
        self.assertTrue(resolve_data_source(environ=settings).is_remote)

    def test_environment_settings_override_streamlit_secrets(self):
        settings = {"ABD_DATA_SOURCE": "local"}
        apply_streamlit_secret_settings(
            {"ABD_DATA_SOURCE": "remote"},
            environ=settings,
        )

        self.assertEqual(settings["ABD_DATA_SOURCE"], "local")

    def test_streamlit_secret_settings_must_be_strings(self):
        with self.assertRaises(DataSourceError):
            apply_streamlit_secret_settings(
                {"ABD_DATA_SOURCE": True},
                environ={},
            )

    def test_default_source_is_local(self):
        source = resolve_data_source(environ={})

        self.assertEqual(source.mode, "local")
        self.assertFalse(source.is_remote)

    def test_remote_source_uses_dataset_and_commit_sha(self):
        source = resolve_data_source(
            environ={
                "ABD_DATA_SOURCE": "remote",
                "ABD_HF_DATASET": DEFAULT_HF_DATASET,
                "ABD_HF_REVISION": DEFAULT_HF_REVISION,
            }
        )

        self.assertTrue(source.is_remote)
        self.assertEqual(
            source.artifact_uri("earthquake_features.parquet"),
            "hf://datasets/"
            "maullanailhammm/global-earthquake-analytics@"
            "cf561def55aad6552dc599fb7bd0b0508b3ffb26/"
            "earthquake_features.parquet",
        )
        self.assertEqual(
            source.artifact_url("temporal_calendar.parquet"),
            "https://huggingface.co/datasets/"
            "maullanailhammm/global-earthquake-analytics/resolve/"
            "cf561def55aad6552dc599fb7bd0b0508b3ffb26/"
            "temporal_calendar.parquet",
        )

    def test_remote_rejects_mutable_or_invalid_revision(self):
        for revision in (
            "main",
            "cf561def",
            "z" * 40,
            "",
        ):
            with self.subTest(revision=revision):
                with self.assertRaises(DataSourceError):
                    resolve_data_source(
                        mode="remote",
                        dataset_id=DEFAULT_HF_DATASET,
                        revision=revision,
                    )

    def test_unknown_mode_is_not_a_local_fallback(self):
        with self.assertRaises(DataSourceError):
            resolve_data_source(mode="cloud")

    def test_remote_artifact_resolution_does_not_require_local_files(self):
        with tempfile.TemporaryDirectory() as directory:
            missing = Path(directory) / "not-present"
            source = resolve_data_source(
                mode="remote",
                dataset_id=DEFAULT_HF_DATASET,
                revision=DEFAULT_HF_REVISION,
                processed_dir=missing,
            )

            self.assertFalse(missing.exists())
            self.assertTrue(
                source.artifact_uri(
                    "earthquake_features.parquet"
                ).startswith("hf://")
            )

    def test_small_artifact_reader_is_bounded_to_reference_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "metadata.json").write_bytes(b"{}")
            source = resolve_data_source(
                mode="local",
                processed_dir=root,
            )

            self.assertEqual(
                source.read_small_artifact_bytes("metadata.json"),
                b"{}",
            )
            with self.assertRaises(ValueError):
                source.read_small_artifact_bytes(
                    "earthquake_features.parquet"
                )


if __name__ == "__main__":
    unittest.main()
