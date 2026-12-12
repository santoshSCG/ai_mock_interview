"""Step timing for latency work. Logs durations only, never content."""

import logging
import time
from collections.abc import Iterator
from contextlib import contextmanager

logger = logging.getLogger("app.timing")


@contextmanager
def timed(step: str) -> Iterator[None]:
    start = time.perf_counter()
    try:
        yield
    finally:
        logger.info("timing step=%s ms=%d", step, (time.perf_counter() - start) * 1000)
