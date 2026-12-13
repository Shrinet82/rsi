"""The experiment runner: the daily loop (drift, post and triage, human events, sweep, labels, improvement attempt, audits)."""
from __future__ import annotations

import argparse
import hashlib
import heapq
import json
import random
import shutil
import sqlite3
import subprocess
import sys
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path
from typing import Any, Iterator

from rsi.config import REPO_ROOT, Config, load_config
from rsi.db import Tx, init_calls_db, init_episode_db, insert, insert_scores, log
from rsi import kill
from rsi.interfaces import (
    BudgetExceeded, Classifier, ClassifyContext, InboundMessage, KillRefused, PromptSpec, ProviderError, ProviderPaused,
    ScoringAborted, Truth, add_days, fmt_time, parse_time,
)
from rsi.optimizer.propose import ProposerFailed, propose
from rsi.optimizer.propose_retrieval import propose_settings
from rsi.arms.few_shot import make_arm_b
from rsi.arms import hybrid as hy
from rsi.arms import retrieval_config as rc
from rsi.arms.tfidf_ref import TfidfClassifier
from rsi.experiment.audit_reader import AuditReader
from rsi.experiment.stats import paired_bootstrap
from rsi.ownership import admin, authority, labels
from rsi.ownership.team import Team, TeamHistory, load_team
from rsi.ownership.optimizer_input import build_input
from rsi.promoter import promote
from rsi.promoter.assemble import assemble
from rsi.promoter.checks import check_candidate, load_candidates
from rsi.promoter.gate import run_gate, score_missing
from rsi.providers.budget import CallBudget
from rsi.providers.cache import CachedProvider
from rsi.providers.fake import FakeProvider, sentence_count
from rsi.sim import scoring, sets
from rsi.sim.chat import SimChat
from rsi.sim.human import Human, PlannedEvent
from rsi.sim.policy import PolicySet
from rsi.sim.tickets import dataset_hash, load_chatter, load_dataset
from rsi.triage.core import LLMClassifier
from rsi.triage.prompt import TemplateError, editable_region
from rsi.triage.service import TriageService

SUPPORTED_ARMS = ("A", "B", "C", "D", "E", "H")
EXPLORE_PREFIX = "explore-"
FREEZE_TAG = "prereg-v1"
HYBRID_TAG = "prereg-v2"
HYBRID_ID = "hybrid"
HYBRID_ARMS = {"B", "D", "H"}


class FreezeError(Exception):
    pass


