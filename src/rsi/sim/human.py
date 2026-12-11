"""The scripted human. Every draw is keyed by (seed, message id, purpose), so every arm sees the same randomness."""
from __future__ import annotations

import random
from dataclasses import dataclass

from rsi.config import Config
from rsi.interfaces import OverrideEvent, Truth, add_days, add_hours
from rsi.ownership.team import TeamHistory


@dataclass(frozen=True)
class PlannedEvent:
    time: str
    event: OverrideEvent


class Human:
    def __init__(self, cfg: Config, history: TeamHistory, seed: int):
        self.cfg, self.history, self.seed = cfg, history, seed

    def _rng(self, message_id: str, purpose: str) -> random.Random:
        return random.Random(f"{self.seed}|{message_id}|{purpose}")

    def u(self, message_id: str, purpose: str) -> float:
        return self._rng(message_id, purpose).random()

    def _people(self, at: str) -> dict:
        return self.history.at(at).people

    def _delay_hours(self, mid: str, purpose: str) -> float:
        c = self.cfg
        return self._rng(mid, purpose).uniform(c.correction_delay_min_hours, c.correction_delay_max_hours)

    def plan_events(self, message_id: str, decision_time: str, wrong: bool, current_area: str | None,
                    current_priority: str | None, truth: Truth, posted_at: str) -> list[PlannedEvent]:
        """Planned overrides for one ticket decision. Event ids are `o_<message_id>_<n>` in plan order."""
        c = self.cfg
        events: list[OverrideEvent] = []
        if truth.is_chatter or truth.area is None:
            return []
        if wrong:
            if self.u(message_id, "correct") >= c.p_correct:
                return []
            t = add_hours(decision_time, self._delay_hours(message_id, "delay"))
            actor = self._pick_actor(message_id, truth, posted_at, t)
            events.append(OverrideEvent(
                message_id=message_id, actor=actor, sim_time=t,
                new_area=truth.area if current_area != truth.area else None,
                new_priority=truth.priority if current_priority != truth.priority else None, reason="bot_wrong"))
            if self.u(message_id, "second") < c.p_second:
                people = [p for p in sorted(self._people(t)) if p != actor]
                second_actor = self._rng(message_id, "second_actor").choice(people)
                days = self._rng(message_id, "second_delay").uniform(c.second_delay_min_days, c.second_delay_max_days)
                events.append(OverrideEvent(message_id=message_id, actor=second_actor, sim_time=add_days(t, days),
                                            new_area=truth.area, new_priority=truth.priority, reason="context_changed"))
        else:
            if self.u(message_id, "reassign") >= c.p_reassign:
                return []
            t = add_hours(decision_time, self._delay_hours(message_id, "delay"))
            team = self.history.at(t)
            true_owner = self.history.owner_at(truth.area, posted_at)
            people = [p for p in sorted(team.people) if p != true_owner and any(a.owner == p for a in team.areas.values())]
            if not people:
                return []
            person = self._rng(message_id, "actor").choice(people)
            targets = sorted(n for n, a in team.areas.items() if a.owner == person and n != truth.area)
            if not targets:
                return []
            target = self._rng(message_id, "target_area").choice(targets)
            reason = "load" if self.u(message_id, "reason") < c.reason_split_load else "person_unavailable"
            if self.u(message_id, "mistag") < c.p_mistag:
                reason = "bot_wrong"
            events.append(OverrideEvent(message_id=message_id, actor=person, sim_time=t, new_area=target, reason=reason))
        return [PlannedEvent(e.sim_time, OverrideEvent(**{**e.__dict__, "override_id": f"o_{message_id}_{i + 1}"}))
                for i, e in enumerate(events)]

    def _pick_actor(self, mid: str, truth: Truth, posted_at: str, at: str) -> str:
        c = self.cfg
        r = self.u(mid, "actor")
        owner = self.history.owner_at(truth.area, posted_at)
        people = self._people(at)
        if r < c.actor_share_owner and owner:
            return owner
        if r < c.actor_share_owner + c.actor_share_rank2plus:
            pool = sorted(p for p, v in people.items() if v.rank >= 2 and p != owner)
            if pool:
                return self._rng(mid, "actor_pick").choice(pool)
        return c.junior_actor

    def plan_confirm(self, override_id: str, message_id: str, override_time: str, setter: str, setter_rank: int) -> PlannedEvent | None:
        """Maybe confirm an unresolved contested override. Returns an event with new_area=None and reason `confirm`."""
        c = self.cfg
        key = f"confirm|{override_id}"
        if self.u(message_id, key) >= c.p_confirm:
            return None
        days = self._rng(message_id, f"confirm_delay|{override_id}").uniform(c.confirm_delay_min_days, c.confirm_delay_max_days)
        t = add_days(override_time, days)
        if setter_rank >= 4:
            confirmer = setter
        else:
            pool = sorted(p for p, v in self._people(t).items() if v.rank > setter_rank)
            if not pool:
                return None
            confirmer = self._rng(message_id, f"confirm_actor|{override_id}").choice(pool)
        return PlannedEvent(t, OverrideEvent(message_id=message_id, actor=confirmer, sim_time=t, reason="confirm",
                                             override_id=override_id))
