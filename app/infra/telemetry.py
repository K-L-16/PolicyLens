"""Opt-in numeric traces. Never serialize graph state, prompts, URLs or exception text."""

import logging
from contextvars import ContextVar
from datetime import UTC, datetime
from functools import lru_cache, wraps
from uuid import uuid4

from langchain_core.callbacks import BaseCallbackHandler
from langsmith import Client, tracing_context
from pydantic import SecretStr

from app.core.config import EnvSettings


class TraceSettings(EnvSettings):
    policylens_tracing: bool = False
    langsmith_api_key: SecretStr | None = None
    langsmith_project: str = "policylens"


settings = TraceSettings()
logger = logging.getLogger(__name__)
current = ContextVar("span", default=None)


@lru_cache(maxsize=1)
def client():
    return Client(
        api_key=settings.langsmith_api_key.get_secret_value(), auto_batch_tracing=True
    )


class Span:
    def __init__(self, name):
        self.name = name
        self.counts = {}
        self.id = uuid4()

    def __enter__(self):
        self.parent = current.get()
        self.start = datetime.now(UTC)
        self.root = self.parent.root if self.parent else self.id
        self.order = (
            (self.parent.order + "." if self.parent else "")
            + self.start.strftime("%Y%m%dT%H%M%S%fZ")
            + str(self.id)
        )
        self.token = current.set(self)
        return self

    def __exit__(self, kind, *_):
        current.reset(self.token)
        if not settings.policylens_tracing or not settings.langsmith_api_key:
            return
        try:
            client().create_run(
                self.name,
                {},
                "chain",
                project_name=settings.langsmith_project,
                id=self.id,
                trace_id=self.root,
                parent_run_id=self.parent.id if self.parent else None,
                dotted_order=self.order,
                start_time=self.start,
                end_time=datetime.now(UTC),
                outputs=self.counts,
                error="operation failed" if kind else None,
            )
        except Exception:
            logger.warning("Trace export unavailable")


class Usage(BaseCallbackHandler):
    run_inline = True

    def on_llm_end(self, response, **kwargs):
        span = current.get()
        if span:
            for group in response.generations:
                for generation in group:
                    usage = (
                        getattr(
                            getattr(generation, "message", None), "usage_metadata", None
                        )
                        or {}
                    )
                    for k in ("input_tokens", "output_tokens"):
                        if type(usage.get(k)) is int:
                            span.counts[k] = span.counts.get(k, 0) + usage[k]


def observed(name):
    def wrap(fn):
        @wraps(fn)
        async def call(*args, **kwargs):
            with Span(name):
                return await fn(*args, **kwargs)

        return call

    return wrap


class TraceMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        # Disable automatic payload tracing even if enabled in the host environment.
        with tracing_context(enabled=False), Span("http") as root:

            async def respond(message):
                if message["type"] == "http.response.start":
                    root.counts["status"] = message["status"]
                    message.setdefault("headers", []).append(
                        (b"x-request-id", str(root.id).encode())
                    )
                await send(message)

            await self.app(scope, receive, respond)
