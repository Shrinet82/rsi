"""The experiment runner. Stage 1: daily loop steps 1 to 5 for arm A (drift, post and triage, human events, sweep, labels)."""
from __future__ import annotations

import argparse
import heapq
import json
import shutil
import sqlite3
import subprocess
import sys
from dataclasses import dataclass, field
from typing import Any
from datetime import timedelta
from pathlib import Path

from rsi.config import REPO_ROOT, Config, load_config
from rsi.db import Tx, init_calls_db, init_episode_db, insert, insert_scores
from rsi.interfaces import (
    BudgetExceeded, Classifier, ScoringAborted, ClassifyContext, InboundMessage, KillRefused, PromptSpec, ProviderError, ProviderPaused,
    Truth, fmt_time, parse_time,
)
from rsi.arms.few_shot import make_arm_b
from rsi.arms.tfidf_ref import TfidfClassifier
from rsi.experiment.audit_reader import AuditReader
from rsi.ownership import admin, authority, labels
from rsi.ownership.team import Team, TeamHistory, load_team
from rsi.promoter import promote
from rsi.providers.budget import CallBudget
from rsi.providers.cache import CachedProvider
from rsi.providers.fake import FakeProvider, sentence_count
from rsi.sim import scoring, sets
from rsi.sim.chat import SimChat
from rsi.sim.human import Human, PlannedEvent
from rsi.sim.policy import PolicySet
from rsi.sim.tickets import dataset_hash, load_chatter, load_dataset
from rsi.triage.core import LLMClassifier
from rsi.triage.service import TriageService

SUPPORTED_ARMS = ("A", "B", "D")


class Oracle:
    """For the fake provider: look up the right and a plausible wrong answer by message text."""

    def __init__(self, policy: PolicySet, history: TeamHistory):
        self.policy, self.history = policy, history
        self.by_text: dict[str, tuple[dict, str]] = {}

    def register(self, text: str, record: dict, sim_time: str) -> None:
        self.by_text[text] = (record, sim_time)

    def __call__(self, text: str) -> dict:
        if text not in self.by_text:
            return {"correct": (False, "none", "P3"), "wrong": (True, next(iter(self.history.v1.areas)), "P3")}
        rec, t = self.by_text[text]
        pol = self.policy.at(t)
        ans = pol.answer(rec["component"], rec["severity"])
        assert ans is not None
        area, prio = ans
        areas = list(self.history.at(t).areas)
        wrong_area = areas[(areas.index(area) + 1) % len(areas)]
        wrong_prio = {"P1": "P2", "P2": "P3", "P3": "P1"}[prio]
        return {"correct": (True, area, prio), "wrong": (True, wrong_area, wrong_prio)}


@dataclass
class Arm:
    name: str
    seed: int
    episode_id: str
    root: Path
    conn: sqlite3.Connection
    chat: SimChat
    service: TriageService
    team: Team
    classifier: Any = None
    labels_today: list = field(default_factory=list)
    heap: list = field(default_factory=list)
    seq: int = 0

    def push(self, pe: PlannedEvent) -> None:
        self.seq += 1
        heapq.heappush(self.heap, (pe.time, self.seq, pe))


