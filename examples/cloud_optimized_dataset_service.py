"""Example client service: all a new service has to write."""
import logging

from granule_events import (GranuleEvent, GranuleObserver, Priority,
                            PrioritizedQueue, SqsQueue, Worker)


class CloudOptimizedDatasetObserver(GranuleObserver):
    name = "cloud-optimized-dataset"
    collections = frozenset({"MUR-JPL-L4-GLOB-v4.1"})

    def on_granule_created(self, event: GranuleEvent) -> None:
        logging.info("add granule %s to the cloud optimized dataset", event.granule_id)

    def on_granule_updated(self, event: GranuleEvent) -> None:
        logging.info("refresh granule %s in the cloud optimized dataset", event.granule_id)

    def on_granule_deleted(self, event: GranuleEvent) -> None:
        logging.info("remove granule %s from the cloud optimized dataset", event.granule_id)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    Worker(
        CloudOptimizedDatasetObserver(),
        [
            PrioritizedQueue(Priority.HIGH, SqsQueue("https://sqs.../cod-high")),
            PrioritizedQueue(Priority.NORMAL, SqsQueue("https://sqs.../cod-normal")),
        ],
    ).run_forever()
