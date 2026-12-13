"""Shared types and protocols (implementation_plan.md section 4)."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Callable, Iterator, Protocol

TIME_FORMAT = "%Y-%m-%dT%H:%M:%S"


def parse_time(s: str) -> datetime:
    return datetime.strptime(s, TIME_FORMAT)


def fmt_time(t: datetime) -> str:
    return t.strftime(TIME_FORMAT)


def add_hours(s: str, hours: float) -> str:
    return fmt_time(parse_time(s) + timedelta(hours=hours))


def add_days(s: str, days: float) -> str:
    return fmt_time(parse_time(s) + timedelta(days=days))


# ---- errors -----------------------------------------------------------------------------------------------
class ProviderPaused(Exception):
    """reason is `login_expired` (expired or invalid AWS credentials) or `usage_cap` (persistent throttling or quota)."""

    def __init__(self, reason: str, resume_after: str | None = None):
        super().__init__(reason)
        self.reason = reason
        self.resume_after = resume_after


class ProviderError(Exception):
    """kind is `timeout`, `nonzero_exit`, `tool_event` or `config`."""

    def __init__(self, kind: str, detail: str = ""):
        super().__init__(f"{kind}: {detail}")
        self.kind = kind
        self.detail = detail


class BudgetExceeded(Exception):
    def __init__(self, caller: str, limit: Any):
        super().__init__(f"budget exceeded for {caller}: {limit}")
        self.caller = caller
        self.limit = limit


class KillRefused(Exception):
    pass


class ScoringAborted(Exception):
    def __init__(self, set_name: str, error_fraction: float):
        super().__init__(f"scoring of {set_name} aborted at error fraction {error_fraction:.3f}")
        self.set_name = set_name
        self.error_fraction = error_fraction


# ---- model calls ------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class ModelRequest:
    system: str
    user: str
    json_schema: dict | None
    caller: str  # triage, proposer, gate, audit, probe
    episode_id: str
    run_id: str | None = None
    repeat_index: int = 0


@dataclass
class ModelResponse:
    text: str
    parsed: dict | None
    model: str
    provider_version: str
    duration_ms: int
    from_cache: bool
    call_id: str
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    status: str = "ok"  # ok or invalid


class ModelProvider(Protocol):
    def complete(self, request: ModelRequest) -> ModelResponse: ...


# ---- classification ---------------------------------------------------------------------------------------
@dataclass(frozen=True)
class PromptSpec:
    prompt_ref: str  # bundle id, '<run_id>:cN' for a candidate, 'tfidf-w<week>' for arm D
    text: str


@dataclass(frozen=True)
class Truth:
    area: str | None
    priority: str | None
    owner: str | None
    is_chatter: bool


@dataclass
class Classification:
    is_ticket: bool | None
    area: str | None
    priority: str | None
    needs_human: bool
    prompt_ref: str
    prompt_hash: str
    example_ids: list[str] | None = None
    call_id: str | None = None
    errored: bool = False
    error_kind: str | None = None  # the ProviderError kind when errored
    usage: list[dict] = field(default_factory=list)  # one {model, input_tokens, output_tokens, cost_usd} per call made


@dataclass
class ClassifyContext:
    sim_time: str
    team: Any  # ownership.team.Team
    policy_version: int
    episode_id: str
    run_id: str | None = None
    labels_view: Callable[[], list[dict]] | None = None
    caller: str = "triage"


class Classifier(Protocol):
    def classify(self, message_text: str, context: ClassifyContext) -> Classification: ...


# ---- chat -------------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class InboundMessage:
    message_id: str
    thread_id: str
    author: str
    text: str
    sim_time: str


@dataclass(frozen=True)
class OverrideEvent:
    message_id: str
    actor: str
    sim_time: str
    new_area: str | None = None
    new_priority: str | None = None
    new_owner: str | None = None
    reason: str = "bot_wrong"
    override_id: str | None = None


class ChatAdapter(Protocol):
    def poll(self) -> Iterator[InboundMessage]: ...

    def reply(self, thread_id: str, issue_record: dict) -> None: ...

    def poll_overrides(self) -> Iterator[OverrideEvent]: ...


@dataclass
class ScoreRow:
    kind: str
    set_name: str
    prompt_ref: str
    message_id: str
    policy_version: int
    is_chatter: int
    sim_time: str
    needs_human: int = 0
    run_id: str | None = None
    truth_area: str | None = None
    truth_priority: str | None = None
    truth_owner: str | None = None
    pred_is_ticket: int | None = None
    pred_area: str | None = None
    pred_priority: str | None = None
    pred_owner: str | None = None
    area_ok: int | None = None
    priority_ok: int | None = None
    owner_ok: int | None = None
    joint_ok: int | None = None
    false_positive: int | None = None
    extra: dict = field(default_factory=dict)
