import json

from granule_events import (EventType, GranuleObserver, Priority,
                            PrioritizedQueue, QueueMessage, Worker)


class FakeQueue:
    def __init__(self, bodies):
        self.msgs = [QueueMessage(b, str(i)) for i, b in enumerate(bodies)]
        self.deleted = []

    def receive(self, max_messages=10, wait_seconds=0):
        return list(self.msgs)

    def delete(self, msg):
        self.deleted.append(msg.receipt)
        self.msgs.remove(msg)


class Recorder(GranuleObserver):
    name = "rec"

    def __init__(self):
        self.seen = []

    def on_granule_created(self, e): self.seen.append(e)
    def on_granule_updated(self, e): self.seen.append(e)
    def on_granule_deleted(self, e): self.seen.append(e)


def sns(cnm, event_type):
    return json.dumps({
        "Type": "Notification",
        "Message": json.dumps(cnm),
        "MessageAttributes": {"event_type": {"Type": "String", "Value": event_type}},
    })


CNM = {"collection": "C1", "identifier": "g1", "product": {"name": "g1", "files": []}}


def test_dispatch_and_ack():
    q = FakeQueue([sns(CNM, "deleted")])
    obs = Recorder()
    assert Worker(obs, [PrioritizedQueue(Priority.NORMAL, q)]).run_once(0) == 1
    assert obs.seen[0].event_type is EventType.DELETED
    assert q.deleted == ["0"]


def test_failure_is_not_acked():
    class Boom(Recorder):
        def on_granule_created(self, e): raise RuntimeError

    q = FakeQueue([sns(CNM, "created")])
    Worker(Boom(), [PrioritizedQueue(Priority.NORMAL, q)]).run_once(0)
    assert q.deleted == []


def test_high_priority_first():
    hi, lo = FakeQueue([sns(CNM, "created")]), FakeQueue([sns(CNM, "created")])
    Worker(Recorder(), [PrioritizedQueue(Priority.LOW, lo),
                        PrioritizedQueue(Priority.HIGH, hi)]).run_once(0)
    assert hi.deleted and not lo.deleted
