"""Triage service: classify messages (in a worker pool), then store messages, decisions and assignments in order."""
from __future__ import annotations

import concurrent.futures as cf
import json
import sqlite3
from typing import Callable

from rsi.db import insert
from rsi.interfaces import ChatAdapter, Classification, Classifier, ClassifyContext, InboundMessage


class TriageService:
    def __init__(self, conn: sqlite3.Connection, classifier: Classifier, chat: ChatAdapter | None = None, workers: int = 8):
        self.conn, self.classifier, self.chat, self.workers = conn, classifier, chat, workers

    def process_batch(self, msgs: list[InboundMessage], ctx_for: Callable[[InboundMessage], ClassifyContext]) -> list[tuple[InboundMessage, Classification]]:
        """Classify new messages concurrently, store results in message order. Duplicate message ids are skipped."""
        seen = {r[0] for r in self.conn.execute("SELECT message_id FROM messages")}
        fresh = [m for m in msgs if m.message_id not in seen]
        uniq: dict[str, InboundMessage] = {}
        for m in fresh:
            uniq.setdefault(m.message_id, m)
        fresh = list(uniq.values())
        with cf.ThreadPoolExecutor(self.workers) as ex:
            results = list(ex.map(lambda m: self.classifier.classify(m.text, ctx_for(m)), fresh))
        out = []
        for m, cl in zip(fresh, results):
            self._store(m, cl, ctx_for(m))
            out.append((m, cl))
        return out

    def _store(self, m: InboundMessage, cl: Classification, ctx: ClassifyContext) -> None:
        ticket = bool(cl.is_ticket) and not cl.needs_human
        area = cl.area if ticket else None
        priority = cl.priority if ticket else None
        owner = ctx.team.owner(area) if ticket else None
        insert(self.conn, "messages", message_id=m.message_id, thread_id=m.thread_id, author=m.author, text=m.text, posted_at=m.sim_time)
        insert(self.conn, "decisions", decision_id=f"d_{m.message_id}", message_id=m.message_id, sim_time=m.sim_time,
               prompt_ref=cl.prompt_ref, prompt_hash=cl.prompt_hash, policy_version=ctx.policy_version,
               is_ticket=None if cl.is_ticket is None else int(cl.is_ticket), area=area, priority=priority, owner=owner,
               needs_human=int(cl.needs_human), example_ids=None if cl.example_ids is None else json.dumps(cl.example_ids), call_id=cl.call_id)
        insert(self.conn, "assignments", message_id=m.message_id, area=area, priority=priority, owner=owner,
               set_by_actor="bot", set_by_rank=0, updated_at=m.sim_time)
        if ticket and self.chat is not None:
            self.chat.reply(m.thread_id, {"decision_id": f"d_{m.message_id}", "area": area, "priority": priority, "owner": owner})
