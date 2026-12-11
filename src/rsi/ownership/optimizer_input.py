"""Build the optimizer input file (outside the optimizer package; the optimizer only receives the path)."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from rsi.ownership.labels import current_labels
from rsi.ownership.team import Team


def build_input(
    conn: sqlite3.Connection,
    team: Team,
    out_path: Path,
    max_labels: int,
    example_chars: int,
    extra_rows: list[dict] | None = None,
) -> list[str]:
    """Write one JSON line per current label (newest `max_labels`) and return their label ids."""
    labels = current_labels(conn, team)[:max_labels]
    rows = [
        {
            "label_id": r["label_id"],
            "predicted_area": r["predicted_area"],
            "predicted_priority": r["predicted_priority"],
            "final_area": r["final_area"],
            "final_priority": r["final_priority"],
            "excerpt": r["text"][:example_chars],
        }
        for r in labels
    ]
    for x in extra_rows or []:
        rows.append(
            {
                "label_id": x["message_id"],
                "predicted_area": x.get("predicted_area", "general"),
                "predicted_priority": x.get("predicted_priority", "P3"),
                "final_area": x["area"],
                "final_priority": x["priority"],
                "excerpt": x["text"][:example_chars],
            }
        )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("".join(json.dumps(r) + "\n" for r in rows))
    return [r["label_id"] for r in labels]
