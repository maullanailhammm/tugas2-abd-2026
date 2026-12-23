"""Centralized local and immutable Hugging Face dataset configuration."""

from dataclasses import dataclass
import os
from pathlib import Path
import re
from urllib.error import URLError
from urllib.request import urlopen


PROJECT_ROOT = Path(__file__).resolve().parents[1]
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"

DATA_SOURCE_ENV = "ABD_DATA_SOURCE"
HF_DATASET_ENV = "ABD_HF_DATASET"
HF_REVISION_ENV = "ABD_HF_REVISION"

DEFAULT_HF_DATASET = "maullanailhammm/global-earthquake-analytics"
DEFAULT_HF_REVISION = "cf561def55aad6552dc599fb7bd0b0508b3ffb26"

ARTIFACT_FILENAMES = (
    "earthquake_features.parquet",
    "temporal_calendar.parquet",
    "iqr_thresholds.parquet",
    "metadata.json",
)
SMALL_ARTIFACT_FILENAMES = frozenset(
    {
        "temporal_calendar.parquet",
        "iqr_thresholds.parquet",
        "metadata.json",
    }
)
MAX_SMALL_ARTIFACT_BYTES = 1_048_576
_DATASET_ID_PATTERN = re.compile(
    r"[A-Za-z0-9][A-Za-z0-9_.-]*/[A-Za-z0-9][A-Za-z0-9_.-]*"
)
_REVISION_PATTERN = re.compile(r"[0-9a-fA-F]{40}")


class DataSourceError(ValueError):
    """Raised when a configured dataset source is invalid or unavailable."""


def apply_streamlit_secret_settings(secrets, environ=None):
    """Expose supported Streamlit secrets to import-time runtime settings."""
    settings = os.environ if environ is None else environ
    for name in (
        DATA_SOURCE_ENV,
        HF_DATASET_ENV,
        HF_REVISION_ENV,
        "ABD_RUNTIME_PROFILE",
    ):
        if name in settings or name not in secrets:
            continue
        value = secrets[name]
        if not isinstance(value, str):
            raise DataSourceError(f"{name} must be a string.")
        settings[name] = value


@dataclass(frozen=True)
class DataSource:
    mode: str
    processed_dir: Path = PROCESSED_DIR
    dataset_id: str | None = None
    revision: str | None = None

    def __post_init__(self):
        object.__setattr__(self, "processed_dir", Path(self.processed_dir))

        if self.mode not in ("local", "remote"):
            raise DataSourceError(
                f"Invalid {DATA_SOURCE_ENV}: choose local or remote."
            )

        if self.mode == "local":
            if self.dataset_id is not None or self.revision is not None:
                raise DataSourceError(
                    "Local data sources cannot include Hugging Face settings."
                )
            return

        if (
            self.dataset_id is None
            or not _DATASET_ID_PATTERN.fullmatch(self.dataset_id)
        ):
            raise DataSourceError(
                f"{HF_DATASET_ENV} must be an owner/dataset repository ID."
            )

        if (
            self.revision is None
            or not _REVISION_PATTERN.fullmatch(self.revision)
        ):
            raise DataSourceError(
                f"{HF_REVISION_ENV} must be a 40-character commit SHA."
            )

        object.__setattr__(self, "revision", self.revision.lower())

    @property
    def is_remote(self):
        return self.mode == "remote"

    def identity(self):
        if not self.is_remote:
            return {"mode": "local"}

        return {
            "mode": self.mode,
            "dataset_id": self.dataset_id,
            "revision": self.revision,
        }

    def artifact_uri(self, filename):
        if filename not in ARTIFACT_FILENAMES:
            raise ValueError(f"Unknown processed artifact: {filename}")

        if not self.is_remote:
            return str(self.processed_dir / filename)

        return (
            f"hf://datasets/{self.dataset_id}@{self.revision}/"
            f"{filename}"
        )

    def artifact_url(self, filename):
        if filename not in ARTIFACT_FILENAMES:
            raise ValueError(f"Unknown processed artifact: {filename}")
        if not self.is_remote:
            raise ValueError("HTTP URLs are only available for remote sources.")

        return (
            f"https://huggingface.co/datasets/{self.dataset_id}/resolve/"
            f"{self.revision}/{filename}"
        )

    def read_small_artifact_bytes(self, filename):
        if filename not in SMALL_ARTIFACT_FILENAMES:
            raise ValueError(
                f"Refusing to buffer non-reference dataset artifact: "
                f"{filename}"
            )

        if not self.is_remote:
            path = self.processed_dir / filename
            size = path.stat().st_size
            if size > MAX_SMALL_ARTIFACT_BYTES:
                raise DataSourceError(
                    f"Reference artifact exceeds the "
                    f"{MAX_SMALL_ARTIFACT_BYTES:,}-byte limit: {path}"
                )
            return path.read_bytes()

        url = self.artifact_url(filename)
        try:
            with urlopen(url, timeout=30) as response:
                payload = response.read(MAX_SMALL_ARTIFACT_BYTES + 1)
        except (URLError, TimeoutError, OSError) as exc:
            raise DataSourceError(
                f"Unable to read pinned Hugging Face artifact: {url}"
            ) from exc

        if len(payload) > MAX_SMALL_ARTIFACT_BYTES:
            raise DataSourceError(
                f"Reference artifact exceeds the "
                f"{MAX_SMALL_ARTIFACT_BYTES:,}-byte limit: {url}"
            )
        return payload

    def configure_connection(self, connection):
        if self.is_remote:
            connection.execute("INSTALL httpfs")
            connection.execute("LOAD httpfs")


def resolve_data_source(
    mode=None,
    *,
    dataset_id=None,
    revision=None,
    processed_dir=PROCESSED_DIR,
    environ=None,
):
    """Resolve environment settings without falling back between modes."""
    settings = os.environ if environ is None else environ
    selected_mode = (
        settings.get(DATA_SOURCE_ENV, "local")
        if mode is None
        else mode
    )

    if selected_mode == "local":
        return DataSource(
            mode="local",
            processed_dir=Path(processed_dir),
        )

    if selected_mode != "remote":
        raise DataSourceError(
            f"Invalid {DATA_SOURCE_ENV}: choose local or remote."
        )

    selected_dataset = (
        settings.get(HF_DATASET_ENV, DEFAULT_HF_DATASET)
        if dataset_id is None
        else dataset_id
    )
    selected_revision = (
        settings.get(HF_REVISION_ENV, DEFAULT_HF_REVISION)
        if revision is None
        else revision
    )

    return DataSource(
        mode="remote",
        processed_dir=Path(processed_dir),
        dataset_id=selected_dataset,
        revision=selected_revision,
    )
