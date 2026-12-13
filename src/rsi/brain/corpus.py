"""The corpus the server pushes: areas and reviewed tickets, with retrieval and the learner built once per version."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from rsi.arms import hybrid as hy
from rsi.arms.few_shot import Retriever
from rsi.ownership.team import Area, Team

PRIORITIES = ("P1", "P2", "P3")
ROW_KEYS = ("ticket_id", "text", "area_id", "priority", "llm_area_id", "llm_priority", "first_at", "judged_in")


class CorpusError(ValueError):
    pass


@dataclass
class Corpus:
    db_id: str
    version: int
    area_names: dict[int, str]  # id -> current name, active areas only
    team: Team
    rows: list[dict]
    labels: list[dict] = field(default_factory=list)  # rows in the classifiers' label shape
    retriever: Retriever | None = None
    learner: hy.Learner | None = None

    @classmethod
    def from_request(cls, body: dict[str, Any], k: int, min_labels: int) -> "Corpus":
        try:
            areas = {int(a["id"]): (str(a["name"]), str(a.get("description", ""))) for a in body["areas"]}
            rows = [{key: r.get(key) for key in ROW_KEYS} for r in body["rows"]]
            db_id, version = str(body["db_id"]), int(body["corpus_version"])
        except (KeyError, TypeError, ValueError) as e:
            raise CorpusError(f"malformed corpus: {e}") from None
        if not areas:
            raise CorpusError("the corpus has no areas")
        for r in rows:
            if r["area_id"] not in areas or r["priority"] not in PRIORITIES or not isinstance(r["text"], str):
                raise CorpusError(f"row for ticket {r['ticket_id']} has an unknown area, a bad priority or no text")
        team = Team(version=version, areas={n: Area(owner="", description=d) for n, d in areas.values()}, people={},
                    priorities=PRIORITIES)
        c = cls(db_id, version, {i: n for i, (n, _) in areas.items()}, team, rows)
        # label ids are unique per corpus version, and the objects are new per version, so no stale cache survives
        c.labels = [{"label_id": f"t{r['ticket_id']}", "text": r["text"], "final_area": areas[r["area_id"]][0],
                     "final_priority": r["priority"]} for r in rows]
        c.retriever = Retriever(k)
        c.learner = hy.Learner(min_labels)
        c.learner.fit(c.labels)
        return c

    def area_id(self, name: str | None) -> int | None:
        if name is None:
            return None
        return next((i for i, n in self.area_names.items() if n == name), None)
