import asyncio
import json
import logging
from dataclasses import dataclass

from .db import Database, UsageEvent
from .limits import BudgetTracker

log = logging.getLogger("gateway.usage")


@dataclass
class Event:
    key_id: int
    model: str
    input_tokens: int
    output_tokens: int
    cache_read: int
    cache_creation: int
    status: int
    latency_ms: int
    request_id: str | None


class SSEUsageTap:
    """Подслушивает SSE-поток Anthropic и собирает usage, не меняя байты потока."""

    def __init__(self):
        self.buf = b""
        self.input = self.output = self.cache_read = self.cache_creation = 0

    def feed(self, chunk: bytes):
        self.buf += chunk
        *lines, self.buf = self.buf.split(b"\n")
        if len(self.buf) > 1_000_000:
            self.buf = b""
        for line in lines:
            if not line.startswith(b"data:"):
                continue
            try:
                d = json.loads(line[5:])
            except ValueError:
                continue
            t = d.get("type")
            if t == "message_start":
                u = d.get("message", {}).get("usage", {})
                self.input = u.get("input_tokens", 0)
                self.output = u.get("output_tokens", 0)
                self.cache_read = u.get("cache_read_input_tokens", 0) or 0
                self.cache_creation = u.get("cache_creation_input_tokens", 0) or 0
            elif t == "message_delta":
                u = d.get("usage", {})
                self.output = u.get("output_tokens", self.output)
                self.input = u.get("input_tokens", self.input) or self.input

    @property
    def usage(self) -> dict:
        return {
            "input_tokens": self.input,
            "output_tokens": self.output,
            "cache_read_input_tokens": self.cache_read,
            "cache_creation_input_tokens": self.cache_creation,
        }


class UsageRecorder:
    """Пишет события в БД пачками в фоне, чтобы не тормозить ответ клиенту."""

    def __init__(self, db: Database, budget: BudgetTracker, interval: float = 1.0):
        self.db, self.budget, self.interval = db, budget, interval
        self.q: asyncio.Queue[Event] = asyncio.Queue(maxsize=100_000)
        self._pending: list[Event] = []
        self._task: asyncio.Task | None = None

    def start(self):
        self._task = asyncio.create_task(self._run())

    def record(self, ev: Event):
        self.budget.add(ev.key_id, ev.input_tokens + ev.output_tokens)
        try:
            self.q.put_nowait(ev)
        except asyncio.QueueFull:
            log.error("Очередь usage переполнена, событие потеряно")

    async def _run(self):
        try:
            while True:
                self._pending.append(await self.q.get())
                try:
                    while len(self._pending) < 200:
                        self._pending.append(await asyncio.wait_for(self.q.get(), self.interval))
                except asyncio.TimeoutError:
                    pass
                await self._flush()
        except asyncio.CancelledError:
            pass

    async def _flush(self):
        batch, self._pending = self._pending, []
        if not batch:
            return
        try:
            async with self.db.session() as s:
                s.add_all(
                    UsageEvent(
                        key_id=e.key_id, model=e.model, input_tokens=e.input_tokens,
                        output_tokens=e.output_tokens, cache_read_tokens=e.cache_read,
                        cache_creation_tokens=e.cache_creation, status=e.status,
                        latency_ms=e.latency_ms, request_id=e.request_id,
                    )
                    for e in batch
                )
                await s.commit()
        except Exception:
            log.exception("Не удалось записать %d событий usage", len(batch))

    async def stop(self):
        if self._task:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
        while not self.q.empty():
            self._pending.append(self.q.get_nowait())
        await self._flush()