class Runner:
    def __init__(self, cfg: Config, experiment_id: str, provider_name: str, dataset: Path, fake_accuracy: float = 0.55,
                 root: Path = REPO_ROOT, resume: bool = False, reset: bool = False):
        self.cfg, self.experiment_id, self.provider_name = cfg, experiment_id, provider_name
        self.dataset, self.fake_accuracy, self.repo = dataset, fake_accuracy, root
        self.resume, self.reset = resume, reset
        self.out = root / "runs" / experiment_id
        self.drift_time = fmt_time(parse_time(cfg.week1_start) + timedelta(days=7 * (cfg.drift_week - 1)))

    # ---- setup ---------------------------------------------------------------------------------------
    def _ledger_has(self, arm: str, seed: int) -> bool:
        ledger = self.repo / "runs" / "audit_ledger.jsonl"
        if not ledger.exists():
            return False
        return any(json.loads(x)["arm"] == arm and json.loads(x)["seed"] == seed for x in ledger.read_text().splitlines() if x.strip())

    def _git_commit(self) -> str | None:
        try:
            return subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.repo, capture_output=True, text=True, check=True).stdout.strip()
        except (subprocess.CalledProcessError, FileNotFoundError):
            return None

    def _make_arm(self, name: str, seed: int, provider, history: TeamHistory, dhash: str) -> Arm:
        cfg = self.cfg
        episode_id = f"{self.experiment_id}_{name}_{seed}"
        root = self.out / f"{name}_{seed}"
        if root.exists() and self.reset:
            if 1 <= seed <= cfg.seeds_primary and self._ledger_has(name, seed):
                raise PermissionError(f"{root} has a completed audit read in the ledger and cannot be reset")
            shutil.rmtree(root)
        fresh = not root.exists()
        if not fresh and not self.resume:
            raise FileExistsError(f"{root} exists; use --resume or --reset")
        root.mkdir(parents=True, exist_ok=True)
        (root / "quarantine").mkdir(exist_ok=True)
        conn = init_episode_db(root / "rsi.db")
        if fresh:
            with Tx(conn):
                admin.init_team(root, self.repo / "data" / "team_v1.yaml", conn, cfg.admin_actor, cfg.week1_start)
                promote.init_bundle(root, self.repo / "prompts" / "baseline.md", conn, cfg.week1_start)
                ident = {"model": "tfidf", "provider_version": "scikit-learn"} if name == "D" else provider.identity(_probe_request(episode_id))
                insert(conn, "episodes", episode_id=episode_id, experiment_id=self.experiment_id, arm=name, seed=seed,
                       status="running", sim_position=None, dataset_hash=dhash, git_commit=self._git_commit(),
                       model=ident["model"], provider_version=ident["provider_version"])
        else:
            conn.execute("UPDATE episodes SET status='running' WHERE episode_id=?", (episode_id,))
        chat = SimChat()
        spec = PromptSpec(promote.read_active(root), promote.prompt_text(root))
        clf: Classifier
        if name == "A":
            clf = LLMClassifier(provider, spec, cfg.example_chars)
        elif name == "B":
            clf = make_arm_b(provider, spec, cfg.fewshot_k, cfg.example_chars)
        else:
            clf = TfidfClassifier(cfg.week1_start, cfg.tfidf_min_labels)
        service = TriageService(conn, clf, chat, cfg.workers if "workers" in cfg else 8)
        arm = Arm(name, seed, episode_id, root, conn, chat, service, load_team(root / "team.yaml"))
        arm.classifier = clf
        return arm

    # ---- one seed ------------------------------------------------------------------------------------
    def run_seed(self, seed: int, arms: list[str]) -> dict:
        cfg = self.cfg
        tickets = load_dataset(self.dataset)
        dhash = dataset_hash(self.dataset)
        bundle = sets.ensure_sets(tickets, cfg, seed, self.experiment_id, dhash, self.repo / "data" / "sets")
        stream = sets.build_stream(bundle.sets["stream"], load_chatter(self.repo / "data" / "chatter.txt"), cfg, seed)
        history = TeamHistory.from_data(self.repo / "data", self.drift_time)
        policy = PolicySet.from_data(self.repo / "data", self.drift_time)
        oracle = Oracle(policy, history)
        for it in stream:
            if it.kind == "ticket":
                oracle.register(it.text, {"component": it.component, "severity": it.severity}, it.sim_time)
        baseline_text = (self.repo / "prompts" / "baseline.md").read_text()
        out_dir = self.out
        out_dir.mkdir(parents=True, exist_ok=True)
        calls_conn = init_calls_db(out_dir / f"calls_{seed}.db")
        budget = CallBudget.from_config(cfg)
        raw: Any
        if self.provider_name == "fake":
            raw = FakeProvider(oracle, self.fake_accuracy, seed, cfg.fake_bonus_per_sentence, sentence_count(baseline_text))
        elif self.provider_name == "bedrock":
            from rsi.providers.bedrock import BedrockProvider

            raw = BedrockProvider(cfg)
        else:
            raise ValueError(f"unknown provider {self.provider_name}")
        provider = CachedProvider(raw, calls_conn, budget)  # type: ignore[arg-type]
        human = Human(cfg, history, seed)
        runtimes = [self._make_arm(a, seed, provider, history, dhash) for a in arms]
        ledger = self.repo / "runs" / "audit_ledger.jsonl"
        readers = {a.name: AuditReader(cfg, bundle, policy, ledger, self.experiment_id, a.name, seed) for a in runtimes}
        for item, when in next(iter(readers.values())).oracle_items():
            oracle.register(item["text"], {"component": item["component"], "severity": item["severity"]}, when)
        for arm in runtimes:
            self._rebuild_pending(arm, human, history, policy, stream)
        by_day: dict[int, list] = {}
        start = parse_time(cfg.week1_start)
        for it in stream:
            by_day.setdefault((parse_time(it.sim_time) - start).days, []).append(it)
        total_days = cfg.weeks * 7 + cfg.flush_days
        status = "failed"
        try:
            for d in range(total_days):
                for arm in runtimes:
                    done = arm.conn.execute("SELECT sim_position FROM episodes WHERE episode_id=?", (arm.episode_id,)).fetchone()[0]
                    day_date = fmt_time(start + timedelta(days=d))[:10]
                    if done is None or day_date > done:
                        self._process_day(arm, provider, human, history, policy, d, by_day.get(d, []), start)
                    self._audit(arm, readers[arm.name], d)
            status = "done"
        except (ProviderPaused, ScoringAborted):
            status = "paused"
        except (BudgetExceeded, ProviderError, KillRefused):
            status = "failed"
        finally:
            for arm in runtimes:
                provider.flush_counters(arm.conn, arm.episode_id)
                arm.conn.execute("UPDATE episodes SET status=? WHERE episode_id=?", (status, arm.episode_id))
        return {"seed": seed, "status": status, "arms": {a.name: a.root for a in runtimes}}

    # ---- one day -------------------------------------------------------------------------------------
    def _process_day(self, arm: Arm, provider: CachedProvider, human: Human, history: TeamHistory, policy: PolicySet,
                     d: int, items: list, start) -> None:
        cfg = self.cfg
        day_start = start + timedelta(days=d)
        day_end = fmt_time(day_start + timedelta(days=1))
        day_date = fmt_time(day_start)[:10]
        with Tx(arm.conn) as conn:
            # 1. drift
            if d == (cfg.drift_week - 1) * 7 and arm.team.version == 1:
                admin.replace_team(arm.root, self.repo / "data" / "team_v2.yaml", conn, cfg.admin_actor, fmt_time(day_start))
                arm.team = load_team(arm.root / "team.yaml")
            # 2. post and triage
            msgs = [InboundMessage(i.message_id, i.message_id, "reporter" if i.kind == "ticket" else "colleague", i.text, i.sim_time)
                    for i in sorted(items, key=lambda x: x.sim_time)]
            by_id = {i.message_id: i for i in items}
            team = arm.team

            arm.labels_today = labels.current_labels(conn, team)

            def ctx_for(m: InboundMessage) -> ClassifyContext:
                return ClassifyContext(m.sim_time, team, team.version, arm.episode_id, labels_view=lambda: arm.labels_today)

            for m, cl in arm.service.process_batch(msgs, ctx_for):
                it = by_id[m.message_id]
                if it.kind == "ticket":
                    truth = policy.truth(history, {"component": it.component, "severity": it.severity}, team.version, m.sim_time)
                else:
                    truth = Truth(None, None, None, True)
                ticket = bool(cl.is_ticket) and not cl.needs_human
                pred_owner = team.owner(cl.area) if ticket else None
                insert_scores(conn, [scoring.score_item(truth, cl, "stream", "stream", cl.prompt_ref, m.message_id, team.version,
                                                        m.sim_time, pred_owner=pred_owner)])
                if it.kind == "ticket":
                    area = cl.area if ticket else None
                    prio = cl.priority if ticket else None
                    wrong = not (ticket and area == truth.area and prio == truth.priority)
                    for pe in human.plan_events(m.message_id, m.sim_time, wrong, area, prio, truth, m.sim_time):
                        arm.push(pe)
            # 3. due human events
            while arm.heap and arm.heap[0][0] < day_end:
                _, _, pe = heapq.heappop(arm.heap)
                self._apply_event(arm, pe, human, history)
            # 4 and 5. expiry sweep and labels
            authority.sweep(conn, day_end, cfg.contest_expiry_days)
            labels.derive_labels(conn, history, day_end, cfg.label_settle_hours)
            provider.flush_counters(conn, arm.episode_id)
            conn.execute("UPDATE episodes SET sim_position=? WHERE episode_id=?", (day_date, arm.episode_id))

    def _audit(self, arm: Arm, reader: AuditReader, d: int) -> None:
        """Step 7: read the audit sets scheduled for the end of this day (each in its own transactions)."""
        if not self.cfg.audits_enabled:
            return
        current = labels.current_labels(arm.conn, arm.team)
        workers = self.cfg.workers if "workers" in self.cfg else 8

        def context_for(end: str) -> ClassifyContext:
            return ClassifyContext(end, arm.team, arm.team.version, arm.episode_id, caller="audit", labels_view=lambda: current)

        reader.run_due(arm.conn, d, arm.classifier, context_for, workers)

    def _apply_event(self, arm: Arm, pe: PlannedEvent, human: Human, history: TeamHistory) -> None:
        cfg, conn, ev = self.cfg, arm.conn, pe.event
        team = history.at(ev.sim_time)
        assert ev.override_id is not None
        if ev.reason == "confirm":
            authority.resolve(conn, ev.override_id, ev.actor, "applied", ev.sim_time, team)
            return
        outcome = authority.submit_override(conn, ev, team, cfg.peer_change_window_hours, cfg.peer_change_limit)
        if outcome == "contested":
            cur = conn.execute("SELECT set_by_actor, set_by_rank FROM assignments WHERE message_id=?", (ev.message_id,)).fetchone()
            conf = human.plan_confirm(ev.override_id, ev.message_id, ev.sim_time, cur["set_by_actor"], cur["set_by_rank"])
            if conf is not None:
                arm.push(conf)

    # ---- resume --------------------------------------------------------------------------------------
    def _rebuild_pending(self, arm: Arm, human: Human, history: TeamHistory, policy: PolicySet, stream: list) -> None:
        """After a restart, re-plan events deterministically and drop those already stored."""
        recs = {i.message_id: i for i in stream if i.kind == "ticket"}
        existing = {r[0] for r in arm.conn.execute("SELECT override_id FROM overrides")}
        for d in arm.conn.execute("SELECT * FROM decisions"):
            it = recs.get(d["message_id"])
            if it is None:
                continue
            truth = policy.truth(history, {"component": it.component, "severity": it.severity}, d["policy_version"], d["sim_time"])
            ticket = bool(d["is_ticket"]) and not d["needs_human"]
            wrong = not (ticket and d["area"] == truth.area and d["priority"] == truth.priority)
            for pe in human.plan_events(d["message_id"], d["sim_time"], wrong, d["area"], d["priority"], truth, d["sim_time"]):
                if pe.event.override_id not in existing:
                    arm.push(pe)
        for o in arm.conn.execute("SELECT * FROM overrides o WHERE outcome='contested' AND NOT EXISTS "
                                  "(SELECT 1 FROM override_resolutions r WHERE r.override_id=o.override_id)"):
            conf = human.plan_confirm(o["override_id"], o["message_id"], o["sim_time"], o["set_by_actor_at_time"], o["set_by_rank_at_time"])
            if conf is not None:
                arm.push(conf)