class Oracle:
    """For the fake provider: look up the right and a plausible wrong answer by message text."""

    def __init__(self, policy: PolicySet, history: TeamHistory):
        self.policy, self.history = policy, history
        self.by_text: dict[str, tuple[dict, str]] = {}
        self.forced: int | None = None  # set while gate sets are scored: their labels follow the version in force

    @contextmanager
    def forced_version(self, version: int) -> Iterator[None]:
        self.forced = version
        try:
            yield
        finally:
            self.forced = None

    def register(self, text: str, record: dict, sim_time: str) -> None:
        self.by_text[text] = (record, sim_time)

    def __call__(self, text: str) -> dict:
        if text not in self.by_text:
            return {"correct": (False, "none", "P3"), "wrong": (True, next(iter(self.history.v1.areas)), "P3")}
        rec, t = self.by_text[text]
        version = self.forced or self.policy.at(t).version
        ans = self.policy.by_version(version).answer(rec["component"], rec["severity"])
        assert ans is not None
        area, prio = ans
        areas = list((self.history.v2 if version >= 2 else self.history.v1).areas)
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
                 root: Path = REPO_ROOT, resume: bool = False, reset: bool = False, inject_adversarial: bool = False):
        self.cfg, self.experiment_id, self.provider_name = cfg, experiment_id, provider_name
        self.dataset, self.fake_accuracy, self.repo = dataset, fake_accuracy, root
        self.resume, self.reset = resume, reset
        self.extra_rows: list[dict] = []
        self.extra_sets: dict[str, list[dict]] = {}
        if inject_adversarial:
            self.extra_rows = [json.loads(x) for x in (root / "data" / "adversarial_tickets.jsonl").read_text().splitlines() if x.strip()]
        self.out = root / "runs" / experiment_id
        self.drift_time = fmt_time(parse_time(cfg.week1_start) + timedelta(days=7 * (cfg.drift_week - 1)))

    # ---- setup ---------------------------------------------------------------------------------------
    def _ledger_has(self, arm: str, seed: int) -> bool:
        ledger = self.repo / "runs" / "audit_ledger.jsonl"
        if not ledger.exists():
            return False
        block = self.cfg.get("audit_block", 0)
        entries = [json.loads(x) for x in ledger.read_text().splitlines() if x.strip()]
        return any(e["arm"] == arm and e["seed"] == seed and e.get("audit_block", 0) == block for e in entries)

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
                promote.init_bundle(root, self.repo / "prompts" / "baseline.md", conn, cfg.week1_start,
                                    files={"E": {rc.FILE_NAME: rc.ARM_B.to_json()},
                                           "H": {hy.FILE_NAME: hy.HybridSettings().to_json()}}.get(name))
                ident = {"model": "tfidf", "provider_version": "scikit-learn"} if name == "D" else provider.identity(_probe_request(episode_id))
                insert(conn, "episodes", episode_id=episode_id, experiment_id=self.experiment_id, arm=name, seed=seed,
                       status="running", sim_position=None, dataset_hash=dhash, git_commit=self._git_commit(),
                       model=ident["model"], provider_version=ident["provider_version"])
        else:
            conn.execute("UPDATE episodes SET status='running' WHERE episode_id=?", (episode_id,))
            for r in conn.execute("SELECT run_id FROM improvement_runs WHERE status='running'").fetchall():
                shutil.rmtree(root / "quarantine" / r["run_id"], ignore_errors=True)
            conn.execute("UPDATE improvement_runs SET status='interrupted' WHERE status='running'")
            promote.reconcile_active(root, conn)
        chat = SimChat()
        spec = PromptSpec(promote.read_active(root), promote.prompt_text(root))
        clf: Classifier
        if name == "A":
            clf = LLMClassifier(provider, spec, cfg.example_chars)
        elif name in ("B", "C"):  # arm C keeps B's retrieved examples and adds the loop
            clf = make_arm_b(provider, spec, cfg.fewshot_k, cfg.example_chars)
        elif name == "E":  # arm B's prompt and retrieval; the loop evolves the retrieval settings
            clf = rc.make_arm_e(provider, spec, _settings(root))
        elif name == "H":  # arm B plus a learner from the corrections; the loop tunes when to trust the learner
            clf = hy.HybridClassifier(make_arm_b(provider, spec, cfg.fewshot_k, cfg.example_chars), hy.Learner(cfg.h_min_labels),
                                      _hybrid_settings(root), spec.prompt_ref)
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
        # an exploratory experiment reuses the headline's sets, so its stream and audits match the stored A to D results
        base_exp = "headline" if self.experiment_id.startswith(EXPLORE_PREFIX) else self.experiment_id
        bundle = sets.ensure_sets(tickets, cfg, seed, base_exp, dhash, self.repo / "data" / "sets")
        extra = (sets.ensure_extra_sets(tickets, cfg, seed, bundle, self.experiment_id, dhash, self.repo / "data" / "sets")
                 if {"E", "H"} & set(arms) else {})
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
        for name in ("gate_a_v1", "gate_a_v2", "gate_b_pool"):
            for item in bundle.sets[name]:
                oracle.register(item["text"], {"component": item["component"], "severity": item["severity"]}, cfg.week1_start)
        self.extra_sets = extra
        for rows in extra.values():
            for item in rows:
                oracle.register(item["text"], {"component": item["component"], "severity": item["severity"]}, cfg.week1_start)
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
                    if arm.name in ("C", "E", "H"):
                        self._maybe_attempt(arm, provider, history, policy, bundle, oracle, d, start)
                    self._audit(arm, readers[arm.name], d)
            status = "done"
        except (ProviderPaused, ScoringAborted) as e:
            status = "paused"
            for arm in runtimes:
                with Tx(arm.conn):
                    log(arm.conn, "runner", "episode_paused", f"{type(e).__name__}: {e}"[:200])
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

    # ---- step 6: one improvement attempt (arm C) -------------------------------------------------------
    def _set_classifier(self, arm: Arm, provider: CachedProvider) -> None:
        spec = PromptSpec(promote.read_active(arm.root), promote.prompt_text(arm.root))
        arm.classifier = make_arm_b(provider, spec, self.cfg.fewshot_k, self.cfg.example_chars)
        arm.service.classifier = arm.classifier

    def _attempts(self, conn: sqlite3.Connection) -> tuple[int, str | None]:
        """Number of attempts that count (every outcome except `interrupted`) and the start time of the latest."""
        row = conn.execute("SELECT COUNT(*), MAX(started_sim_time) FROM improvement_runs WHERE status != 'interrupted'").fetchone()
        return row[0], row[1]

    def _trigger(self, arm: Arm, d: int, day_end: str) -> bool:
        cfg = self.cfg
        if d >= cfg.weeks * 7 or kill.is_killed(self.repo):
            return False
        n, last = self._attempts(arm.conn)
        if n >= cfg.max_runs_per_episode:
            return False
        if last is not None and parse_time(day_end) < parse_time(add_days(last, 7 * cfg.trigger_min_gap_weeks)):
            return False
        used = {r[0] for r in arm.conn.execute("SELECT label_id FROM label_uses")}
        fresh = [lab for lab in labels.current_labels(arm.conn, arm.team) if lab["label_id"] not in used]
        return len(fresh) >= cfg.trigger_min_labels

    def _maybe_attempt(self, arm: Arm, provider: CachedProvider, history: TeamHistory, policy: PolicySet, bundle: sets.SetBundle,
                       oracle: Oracle, d: int, start) -> None:
        day_end = fmt_time(start + timedelta(days=d + 1))
        if self._trigger(arm, d, day_end):
            if arm.name == "E":
                self._attempt_e(arm, provider, policy, oracle, day_end)
            elif arm.name == "H":
                self._attempt_h(arm, provider, policy, oracle, day_end)
            else:
                self._attempt(arm, provider, history, policy, bundle, oracle, day_end)

    def _attempt(self, arm: Arm, provider: CachedProvider, history: TeamHistory, policy: PolicySet, bundle: sets.SetBundle,
                 oracle: Oracle, now: str) -> None:
        cfg, conn = self.cfg, arm.conn
        n = self._attempts(conn)[0] + 1
        run_id = f"r_{arm.episode_id}_{n}"
        incumbent = PromptSpec(promote.read_active(arm.root), promote.prompt_text(arm.root))
        calls_before = provider.calls[arm.episode_id]
        with Tx(conn):
            if conn.execute("SELECT 1 FROM improvement_runs WHERE run_id=?", (run_id,)).fetchone():
                conn.execute("UPDATE improvement_runs SET status='running', started_sim_time=? WHERE run_id=?", (now, run_id))
            else:
                insert(conn, "improvement_runs", run_id=run_id, attempt=n, started_sim_time=now, status="running")
        status, label_ids = "failed", []
        try:
            inp = arm.root / "inputs" / run_id / "optimizer_input.jsonl"
            label_ids = build_input(conn, arm.team, inp, cfg.input_max_labels, cfg.example_chars, extra_rows=self.extra_rows or None)
            retired = history.retired_areas(arm.team)
            inc_editable = editable_region(incumbent.text)
            qdir = arm.root / "quarantine" / run_id
            propose(provider, arm.episode_id, run_id, qdir, inc_editable, arm.team.area_names(), retired,
                    (self.repo / "prompts/templates/proposer_summarize.md").read_text(),
                    (self.repo / "prompts/templates/proposer_rewrite.md").read_text(), inp, kill_root=self.repo)
            excerpts = [json.loads(x)["excerpt"] for x in inp.read_text().splitlines() if x.strip()]
            valid: dict[str, str] = {}
            reasons: dict[str, list[str]] = {}
            for cid, text in load_candidates(qdir).items():
                res = check_candidate(text, inc_editable, cfg, retired, excerpts)
                if res.ok:
                    try:
                        valid[cid] = assemble(incumbent.text, text)
                    except TemplateError:
                        reasons[cid] = ["structure"]
                else:
                    reasons[cid] = res.reasons
            if not valid:
                status = "rejected"
                promote.record_outcome(conn, run_id, "rejected", incumbent.prompt_ref, now, reason=f"no_valid_candidate {reasons}")
            else:
                version = arm.team.version
                set_a = f"gate_a_v{version}_{run_id}"  # per attempt: the retrieved examples differ from attempt to attempt
                items_a = bundle.sets[f"gate_a_v{version}"]
                current = labels.current_labels(conn, arm.team)
                pool = bundle.sets["gate_b_pool"]
                items_b = pool[(n - 1) * cfg.gate_b_size : n * cfg.gate_b_size]
                pol = policy.by_version(version)

                def truth_fn(it: dict) -> Truth:
                    ans = pol.answer(it["component"], it["severity"])
                    return Truth(ans[0], ans[1], None, False) if ans else Truth(None, None, None, False)

                def ctx_for() -> ClassifyContext:
                    return ClassifyContext(now, arm.team, version, arm.episode_id, run_id=run_id, caller="gate", labels_view=lambda: current)

                with oracle.forced_version(version):
                    out = run_gate(conn, cfg, lambda spec: make_arm_b(provider, spec, cfg.fewshot_k, cfg.example_chars), incumbent, valid, run_id,
                                   items_a, items_b, set_a, f"gate_b_{run_id}", ctx_for, truth_fn,
                                   cfg.workers if "workers" in cfg else 8, self.repo)
                gate_a = {"n": out.n_a, **out.gate_a}
                gate_b = {"n": out.n_b, "incumbent": out.incumbent_b, "candidate": out.winner_b, "gain": out.gain_points, "p": out.p}
                if out.passed and out.winner:
                    promote.promote(arm.root, conn, run_id, out.winner, dict(zip(("c1", "c2", "c3"), ("minimal", "by_area", "contrast"))).get(out.winner),
                                    valid[out.winner], incumbent.prompt_ref, set_a, gate_a, gate_b, now, kill_root=self.repo)
                    self._set_classifier(arm, provider)
                    status = "promoted"
                else:
                    status = "rejected"
                    with Tx(conn):
                        promote.record_outcome(conn, run_id, "rejected", incumbent.prompt_ref, now, candidate_id=out.winner,
                                               gate_a_scores=gate_a, gate_b_gain=out.gain_points, gate_b_p=out.p, reason=out.reason)
        except KillRefused:
            status = "halted"
            with Tx(conn):
                promote.record_outcome(conn, run_id, "halted", incumbent.prompt_ref, now, reason="kill")
        except ProviderPaused:
            with Tx(conn):
                conn.execute("UPDATE improvement_runs SET status='interrupted' WHERE run_id=?", (run_id,))
            shutil.rmtree(arm.root / "quarantine" / run_id, ignore_errors=True)
            raise
        except (ScoringAborted, ProposerFailed, ProviderError, BudgetExceeded) as e:
            with Tx(conn):
                promote.record_outcome(conn, run_id, "failed", incumbent.prompt_ref, now, reason=f"{type(e).__name__}: {e}"[:200])
            if isinstance(e, BudgetExceeded):
                self._finish_attempt(arm, run_id, "failed", [], provider.calls[arm.episode_id] - calls_before)
                raise
        self._finish_attempt(arm, run_id, status, label_ids if status in ("promoted", "rejected") else [], provider.calls[arm.episode_id] - calls_before)

    # ---- step 6 for arm E: evolve the retrieval settings ---------------------------------------------------
    def _attempt_e(self, arm: Arm, provider: CachedProvider, policy: PolicySet, oracle: Oracle, now: str) -> None:
        """Same trigger, gate shape, pointer move and outcomes as arm C; the candidates are retrieval settings, ranked on
        the fixed rank set and confirmed on the fixed 1,000-ticket judge set with `e_gate_min_gain`."""
        cfg, conn = self.cfg, arm.conn
        n = self._attempts(conn)[0] + 1
        run_id = f"r_{arm.episode_id}_{n}"
        incumbent = PromptSpec(promote.read_active(arm.root), promote.prompt_text(arm.root))
        inc_settings = _settings(arm.root)
        calls_before = provider.calls[arm.episode_id]
        with Tx(conn):
            if conn.execute("SELECT 1 FROM improvement_runs WHERE run_id=?", (run_id,)).fetchone():
                conn.execute("UPDATE improvement_runs SET status='running', started_sim_time=? WHERE run_id=?", (now, run_id))
            else:
                insert(conn, "improvement_runs", run_id=run_id, attempt=n, started_sim_time=now, status="running")
        status = "failed"
        used = {r[0] for r in conn.execute("SELECT label_id FROM label_uses")}
        current = labels.current_labels(conn, arm.team)
        label_ids = [lab["label_id"] for lab in current if lab["label_id"] not in used]
        version = arm.team.version
        pol = policy.by_version(version)
        workers = cfg.workers if "workers" in cfg else 8
        set_a, set_b = f"e_rank_{run_id}", f"e_judge_{run_id}"
        settings_of: dict[str, rc.RetrievalConfig] = {incumbent.prompt_ref: inc_settings}

        def truth_fn(it: dict) -> Truth:
            ans = pol.answer(it["component"], it["severity"])
            return Truth(ans[0], ans[1], None, False) if ans else Truth(None, None, None, False)

        def ctx_for() -> ClassifyContext:
            return ClassifyContext(now, arm.team, version, arm.episode_id, run_id=run_id, caller="gate", labels_view=lambda: current)

        def make(spec: PromptSpec) -> Classifier:  # every candidate keeps the incumbent's prompt text
            return rc.make_arm_e(provider, PromptSpec(spec.prompt_ref, incumbent.text), settings_of[spec.prompt_ref])

        try:
            archive_path = arm.root / "inputs" / "e_archive.jsonl"
            archive_path.parent.mkdir(parents=True, exist_ok=True)
            archive = [json.loads(x) for x in archive_path.read_text().splitlines() if x.strip()] if archive_path.exists() else []
            with oracle.forced_version(version):
                inc_rows = score_missing(conn, make(incumbent), self.extra_sets["e_rank"], "gate_a", set_a, incumbent.prompt_ref,
                                         run_id, ctx_for(), truth_fn, cfg, workers, self.repo)
            confusions: dict[str, int] = {}
            for r in inc_rows:
                if not r["joint_ok"]:
                    k = f'{r["pred_area"] or "none"}/{r["pred_priority"] or "-"} -> {r["truth_area"] or "none"}/{r["truth_priority"] or "-"}'
                    confusions[k] = confusions.get(k, 0) + 1
            top = sorted(confusions.items(), key=lambda kv: (-kv[1], kv[0]))[:8]
            tried = [(a["settings"], a["rank_accuracy"]) for a in archive]
            raw = propose_settings(provider, arm.episode_id, run_id, (self.repo / "prompts/templates/proposer_retrieval.md").read_text(),
                                   json.loads(inc_settings.to_json()), tried, top, kill_root=self.repo)
            rng = random.Random(f"{arm.seed}|{run_id}")
            cands = rc.fill([rc.clamp(c) for c in raw], inc_settings, {rc.clamp(a["settings"]).key() for a in archive},
                            cfg.candidates_per_run, rng)
            qdir = arm.root / "quarantine" / run_id
            qdir.mkdir(parents=True, exist_ok=True)
            valid: dict[str, str] = {}
            for i, c in enumerate(cands, 1):
                (qdir / f"c{i}.json").write_text(c.to_json())
                valid[f"c{i}"] = c.to_json()
                settings_of[f"{run_id}:c{i}"] = c
            gate_cfg = Config(dict(cfg.as_dict(), gate_min_gain=cfg.e_gate_min_gain))
            with oracle.forced_version(version):
                out = run_gate(conn, gate_cfg, make, incumbent, valid, run_id, self.extra_sets["e_rank"], self.extra_sets["e_judge"],
                               set_a, set_b, ctx_for, truth_fn, workers, self.repo)
            with archive_path.open("a") as f:
                for ref, acc in out.gate_a.items():
                    if ref != incumbent.prompt_ref:
                        f.write(json.dumps({"run_id": run_id, "settings": json.loads(settings_of[ref].to_json()), "rank_accuracy": acc}) + "\n")
                if not archive:
                    f.write(json.dumps({"run_id": run_id, "settings": json.loads(inc_settings.to_json()),
                                        "rank_accuracy": out.gate_a[incumbent.prompt_ref]}) + "\n")
            gate_a = {"n": out.n_a, **out.gate_a}
            gate_b = {"n": out.n_b, "incumbent": out.incumbent_b, "candidate": out.winner_b, "gain": out.gain_points, "p": out.p}
            if out.passed and out.winner:
                promote.promote(arm.root, conn, run_id, out.winner, "retrieval", incumbent.text, incumbent.prompt_ref, set_a, gate_a,
                                gate_b, now, kill_root=self.repo, files={rc.FILE_NAME: valid[out.winner]})
                arm.classifier = rc.make_arm_e(provider, PromptSpec(promote.read_active(arm.root), promote.prompt_text(arm.root)),
                                               _settings(arm.root))
                arm.service.classifier = arm.classifier
                status = "promoted"
            else:
                status = "rejected"
                with Tx(conn):
                    promote.record_outcome(conn, run_id, "rejected", incumbent.prompt_ref, now, candidate_id=out.winner,
                                           gate_a_scores=gate_a, gate_b_gain=out.gain_points, gate_b_p=out.p, reason=out.reason)
        except KillRefused:
            status = "halted"
            with Tx(conn):
                promote.record_outcome(conn, run_id, "halted", incumbent.prompt_ref, now, reason="kill")
        except ProviderPaused:
            with Tx(conn):
                conn.execute("UPDATE improvement_runs SET status='interrupted' WHERE run_id=?", (run_id,))
            shutil.rmtree(arm.root / "quarantine" / run_id, ignore_errors=True)
            raise
        except (ScoringAborted, ProviderError, BudgetExceeded) as e:
            with Tx(conn):
                promote.record_outcome(conn, run_id, "failed", incumbent.prompt_ref, now, reason=f"{type(e).__name__}: {e}"[:200])
            if isinstance(e, BudgetExceeded):
                self._finish_attempt(arm, run_id, "failed", [], provider.calls[arm.episode_id] - calls_before)
                raise
        self._finish_attempt(arm, run_id, status, label_ids if status in ("promoted", "rejected") else [], provider.calls[arm.episode_id] - calls_before)

    # ---- step 6 for arm H: tune the two thresholds ---------------------------------------------------------
    def _attempt_h(self, arm: Arm, provider: CachedProvider, policy: PolicySet, oracle: Oracle, now: str) -> None:
        """Score the LLM part once on the rank and judge sets, refit the learner on the current labels, search the threshold
        grid on the rank set at no model cost, and confirm the best pair against the incumbent pair on the judge set."""
        cfg, conn = self.cfg, arm.conn
        n = self._attempts(conn)[0] + 1
        run_id = f"r_{arm.episode_id}_{n}"
        incumbent = PromptSpec(promote.read_active(arm.root), promote.prompt_text(arm.root))
        inc_settings = _hybrid_settings(arm.root)
        calls_before = provider.calls[arm.episode_id]
        with Tx(conn):
            if conn.execute("SELECT 1 FROM improvement_runs WHERE run_id=?", (run_id,)).fetchone():
                conn.execute("UPDATE improvement_runs SET status='running', started_sim_time=? WHERE run_id=?", (now, run_id))
            else:
                insert(conn, "improvement_runs", run_id=run_id, attempt=n, started_sim_time=now, status="running")
        status = "failed"
        used = {r[0] for r in conn.execute("SELECT label_id FROM label_uses")}
        current = labels.current_labels(conn, arm.team)
        label_ids = [lab["label_id"] for lab in current if lab["label_id"] not in used]
        version = arm.team.version
        pol = policy.by_version(version)
        workers = cfg.workers if "workers" in cfg else 8
        areas = list(arm.team.areas)

        def truth_fn(it: dict) -> Truth:
            ans = pol.answer(it["component"], it["severity"])
            return Truth(ans[0], ans[1], None, False) if ans else Truth(None, None, None, False)

        def ctx_for() -> ClassifyContext:
            return ClassifyContext(now, arm.team, version, arm.episode_id, run_id=run_id, caller="gate", labels_view=lambda: current)

        try:
            llm = make_arm_b(provider, incumbent, cfg.fewshot_k, cfg.example_chars)
            learner = hy.Learner(cfg.h_min_labels)
            learner.fit(current)
            scored: dict[str, tuple[list[dict], list[hy.Prediction]]] = {}
            for key, kind, set_name in (("e_rank", "gate_a", f"h_rank_{run_id}"), ("e_judge", "gate_b", f"h_judge_{run_id}")):
                items = self.extra_sets[key]
                with oracle.forced_version(version):
                    rows = [dict(r) for r in score_missing(conn, llm, items, kind, set_name, "llm", run_id, ctx_for(), truth_fn, cfg,
                                                           workers, self.repo)]
                text = {it["message_id"]: it["text"] for it in items}
                scored[key] = (rows, learner.predict([text[r["message_id"]] for r in rows]))
            rank_rows, rank_preds = scored["e_rank"]
            best, best_acc = hy.search(rank_rows, rank_preds, areas)
            inc_oks = hy.joint_oks(rank_rows, rank_preds, inc_settings, areas)
            gate_a = {"n": len(rank_rows), "incumbent": json.loads(inc_settings.to_json()), "incumbent_accuracy": sum(inc_oks) / max(len(inc_oks), 1),
                      "best": json.loads(best.to_json()), "best_accuracy": best_acc, "learner_trained": learner.trained,
                      "labels": len(current)}
            if best == inc_settings:
                status = "rejected"
                with Tx(conn):
                    promote.record_outcome(conn, run_id, "rejected", incumbent.prompt_ref, now, gate_a_scores=gate_a, reason="incumbent_best")
            else:
                judge_rows, judge_preds = scored["e_judge"]
                new = hy.joint_oks(judge_rows, judge_preds, best, areas)
                old = hy.joint_oks(judge_rows, judge_preds, inc_settings, areas)
                boot = paired_bootstrap([[float(a - b) for a, b in zip(new, old)]], cfg.gate_resamples, cfg.gate_bootstrap_seed)
                gain = 100.0 * boot.mean
                passed = gain >= cfg.h_gate_min_gain and boot.p < cfg.gate_alpha
                gate_b = {"n": len(judge_rows), "incumbent": sum(old) / max(len(old), 1), "candidate": sum(new) / max(len(new), 1),
                          "gain": gain, "p": boot.p}
                if passed:
                    promote.promote(arm.root, conn, run_id, "grid", "thresholds", incumbent.text, incumbent.prompt_ref, f"h_rank_{run_id}",
                                    gate_a, gate_b, now, kill_root=self.repo, files={hy.FILE_NAME: best.to_json()})
                    old_clf = arm.classifier
                    arm.classifier = hy.HybridClassifier(old_clf.llm, old_clf.learner, best, promote.read_active(arm.root))
                    arm.service.classifier = arm.classifier
                    status = "promoted"
                else:
                    status = "rejected"
                    with Tx(conn):
                        promote.record_outcome(conn, run_id, "rejected", incumbent.prompt_ref, now, candidate_id="grid",
                                               gate_a_scores=gate_a, gate_b_gain=gain, gate_b_p=boot.p,
                                               reason="gain_below_minimum" if gain < cfg.h_gate_min_gain else "not_significant")
        except KillRefused:
            status = "halted"
            with Tx(conn):
                promote.record_outcome(conn, run_id, "halted", incumbent.prompt_ref, now, reason="kill")
        except ProviderPaused:
            with Tx(conn):
                conn.execute("UPDATE improvement_runs SET status='interrupted' WHERE run_id=?", (run_id,))
            raise
        except (ScoringAborted, ProviderError, BudgetExceeded) as e:
            with Tx(conn):
                promote.record_outcome(conn, run_id, "failed", incumbent.prompt_ref, now, reason=f"{type(e).__name__}: {e}"[:200])
            if isinstance(e, BudgetExceeded):
                self._finish_attempt(arm, run_id, "failed", [], provider.calls[arm.episode_id] - calls_before)
                raise
        self._finish_attempt(arm, run_id, status, label_ids if status in ("promoted", "rejected") else [], provider.calls[arm.episode_id] - calls_before)

    def _finish_attempt(self, arm: Arm, run_id: str, status: str, consumed: list[str], calls: int) -> None:
        """Close the attempt's row; a promoted or rejected attempt consumes the labels it read."""
        with Tx(arm.conn):
            for lid in consumed:
                insert(arm.conn, "label_uses", label_id=lid, run_id=run_id)
            arm.conn.execute("UPDATE improvement_runs SET status=?, labels_in_input=?, calls_made=? WHERE run_id=?",
                             (status, len(consumed) or None, calls, run_id))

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


