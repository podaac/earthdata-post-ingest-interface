"""The interface a client service implements."""
from __future__ import annotations

from abc import ABC, abstractmethod

from .events import EventType, GranuleEvent


class RetryableError(Exception):
    """Raise from an observer for transient failures: the message is retried, then dead-lettered."""


class PermanentError(Exception):
    """Raise for failures that retrying cannot fix: the message goes straight to the DLQ."""


class GranuleObserver(ABC):
    """Implement this in each service (Cloud Optimized Dataset, DMR++, EGIS, Worldview...).

    Handlers MUST be idempotent: delivery is at-least-once, so the same event
    can arrive twice and (with several queues) out of order.
    """

    #: Unique service name. Used for queue naming and logging.
    name: str

    #: Collections this observer cares about; None means all.
    collections: frozenset[str] | None = None

    def accepts(self, event: GranuleEvent) -> bool:
        """Cheap filter applied before dispatch. Override for custom rules."""
        return self.collections is None or event.collection in self.collections

    @abstractmethod
    def on_granule_created(self, event: GranuleEvent) -> None: ...

    @abstractmethod
    def on_granule_updated(self, event: GranuleEvent) -> None: ...

    @abstractmethod
    def on_granule_deleted(self, event: GranuleEvent) -> None: ...

    def handle(self, event: GranuleEvent) -> None:
        """Dispatch to the right callback. Normally not overridden."""
        if not self.accepts(event):
            return
        {
            EventType.CREATED: self.on_granule_created,
            EventType.UPDATED: self.on_granule_updated,
            EventType.DELETED: self.on_granule_deleted,
        }[event.event_type](event)
