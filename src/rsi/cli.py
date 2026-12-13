"""`rsi`: triage tickets, record corrections, and let the bot improve itself through the gate.

  rsi init                          create a workspace (team.yaml, prompt.md, config.yaml, rsi.db) in ./rsi-workspace
  rsi triage "text" ...             classify messages given as arguments, or one per line on stdin
  rsi triage --jsonl tickets.jsonl  classify {"id": ..., "text": ...} records
  rsi correct ID AREA PRIORITY      record the right answer for a ticket (confirming a right answer counts too)
  rsi improve                       re-tune the learner's trust thresholds; promoted only if the gate passes
  rsi status                        counts, active thresholds and recent attempts
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

from rsi.app import AppError, Workspace, init_workspace

SHOWN = ("ticket_id", "is_ticket", "needs_human", "area", "priority", "owner", "from_learner")


def _items(args: argparse.Namespace) -> list[tuple[str | None, str]]:
    if args.jsonl:
        lines = Path(args.jsonl).read_text().splitlines()
        recs = [json.loads(line) for line in lines if line.strip()]
        return [(str(r["id"]) if r.get("id") is not None else None, str(r["text"])) for r in recs]
    texts = args.text or [line for line in sys.stdin.read().splitlines() if line.strip()]
    return [(None, t) for t in texts]


def main(argv: Sequence[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="rsi", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--workspace", "-w", type=Path, default=Path("rsi-workspace"), help="workspace folder (default ./rsi-workspace)")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init", help="create a workspace")
    t = sub.add_parser("triage", help="classify messages")
    t.add_argument("text", nargs="*", help="messages; read from stdin when none are given")
    t.add_argument("--jsonl", help='file of {"id": ..., "text": ...} records')
    c = sub.add_parser("correct", help="record the right answer for a ticket")
    c.add_argument("ticket_id")
    c.add_argument("area")
    c.add_argument("priority")
    sub.add_parser("improve", help="run the gate on the corrections so far")
    sub.add_parser("status", help="show counts and settings")
    args = p.parse_args(argv)

    try:
        if args.cmd == "init":
            written = init_workspace(args.workspace)
            print(f"workspace ready at {args.workspace} ({len(written)} files written); edit team.yaml, then run `rsi triage`")
            return 0
        ws = Workspace.open(args.workspace)
        if args.cmd == "triage":
            for r in ws.triage(_items(args)):
                print(json.dumps({k: r[k] for k in SHOWN}))
        elif args.cmd == "correct":
            print(json.dumps(ws.correct(args.ticket_id, args.area, args.priority)))
        elif args.cmd == "improve":
            print(json.dumps(ws.improve(), indent=2))
        else:
            print(json.dumps(ws.status(), indent=2))
    except AppError as e:
        print(f"rsi: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