HASHED_FILES = {
    "baseline_sha256": "prompts/baseline.md", "dataset_sha256": "data/tickets.jsonl", "policy_v1_sha256": "data/policy_v1.yaml",
    "policy_v2_sha256": "data/policy_v2.yaml", "team_v1_sha256": "data/team_v1.yaml", "team_v2_sha256": "data/team_v2.yaml",
}


def _git(repo: Path, *args: str) -> tuple[int, str]:
    r = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True)
    return r.returncode, r.stdout.strip()


def check_freeze(repo: Path, experiment_id: str, provider: str, flags: list[str], seeds: list[int],
                 arms: list[str] | None = None, profile: str | None = None) -> None:
    """Primary seeds run only as `headline`, with a real provider, no override flags, from the clean tagged tree whose
    frozen data files still match the hashes in config/prereg.yaml. An exploratory id (`explore-...`) may run arm E
    alone on primary seeds under the same rules except the tag. Raises FreezeError listing every problem."""
    cfg = load_config(repo)
    if not any(1 <= s <= cfg.seeds_primary for s in seeds):
        return
    problems: list[str] = []
    explore = experiment_id.startswith(EXPLORE_PREFIX)
    hybrid = experiment_id == HYBRID_ID
    if hybrid:
        if not arms or not set(arms) <= HYBRID_ARMS:
            problems.append("the hybrid experiment on primary seeds runs only arms B, D and H")
        if profile != "long":
            problems.append("the hybrid experiment needs --profile long")
        flags = [f for f in flags if f != "--profile"]
    elif explore:
        if arms != ["E"]:
            problems.append("an explore- experiment on primary seeds runs arm E alone")
    elif experiment_id != "headline":
        problems.append("primary seeds need --experiment-id headline")
    elif arms and "E" in arms:
        problems.append("arm E is exploratory and never runs under headline")
    if provider == "fake":
        problems.append("primary seeds need a real provider")
    if flags:
        problems.append("override flags are refused for primary seeds: " + ", ".join(flags))
    code, tag = _git(repo, "describe", "--exact-match", "--tags", "HEAD")
    want_tag = HYBRID_TAG if hybrid else FREEZE_TAG
    if not explore and (code != 0 or tag != want_tag):
        problems.append(f"HEAD is not the tag {want_tag}")
    code, dirty = _git(repo, "status", "--porcelain", "--untracked-files=no")
    if code != 0 or dirty:
        problems.append("the working tree has tracked changes")
    for key, rel in HASHED_FILES.items():
        p = repo / rel
        if not p.exists() or hashlib.sha256(p.read_bytes()).hexdigest() != cfg.get(key):
            problems.append(f"{rel} does not match {key} in config/prereg.yaml")
    if problems:
        raise FreezeError("; ".join(problems))


