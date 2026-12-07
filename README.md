# Earthdata post-ingest interface

> **Status:** design proposal with an illustrative sketch. The code and Terraform in this repository show how the design could look; they are not production-ready.

## 1. Introduction and scope

Multiple services' configuration needs to be updated whenever a granule of a collection changes:

- new granule
- updated granule
- deleted granule

Examples of such services: Cloud Optimized Dataset, DMR++, EGIS, Worldview...

We want to use the standard [Cloud Notification Mechanism (CNM)](https://www.earthdata.nasa.gov/about/esdis/esco/standards-practices/cnm) so that these services are clients which subscribe to these messages and react to the updates.

Each of these services may maintain multiple queues (SQS) with different configurations, depending on the priorities associated with the received messages.

**In scope:** a reusable framework (a Python library with an observer interface, and a Terraform module) that lets a new service subscribe to granule notifications with minimal effort.
**Out of scope (for now):** what each service does with an event, and producing the notifications (see open questions).

## 2. The concepts

Three words get mixed up. They are different layers:

| Concept | What it is | In our design |
|---|---|---|
| **Notification** | A fact: "granule X of collection C was created/updated/deleted". Published once, by the ingest side. | A CNM message published to an **SNS topic** |
| **Queue** | A durable per-subscriber mailbox. Decouples *when* a service reads from *when* the fact is published; gives retries and a dead-letter queue (DLQ). | One or more **SQS queues per service**, subscribed to the topic |
| **Observer** | Code in a service that reacts to a notification. | A class implementing `GranuleObserver` |

Observer is a *code-level* pattern. SNS/SQS is the *transport* that makes the pattern work across independent services. The library's job is to hide the transport so a service author writes only the observer.

```
 ingest ──publish──▶ SNS topic ──filter policy──▶ SQS cod-high     ─┐
 (CNM msg +          (fan-out)  │                  SQS cod-normal  ─┼─▶ Worker ─▶ CloudOptimizedDatasetObserver
  attributes:                   ├──────────────▶  SQS egis-normal   ─┼─▶ Worker ─▶ EgisObserver
  collection,                   └──────────────▶  SQS worldview-... ─┘
  event_type, priority)                           (each with a DLQ)
```

- **Publisher knows nothing about services.** Adding a service = adding a subscription; the publisher is untouched.
- **Each service has its own queue(s)**, so a slow or broken service never blocks another.
- **Priority = separate queues**, selected by SNS filter policy on the `priority` attribute. SQS has no native priority, so the worker polls high-priority queues first.

## 3. What the framework needs in order to work

**Contract (must be agreed once, shared by all services)**
1. SNS message attributes: `collection`, `event_type` (`created|updated|deleted`), `priority` (`high|normal|low`).
2. Message body: a CNM message (`collection`, `identifier`, `product.files[]`, ...).
3. Delivery semantics: **at-least-once, no ordering guarantee** → observers must be idempotent.

**Infrastructure per service (IaC, e.g. Terraform module `granule-subscriber`)**
- N SQS queues (one per priority) + a DLQ each (`maxReceiveCount` ~3–5)
- SNS subscription per queue with a filter policy (collections, priority)
- IAM: queue policy allowing the topic to send; the service role may receive/delete
- Visibility timeout > the observer's worst-case processing time

**Library (this repo, `src/granule_events`)**
- `GranuleEvent`: transport-independent event (built from CNM)
- `GranuleObserver`: the interface to implement
- `Worker`: polling, priority order, ack-on-success, leave-for-retry on failure
- `QueueClient` protocol: SQS implementation + in-memory fake for tests

**Service author writes**: one observer class + a 5-line `main` that wires queues to a worker (see `examples/cloud_optimized_dataset_service.py`), and deploys the Terraform module.

## 4. Adding a new service

1. Subclass `GranuleObserver`; set `name`, optionally `collections`; implement the three `on_granule_*` methods (idempotently).
2. Instantiate the Terraform module with the service name, collections and priorities wanted.
3. Run `Worker(observer, queues).run_forever()` (ECS/EKS, or adapt to Lambda: an SQS-triggered Lambda calls `observer.handle(event)` directly).
4. Test with the fake queue — no AWS needed.

No change to the publisher, the library, or other services.

## 5. Error handling

| Raised by observer | Result |
|---|---|
| nothing | message deleted |
| any exception | not deleted → redelivered after visibility timeout → DLQ after `maxReceiveCount` |
| malformed message | same path, ends in DLQ; alarm on DLQ depth |

`RetryableError` / `PermanentError` exist as vocabulary; currently both end up the same (retry then DLQ). A future refinement is to delete or change visibility immediately for `PermanentError`.

## 6. Repository layout (illustrative)

```
src/granule_events/                    Python library: events, observer interface, worker
examples/cloud_optimized_dataset_service.py   a client service (observer + wiring)
terraform/modules/granule-subscriber/  per service: queues, DLQs, SNS subscriptions, IAM policy, DLQ alarm
terraform/examples/cloud_optimized_dataset/   module usage
tests/                                 worker tests using an in-memory queue (no AWS)
```

Run the tests with `pip install -e '.[dev]' && pytest`.

## 7. Open questions and assumptions (please check)

- **CNM has no update/delete verb** as far as I know (CNM-S is a submission, CNM-R a response). I assumed `event_type` is carried as an SNS attribute (fallback: a CNM `operation` field). If your ingest already signals deletions some other way, `_event_type()` in `worker.py` is the one place to adapt. Please verify against the CNM spec version you use.
- **Who publishes?** I assumed one component (ingest or a post-ingest step) publishes to one topic. If CNM messages already flow elsewhere, this may become an SNS subscriber/bridge instead.
- **Ordering**: an `updated` can overtake a `created`, and a `deleted` an `updated`. If a service cares, use the granule version/`submissionTime` in the observer to ignore stale events (or SQS FIFO queues keyed by granule ID, at a throughput cost).
- **Priority starvation**: strict priority can starve `low`. Acceptable?
- **Observer vs. Lambda**: the long-running `Worker` is simplest to start with; Lambda event-source mapping removes the polling code but not the observer.
- Not built yet: batching, metrics, `PermanentError` fast path, response (CNM-R) publishing back, the SNS topic and publisher, the worker's compute (ECS/Lambda) and IAM role.
