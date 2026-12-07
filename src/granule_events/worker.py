"""Runs an observer against one or more queues. Owns polling, ack, retry, priority."""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Protocol

from .events import EventType, GranuleEvent, Priority, parse_sqs_body
from .observer import GranuleObserver, PermanentError

log = logging.getLogger(__name__)


@dataclass
class QueueMessage:
    body: str
    receipt: str


class QueueClient(Protocol):
    """Minimal queue abstraction; SqsQueue below implements it, tests use a fake."""

    def receive(self, max_messages: int = 10, wait_seconds: int = 20) -> list[QueueMessage]: ...
    def delete(self, msg: QueueMessage) -> None: ...


class SqsQueue:
    def __init__(self, queue_url: str, client=None):
        import boto3  # imported lazily so the core has no hard AWS dependency

        self.url = queue_url
        self.sqs = client or boto3.client("sqs")

    def receive(self, max_messages: int = 10, wait_seconds: int = 20) -> list[QueueMessage]:
        r = self.sqs.receive_message(
            QueueUrl=self.url,
            MaxNumberOfMessages=max_messages,
            WaitTimeSeconds=wait_seconds,
            MessageAttributeNames=["All"],
        )
        return [QueueMessage(m["Body"], m["ReceiptHandle"]) for m in r.get("Messages", [])]

    def delete(self, msg: QueueMessage) -> None:
        self.sqs.delete_message(QueueUrl=self.url, ReceiptHandle=msg.receipt)


@dataclass
class PrioritizedQueue:
    priority: Priority
    queue: QueueClient


def _event_type(cnm: dict, attrs: dict[str, str]) -> EventType:
    # CNM-S has no native delete/update verb, so we take it from the SNS message
    # attribute "event_type" (preferred) or a CNM extension field. See docs.
    value = attrs.get("event_type") or cnm.get("operation") or "created"
    return EventType(value)


class Worker:
    def __init__(self, observer: GranuleObserver, queues: list[PrioritizedQueue]):
        # Drain higher priorities first on every poll cycle.
        order = list(Priority)
        self.observer = observer
        self.queues = sorted(queues, key=lambda q: order.index(q.priority))

    def process(self, pq: PrioritizedQueue, msg: QueueMessage) -> None:
        """Handle one message. Returning normally acks it; raising leaves it for SQS retry."""
        try:
            cnm, attrs = parse_sqs_body(msg.body)
            event = GranuleEvent.from_cnm(cnm, _event_type(cnm, attrs), pq.priority)
        except (ValueError, KeyError) as exc:
            # Unparseable: retrying is pointless. Let it exhaust maxReceiveCount -> DLQ.
            log.error("malformed message, leaving for DLQ: %s", exc)
            raise PermanentError(str(exc)) from exc
        self.observer.handle(event)
        pq.queue.delete(msg)

    def run_once(self, wait_seconds: int = 20) -> int:
        """One polling pass over all queues; returns number of messages handled OK."""
        done = 0
        for pq in self.queues:
            for msg in pq.queue.receive(wait_seconds=wait_seconds):
                try:
                    self.process(pq, msg)
                    done += 1
                except Exception:  # not deleted -> visibility timeout -> redelivery -> DLQ
                    log.exception("%s failed on message", self.observer.name)
            if done:  # strict priority: only fall through to lower queues when idle
                break
        return done

    def run_forever(self) -> None:
        while True:
            self.run_once()
