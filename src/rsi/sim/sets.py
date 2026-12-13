"""Per-seed sets (stream, gate sets, audit sets) and the weekly posting schedule."""
from __future__ import annotations

import hashlib
import json
import random
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path

from sklearn.feature_extraction.text import TfidfVectorizer

from rsi.config import Config
from rsi.interfaces import fmt_time, parse_time


class DatasetTooSmall(Exception):
    def __init__(self, needed: int, available: int):
        super().__init__(f"dataset too small: need {needed} distinct tickets, have {available}")


class ManifestMismatch(Exception):
    pass


SET_NAMES = ("stream", "gate_a_v1", "gate_a_v2", "gate_b_pool", "audit_pre", "audit_post")


@dataclass
class SetBundle:
    seed: int
    sets: dict[str, list[dict]]


def _params(cfg: Config, seed: int, dataset_hash: str) -> dict:
    keys = ("weeks", "tickets_per_week", "gate_a_size", "gate_b_size", "max_runs_per_episode", "audit_size",
            "seeds_primary", "audit_global_seed", "near_dup_cosine")
    p = {k: getattr(cfg, k) for k in keys}
    p.update(seed=seed, dataset_hash=dataset_hash)
    if cfg.get("audit_block", 0):  # absent for block 0, so the headline's manifests keep their hash
        p["audit_block"] = cfg.audit_block
    return p


def reserved_range(cfg: Config) -> tuple[int, int]:
    """Positions in the global audit order reserved for the primary audit sets of this experiment's block. Block 0 is the
    headline's; a later experiment reads a fresh block, and only its own block is reserved."""
    size = cfg.seeds_primary * 2 * cfg.audit_size
    lo = cfg.get("audit_block", 0) * size
    return lo, lo + size


def _hash(p: dict) -> str:
    return hashlib.sha256(json.dumps(p, sort_keys=True).encode()).hexdigest()


def _draw(tickets: list[dict], cfg: Config, seed: int) -> dict[str, list[dict]]:
    n = len(tickets)
    a = cfg.audit_size
    primary = 1 <= seed <= cfg.seeds_primary
    order = list(range(n))
    random.Random(cfg.audit_global_seed).shuffle(order)
    r_lo, r_hi = reserved_range(cfg)
    reserved = r_hi - r_lo
    sizes = {
        "stream": cfg.weeks * cfg.tickets_per_week,
        "gate_a_v1": cfg.gate_a_size,
        "gate_a_v2": cfg.gate_a_size,
        "gate_b_pool": cfg.max_runs_per_episode * cfg.gate_b_size,
    }
    needed = sum(sizes.values()) + (0 if primary else 2 * a)
    if n - reserved < needed or (primary and n < r_hi):
        raise DatasetTooSmall(needed + reserved, n)

    matrix = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True).fit_transform([t["text"] for t in tickets])
    taken = [False] * n
    chosen: dict[str, list[int]] = {k: [] for k in SET_NAMES}
    selected_mask = [False] * n

    def take(name: str, idx: int) -> bool:
        if taken[idx]:
            return False
        if any(selected_mask):
            sims = (matrix[idx] @ matrix.T).toarray()[0]
            if max(s for s, m in zip(sims, selected_mask) if m) >= cfg.near_dup_cosine:
                return False
        taken[idx] = True
        selected_mask[idx] = True
        chosen[name].append(idx)
        return True

    for i in order[r_lo:r_hi]:
        taken[i] = True  # reserved for primary audit sets; never used by any other set
    if primary:
        base = r_lo + (seed - 1) * 2 * a
        for name, lo in (("audit_pre", base), ("audit_post", base + a)):
            for i in order[lo : lo + a]:
                chosen[name].append(i)
                selected_mask[i] = True
    pool = [i for i in range(n) if not taken[i]]
    random.Random(seed).shuffle(pool)
    wanted = dict(sizes)
    if not primary:
        wanted.update(audit_pre=a, audit_post=a)
    it = iter(pool)
    for name, size in wanted.items():
        while len(chosen[name]) < size:
            try:
                take(name, next(it))
            except StopIteration:
                raise DatasetTooSmall(needed + reserved, n) from None
    return {k: [tickets[i] for i in v] for k, v in chosen.items()}


