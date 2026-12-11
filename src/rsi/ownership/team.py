"""team.yaml parsing and the version history used to answer "who owned this area at that time"."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml

from rsi.interfaces import parse_time

BOT = "bot"


@dataclass(frozen=True)
class Area:
    owner: str
    description: str


@dataclass(frozen=True)
class Person:
    role: str
    rank: int


@dataclass(frozen=True)
class Team:
    version: int
    areas: dict[str, Area]
    people: dict[str, Person]
    priorities: tuple[str, ...]

    def rank(self, actor: str) -> int | None:
        """Rank of an actor: the bot is rank 0, roster people their rank, anyone else None."""
        if actor == BOT:
            return 0
        p = self.people.get(actor)
        return p.rank if p else None

    def owner(self, area: str | None) -> str | None:
        a = self.areas.get(area) if area else None
        return a.owner if a else None

    def area_names(self) -> list[str]:
        return list(self.areas)


def parse_team(data: dict) -> Team:
    return Team(
        version=int(data["version"]),
        areas={n: Area(owner=a["owner"], description=a["description"]) for n, a in data["areas"].items()},
        people={n: Person(role=p["role"], rank=int(p["rank"])) for n, p in data["people"].items()},
        priorities=tuple(data["priorities"]),
    )


def load_team(path: Path) -> Team:
    return parse_team(yaml.safe_load(Path(path).read_text()))


class TeamHistory:
    """The version-1 team before the drift timestamp and the version-2 team from it."""

    def __init__(self, v1: Team, v2: Team, drift_time: str):
        self.v1, self.v2, self.drift_time = v1, v2, drift_time

    @classmethod
    def from_data(cls, data_dir: Path, drift_time: str) -> "TeamHistory":
        return cls(load_team(data_dir / "team_v1.yaml"), load_team(data_dir / "team_v2.yaml"), drift_time)

    def at(self, sim_time: str) -> Team:
        return self.v2 if parse_time(sim_time) >= parse_time(self.drift_time) else self.v1

    def owner_at(self, area: str | None, sim_time: str) -> str | None:
        return self.at(sim_time).owner(area)

    def version_at(self, sim_time: str) -> int:
        return self.at(sim_time).version

    def retired_areas(self, current: Team) -> list[str]:
        """Area names of any earlier version that are not in the current team."""
        names = set(self.v1.areas) | set(self.v2.areas)
        return sorted(names - set(current.areas))
