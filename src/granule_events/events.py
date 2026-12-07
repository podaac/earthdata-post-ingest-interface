"""Transport-independent event model, built from a CNM message."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class EventType(str, Enum):
    CREATED = "created"
    UPDATED = "updated"
    DELETED = "deleted"


class Priority(str, Enum):
    HIGH = "high"
    NORMAL = "normal"
    LOW = "low"


@dataclass(frozen=True)
class GranuleFile:
    name: str
    uri: str
    type: str | None = None
    checksum: str | None = None
    size: int | None = None


@dataclass(frozen=True)
class GranuleEvent:
    """What an observer receives. Observers never see SQS/SNS/CNM details."""

    event_type: EventType
    collection: str
    granule_id: str
    version: str | None
    provider: str | None
    files: tuple[GranuleFile, ...] = ()
    priority: Priority = Priority.NORMAL
    raw: dict[str, Any] = field(default_factory=dict, compare=False)

    @classmethod
    def from_cnm(
        cls,
        cnm: dict[str, Any],
        event_type: EventType,
        priority: Priority = Priority.NORMAL,
    ) -> "GranuleEvent":
        product = cnm.get("product", {})
        files = tuple(
            GranuleFile(
                name=f["name"],
                uri=f.get("uri", ""),
                type=f.get("type"),
                checksum=f.get("checksum"),
                size=f.get("size"),
            )
            for f in product.get("files", [])
        )
        return cls(
            event_type=event_type,
            collection=cnm["collection"],
            granule_id=cnm.get("identifier") or product["name"],
            version=cnm.get("product", {}).get("dataVersion") or cnm.get("version"),
            provider=cnm.get("provider"),
            files=files,
            priority=priority,
            raw=cnm,
        )


def parse_sqs_body(body: str) -> tuple[dict[str, Any], dict[str, str]]:
    """Return (cnm_message, message_attributes) from an SQS body.

    Handles SNS->SQS envelopes (raw_message_delivery disabled) and raw bodies.
    """
    outer = json.loads(body)
    if outer.get("Type") == "Notification" and "Message" in outer:
        attrs = {
            k: v.get("Value")
            for k, v in (outer.get("MessageAttributes") or {}).items()
        }
        return json.loads(outer["Message"]), attrs
    return outer, {}
