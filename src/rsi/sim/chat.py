"""The simulator's chat adapter: an in-memory queue of inbound messages and a list of replies."""
from __future__ import annotations

from typing import Iterator

from rsi.interfaces import InboundMessage, OverrideEvent


class SimChat:
    def __init__(self) -> None:
        self._inbox: list[InboundMessage] = []
        self._overrides: list[OverrideEvent] = []
        self.replies: list[tuple[str, dict]] = []

    def post(self, msg: InboundMessage) -> None:
        self._inbox.append(msg)

    def post_override(self, ev: OverrideEvent) -> None:
        self._overrides.append(ev)

    def poll(self) -> Iterator[InboundMessage]:
        items, self._inbox = self._inbox, []
        yield from items

    def reply(self, thread_id: str, issue_record: dict) -> None:
        self.replies.append((thread_id, issue_record))

    def poll_overrides(self) -> Iterator[OverrideEvent]:
        items, self._overrides = self._overrides, []
        yield from items
