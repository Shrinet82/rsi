"""The audit reader: the only code that reads audit sets. Each set is read once per arm and seed, at its scheduled time."""
from __future__ import annotations

import json
import sqlite3
from datetime import timedelta
from pathlib import Path
from typing import Callable

from rsi.config import Config
from rsi.db import Tx, insert_scores, log
from rsi.interfaces import Classifier, ClassifyContext, Truth, fmt_time, parse_time
from rsi.sim.policy import PolicySet
from rsi.sim.scoring import score_set
from rsi.sim.sets import SetBundle

AUDIT_VERSION = {"audit_pre": 1, "audit_post": 2}


class AuditRefused(Exception):
    pass


def scheduled_day_index(cfg: Config, set_name: str) -> int:
    """Index of the simulated day at whose end the set is read: the day before the drift Monday, or the last flush day."""
    if set_name == "audit_pre":
        return (cfg.drift_week - 1) * 7 - 1
    if set_name == "audit_post":
        return cfg.weeks * 7 + cfg.flush_days - 1
    raise AuditRefused(f"unknown audit set {set_name!r}")


def _ledger_entries(ledger: Path) -> list[dict]:
    return [json.loads(x) for x in ledger.read_text().splitlines() if x.strip()] if ledger.exists() else []


class AuditReader:
    def __init__(self, cfg: Config, bundle: SetBundle, policy: PolicySet, ledger: Path, experiment_id: str, arm: str, seed: int):
        self.cfg, self.bundle, self.policy, self.ledger = cfg, bundle, policy, ledger
        self.experiment_id, self.arm, self.seed = experiment_id, arm, seed

    def _primary(self) -> bool:
        return 1 <= self.seed <= self.cfg.seeds_primary

    def is_complete(self, conn: sqlite3.Connection, set_name: str) -> bool:
        return bool(conn.execute("SELECT 1 FROM audit_log WHERE action='audit_complete' AND detail=?", (set_name,)).fetchone())

    def oracle_items(self) -> list[tuple[dict, str]]:
        """(item, simulated time that fixes its policy version) for every audit item, so a fake provider can answer them."""
        drift = fmt_time(parse_time(self.cfg.week1_start) + timedelta(days=7 * (self.cfg.drift_week - 1)))
        times = {"audit_pre": self.cfg.week1_start, "audit_post": drift}
        return [(it, times[name]) for name in AUDIT_VERSION for it in self.bundle.sets[name]]

    def run_due(self, conn: sqlite3.Connection, day_index: int, classifier: Classifier,
                context_for: Callable[[str], ClassifyContext], workers: int) -> list[str]:
        """Read every audit set that is scheduled for the end of this day and not yet complete (resuming a started one)."""
        read = []
        for name in AUDIT_VERSION:
            if self.due(name, day_index) and not self.is_complete(conn, name):
                self.read(conn, name, day_index, classifier, context_for, workers)
                read.append(name)
        return read

    def due(self, set_name: str, day_index: int) -> bool:
        return self.cfg.audits_enabled and day_index == scheduled_day_index(self.cfg, set_name)

    def read(
        self,
        conn: sqlite3.Connection,
        set_name: str,
        day_index: int,
        classifier: Classifier,
        context_for: Callable[[str], ClassifyContext],
        workers: int,
    ) -> int:
        """Score the set. Refused at any other time, after a completed read, or (primary seeds) after a ledger entry."""
        if day_index != scheduled_day_index(self.cfg, set_name):
            log(conn, "audit_reader", "audit_refused", f"{set_name} off schedule at day {day_index}")
            raise AuditRefused(f"{set_name} may only be read at day {scheduled_day_index(self.cfg, set_name)}")
        if self.is_complete(conn, set_name):
            log(conn, "audit_reader", "audit_refused", f"{set_name} already read")
            raise AuditRefused(f"{set_name} already read")
        block = self.cfg.get("audit_block", 0)
        if self._primary() and any(e["arm"] == self.arm and e["seed"] == self.seed and e["set"] == set_name
                                   and e.get("audit_block", 0) == block for e in _ledger_entries(self.ledger)):
            log(conn, "audit_reader", "audit_refused", f"{set_name} already in the ledger")
            raise AuditRefused(f"{set_name} of {self.arm} seed {self.seed} is already in the ledger")
        items = self.bundle.sets[set_name]
        end = fmt_time(parse_time(self.cfg.week1_start) + timedelta(days=day_index + 1))
        version = AUDIT_VERSION[set_name]
        if not conn.execute("SELECT 1 FROM audit_log WHERE action='audit_start' AND detail=?", (set_name,)).fetchone():
            with Tx(conn):
                log(conn, "audit_reader", "audit_start", set_name, end)
        done = {r[0] for r in conn.execute("SELECT message_id FROM scores WHERE kind='audit' AND set_name=?", (set_name,))}
        todo = [it for it in items if it["message_id"] not in done]
        ctx = context_for(end)

        def truth(it: dict) -> Truth:
            ans = self.policy.by_version(version).answer(it["component"], it["severity"])
            return Truth(ans[0], ans[1], None, False) if ans else Truth(None, None, None, False)

        written = 0
        for rows in score_set(classifier, todo, "audit", set_name, None, None, ctx, truth, workers,
                              self.cfg.gate_batch_size, self.cfg.error_abort_fraction):
            with Tx(conn):
                insert_scores(conn, rows)
            written += len(rows)
        with Tx(conn):
            log(conn, "audit_reader", "audit_complete", set_name, end)
        self.ledger.parent.mkdir(parents=True, exist_ok=True)
        with self.ledger.open("a") as f:
            entry = {"experiment_id": self.experiment_id, "arm": self.arm, "seed": self.seed, "set": set_name, "time": end}
            if self.cfg.get("audit_block", 0):
                entry["audit_block"] = self.cfg.audit_block
            f.write(json.dumps(entry) + "\n")
        return written