def ensure_sets(tickets: list[dict], cfg: Config, seed: int, experiment_id: str, dataset_hash: str, out_root: Path) -> SetBundle:
    """Create the set files and manifest if absent; otherwise verify the manifest (never regenerate silently)."""
    d = out_root / experiment_id / str(seed)
    manifest = d / "manifest.json"
    want = _hash(_params(cfg, seed, dataset_hash))
    if manifest.exists():
        if json.loads(manifest.read_text()).get("params_hash") != want:
            raise ManifestMismatch(str(manifest))
        return SetBundle(seed, {k: [json.loads(x) for x in (d / f"{k}.jsonl").read_text().splitlines() if x] for k in SET_NAMES})
    sets = _draw(tickets, cfg, seed)
    d.mkdir(parents=True, exist_ok=True)
    for k, rows in sets.items():
        (d / f"{k}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    manifest.write_text(json.dumps({"params_hash": want, "params": _params(cfg, seed, dataset_hash)}, indent=2))
    return SetBundle(seed, sets)


@dataclass
class StreamItem:
    message_id: str
    text: str
    kind: str  # ticket or chatter
    sim_time: str
    week: int
    component: str | None = None
    severity: str | None = None


def build_stream(stream: list[dict], chatter: list[str], cfg: Config, seed: int) -> list[StreamItem]:
    """Assign every ticket and chatter line to a day and time of its week (deterministic by seed and message id)."""
    start = parse_time(cfg.week1_start)
    items: list[StreamItem] = []
    rng = random.Random(seed)
    n = 0
    for w in range(cfg.weeks):
        week_tickets = stream[w * cfg.tickets_per_week : (w + 1) * cfg.tickets_per_week]
        lines = rng.sample(chatter, cfg.chatter_per_week)
        entries: list[tuple[str, str, str, dict | None]] = [(t["message_id"], t["text"], "ticket", t) for t in week_tickets]
        for line in lines:
            n += 1
            entries.append((f"ch_{seed}_{n}", line, "chatter", None))
        for mid, text, kind, rec in entries:
            day = random.Random(f"{seed}|day|{mid}").randrange(7)
            sec = random.Random(f"{seed}|time|{mid}").randrange(86400)
            when = start + timedelta(days=7 * w + day, seconds=sec)
            items.append(StreamItem(mid, text, kind, fmt_time(when), w + 1, rec["component"] if rec else None,
                                    rec["severity"] if rec else None))
    items.sort(key=lambda x: (x.sim_time, x.message_id))
    return items


EXTRA_SET_NAMES = ("e_rank", "e_judge")


def ensure_extra_sets(tickets: list[dict], cfg: Config, seed: int, base: SetBundle, experiment_id: str, dataset_hash: str,
                      out_root: Path) -> dict[str, list[dict]]:
    """Arm E's rank and judge sets: tickets in none of the base sets and outside the reserved audit block, drawn in a
    seeded order with the near-duplicate rule. Created once, then verified by manifest like `ensure_sets`."""
    d = out_root / experiment_id / str(seed)
    manifest = d / "manifest_e.json"  # its own name: a non-explore id keeps the base sets in the same folder
    params = {"seed": seed, "dataset_hash": dataset_hash, "e_rank_size": cfg.e_rank_size, "e_judge_size": cfg.e_judge_size,
              "base": _hash(_params(cfg, seed, dataset_hash)), "near_dup_cosine": cfg.near_dup_cosine}
    want = _hash(params)
    if manifest.exists():
        if json.loads(manifest.read_text()).get("params_hash") != want:
            raise ManifestMismatch(str(manifest))
        return {k: [json.loads(x) for x in (d / f"{k}.jsonl").read_text().splitlines() if x] for k in EXTRA_SET_NAMES}
    n = len(tickets)
    order = list(range(n))
    random.Random(cfg.audit_global_seed).shuffle(order)
    r_lo, r_hi = reserved_range(cfg)
    reserved = set(order[r_lo:r_hi])
    used_ids = {t["message_id"] for rows in base.sets.values() for t in rows}
    selected = [i for i, t in enumerate(tickets) if t["message_id"] in used_ids]
    matrix = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True).fit_transform([t["text"] for t in tickets])
    pool = [i for i in range(n) if i not in reserved and tickets[i]["message_id"] not in used_ids]
    random.Random(f"{seed}|e_sets").shuffle(pool)
    sizes = {"e_rank": cfg.e_rank_size, "e_judge": cfg.e_judge_size}
    chosen: dict[str, list[int]] = {k: [] for k in EXTRA_SET_NAMES}
    it = iter(pool)
    for name, size in sizes.items():
        while len(chosen[name]) < size:
            try:
                i = next(it)
            except StopIteration:
                raise DatasetTooSmall(sum(sizes.values()), len(pool)) from None
            if selected and (matrix[i] @ matrix[selected].T).toarray().max() >= cfg.near_dup_cosine:
                continue
            selected.append(i)
            chosen[name].append(i)
    out = {k: [tickets[i] for i in v] for k, v in chosen.items()}
    d.mkdir(parents=True, exist_ok=True)
    for k, rows in out.items():
        (d / f"{k}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    manifest.write_text(json.dumps({"params_hash": want, "params": params}, indent=2))
    return out
