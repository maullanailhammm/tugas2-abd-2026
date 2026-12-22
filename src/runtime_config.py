"""Explicit, import-time runtime profiles for the analytical backend."""
from dataclasses import dataclass
import os

PROFILE_ENV = "ABD_RUNTIME_PROFILE"
GROUPS = ("metadata_options", "kpi_temporal", "distribution_quality", "spatial", "explorer")

@dataclass(frozen=True)
class RuntimeProfile:
    name: str
    memory_limit: str
    threads: int
    max_entries: tuple[int, ...]
    max_payload_bytes: int
    serialize_queries: bool

    def diagnostics(self):
        return {
            "name": self.name,
            "memory_limit": self.memory_limit,
            "threads": self.threads,
            "cache_entries": dict(zip(GROUPS, self.max_entries)),
            "max_payload_bytes": self.max_payload_bytes,
            "serialize_queries": self.serialize_queries,
        }


def resolve_profile(name=None):
    """Fail closed for an unknown profile. Default preserves Phase 2 policy."""
    if name is None:
        name = os.environ.get(PROFILE_ENV, "local")
    if name == "local":
        return RuntimeProfile(name, "4GB", min(4, os.cpu_count() or 1),
                              (8, 32, 32, 16, 32), 16 * 1024**2, False)
    if name == "constrained":
        return RuntimeProfile(name, "512MB", 1, (2, 4, 2, 2, 4),
                              4 * 1024**2, True)
    raise ValueError(f"Invalid {PROFILE_ENV}: choose local or constrained.")


def apply_cache_capacity(policies, profile):
    """Preserve TTL and disabled groups; change only enabled capacities."""
    result = {name: dict(policy) for name, policy in policies.items()}
    for name, capacity in zip(GROUPS, profile.max_entries):
        if not result[name]["enabled"]:
            raise ValueError(f"Expected enabled cache group: {name}")
        result[name]["max_entries"] = capacity
    return result
