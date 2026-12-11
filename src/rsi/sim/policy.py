"""The hidden policy: component and severity to area and priority, by version."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml

from rsi.interfaces import Truth, parse_time
from rsi.ownership.team import TeamHistory


@dataclass(frozen=True)
class Policy:
    version: int
    comp_to_area: dict[str, str]
    severity_to_priority: dict[str, str]

    def answer(self, component: str, severity: str) -> tuple[str, str] | None:
        area = self.comp_to_area.get(component)
        if area is None:
            return None
        sev = self.severity_to_priority
        return area, sev.get(severity, sev["*"])

    def components(self) -> set[str]:
        return set(self.comp_to_area)


def load_policy(path: Path) -> Policy:
    d = yaml.safe_load(Path(path).read_text())
    comp = {c: a for a, v in d["areas"].items() for c in v["components"]}
    return Policy(int(d["version"]), comp, {str(k): v for k, v in d["severity_to_priority"].items()})


class PolicySet:
    def __init__(self, v1: Policy, v2: Policy, drift_time: str):
        self.v1, self.v2, self.drift_time = v1, v2, drift_time

    @classmethod
    def from_data(cls, data_dir: Path, drift_time: str) -> "PolicySet":
        return cls(load_policy(data_dir / "policy_v1.yaml"), load_policy(data_dir / "policy_v2.yaml"), drift_time)

    def at(self, sim_time: str) -> Policy:
        return self.v2 if parse_time(sim_time) >= parse_time(self.drift_time) else self.v1

    def by_version(self, version: int) -> Policy:
        return self.v2 if version >= 2 else self.v1

    def truth(self, history: TeamHistory, record: dict, version: int, posted_at: str) -> Truth:
        """Truth for a dataset record under one policy version. Chatter (no component) has no truth."""
        ans = self.by_version(version).answer(record["component"], record["severity"])
        if ans is None:
            return Truth(None, None, None, False)
        return Truth(ans[0], ans[1], history.owner_at(ans[0], posted_at), False)
