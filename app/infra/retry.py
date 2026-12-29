"""Bounded retries for idempotent reads. Never wrap writes or authorization."""

import asyncio
import random
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from functools import wraps

import httpx
from openai import APIConnectionError


def transient(exc):
    status = getattr(exc, "status_code", None)
    if status is not None:
        return status in {408, 429, 500, 502, 503, 504}
    return isinstance(
        exc, (TimeoutError, ConnectionError, httpx.TransportError, APIConnectionError)
    )


def delay(exc, attempt):
    headers = (
        getattr(exc, "headers", None)
        or getattr(getattr(exc, "response", None), "headers", {})
        or {}
    )
    value = headers.get("retry-after") or headers.get("Retry-After")
    if value:
        try:
            return max(0, float(value))
        except ValueError:
            try:
                return max(
                    0,
                    (parsedate_to_datetime(value) - datetime.now(UTC)).total_seconds(),
                )
            except TypeError, ValueError, OverflowError:
                pass
    return random.uniform(0.1, 0.3) * (2**attempt)


def read_retry(seconds, attempts=2):
    def wrap(fn):
        @wraps(fn)
        async def call(*args, **kwargs):
            async with asyncio.timeout(seconds):
                for attempt in range(attempts):
                    try:
                        async with asyncio.timeout(seconds / attempts * 0.92):
                            return await fn(*args, **kwargs)
                    except Exception as exc:
                        if not transient(exc) or attempt + 1 == attempts:
                            raise
                        wait = delay(exc, attempt)
                        if wait > 3:
                            raise
                        await asyncio.sleep(wait)

        return call

    return wrap
