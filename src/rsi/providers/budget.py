"""Call and cost caps. Charged before every real (cache-miss) call."""
from __future__ import annotations

import threading
from collections import defaultdict
from typing import Callable

from rsi.config import Config
from rsi.interfaces import BudgetExceeded


class CallBudget:
    def __init__(self, cap_proposer_per_run: int, episode_cap: Callable[[str], int], cost_cap_usd: float):
        self.cap_proposer_per_run = cap_proposer_per_run
        self.episode_cap = episode_cap
        self.cost_cap_usd = cost_cap_usd
        self.cost = 0.0
        self._episode_calls: dict[str, int] = defaultdict(int)
        self._run_proposer: dict[str, int] = defaultdict(int)
        self._lock = threading.Lock()

    @classmethod
    def from_config(cls, cfg: Config) -> "CallBudget":
        def cap(episode_id: str) -> int:
            arm = episode_id.rsplit("_", 2)[-2] if episode_id.count("_") >= 2 else ""
            return {"C": cfg.cap_calls_arm_c, "E": cfg.get("cap_calls_arm_e", cfg.cap_calls_arm_ab),
                    "H": cfg.get("cap_calls_arm_h", cfg.cap_calls_arm_ab)}.get(arm, cfg.cap_calls_arm_ab)

        return cls(cfg.cap_proposer_per_run, cap, cfg.cost_cap_usd)

    def charge(self, caller: str, episode_id: str, run_id: str | None) -> None:
        with self._lock:
            if self.cost >= self.cost_cap_usd:
                raise BudgetExceeded("cost", self.cost_cap_usd)
            if caller == "proposer" and run_id is not None and self._run_proposer[run_id] + 1 > self.cap_proposer_per_run:
                raise BudgetExceeded("proposer", self.cap_proposer_per_run)
            if self._episode_calls[episode_id] + 1 > self.episode_cap(episode_id):
                raise BudgetExceeded(episode_id, self.episode_cap(episode_id))
            self._episode_calls[episode_id] += 1
            if caller == "proposer" and run_id is not None:
                self._run_proposer[run_id] += 1

    def add_cost(self, usd: float) -> None:
        with self._lock:
            self.cost += usd

    def episode_calls(self, episode_id: str) -> int:
        return self._episode_calls[episode_id]