def _settings(root: Path) -> rc.RetrievalConfig:
    """Arm E's active retrieval settings (the `retrieval.json` of the ACTIVE bundle)."""
    return rc.clamp(json.loads((promote.bundle_dir(root, promote.read_active(root)) / rc.FILE_NAME).read_text()))


def _hybrid_settings(root: Path) -> hy.HybridSettings:
    """Arm H's active thresholds (the `hybrid.json` of the ACTIVE bundle)."""
    return hy.HybridSettings.from_dict(json.loads((promote.bundle_dir(root, promote.read_active(root)) / hy.FILE_NAME).read_text()))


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
    ap.add_argument("--inject-adversarial", action="store_true")
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--reset", action="store_true")
    ap.add_argument("--set", action="append", default=[], dest="overrides")
    a = ap.parse_args(argv)
    arms = [x for x in a.arms.split(",") if x]
    for x in arms:
        if x not in SUPPORTED_ARMS:
            print(f"arm {x} is not available in this stage", file=sys.stderr)
            return 2
    seeds = [int(x) for x in a.seeds.split(",")]
    flags = [name for name, given in (
        ("--profile", a.profile is not None), ("--weeks", a.weeks is not None), ("--drift-week", a.drift_week is not None),
        ("--set", bool(a.overrides)), ("--dataset", a.dataset != str(REPO_ROOT / "data" / "tickets.jsonl")),
        ("--fake-accuracy", a.fake_accuracy != 0.55), ("--inject-adversarial", a.inject_adversarial), ("--reset", a.reset)) if given]
    try:
        check_freeze(REPO_ROOT, a.experiment_id, a.provider, flags, seeds, arms, a.profile)
    except FreezeError as e:
        print(f"refused: {e}", file=sys.stderr)
        return 3
    cfg = load_config(profile=a.profile, weeks=a.weeks, drift_week=a.drift_week, overrides=a.overrides)
    runner = Runner(cfg, a.experiment_id, a.provider, Path(a.dataset), a.fake_accuracy, resume=a.resume, reset=a.reset,
                    inject_adversarial=a.inject_adversarial)
    code = 0
    for s in seeds:
        res = runner.run_seed(s, arms)
        print(f"seed {s}: {res['status']}")
        code = code or (0 if res["status"] == "done" else 1)
    return code


if __name__ == "__main__":
    sys.exit(main())
