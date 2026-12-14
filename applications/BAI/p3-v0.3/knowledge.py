"""Resource profiles are deliberate experimental variables, not auto-ingestion."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Profile:
    guidance: tuple[str, ...]
    enabled: bool = True


PROFILES = {
    "general": Profile(()),
    "pb_core": Profile(("pb_core_v04",)),
    "pb_core_wwjd": Profile(("pb_core_v04", "wwjd_reviewed_situations"), enabled=False),
}