def _probe_request(episode_id: str):
    from rsi.interfaces import ModelRequest

    return ModelRequest(system="", user="", json_schema=None, caller="triage", episode_id=episode_id)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="rsi.sim.runner")
    ap.add_argument("--experiment-id", default="dev")
    ap.add_argument("--arms", default="A")
    ap.add_argument("--seeds", default="101")
    ap.add_argument("--provider", default="fake", choices=["fake", "bedrock"])
    ap.add_argument("--weeks", type=int)
    ap.add_argument("--drift-week", type=int)
    ap.add_argument("--profile")
    ap.add_argument("--dataset", default=str(REPO_ROOT / "data" / "tickets.jsonl"))
    ap.add_argument("--fake-accuracy", type=float, default=0.55)
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--reset", action="store_true")
    ap.add_argument("--set", action="append", default=[], dest="overrides")
    a = ap.parse_args(argv)
    arms = [x for x in a.arms.split(",") if x]
    for x in arms:
        if x not in SUPPORTED_ARMS:
            print(f"arm {x} is not available in this stage", file=sys.stderr)
            return 2
    cfg = load_config(profile=a.profile, weeks=a.weeks, drift_week=a.drift_week, overrides=a.overrides)
    runner = Runner(cfg, a.experiment_id, a.provider, Path(a.dataset), a.fake_accuracy, resume=a.resume, reset=a.reset)
    code = 0
    for s in [int(x) for x in a.seeds.split(",")]:
        res = runner.run_seed(s, arms)
        print(f"seed {s}: {res['status']}")
        code = code or (0 if res["status"] == "done" else 1)
    return code


if __name__ == "__main__":
    sys.exit(main())
