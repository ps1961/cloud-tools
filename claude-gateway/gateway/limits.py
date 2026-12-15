import datetime as dt
import logging
import time

from sqlalchemy import func, select

from .db import Database, UsageEvent, utcnow

log = logging.getLogger("gateway.limits")


class RateLimiter:
    """Лимит запросов в минуту. Redis, если задан (общий для всех инстансов), иначе память."""

    def __init__(self, redis=None):
        self.redis = redis
        self._mem: dict[tuple[int, int], int] = {}

    async def check(self, key_id: int, limit: int, window: int = 60) -> tuple[bool, int]:
        if limit <= 0:
            return True, 0
        now = time.time()
        bucket = int(now // window)
        retry_after = int(window - now % window) + 1
        if self.redis is not None:
            k = f"gw:rl:{key_id}:{bucket}"
            try:
                n = await self.redis.incr(k)
                if n == 1:
                    await self.redis.expire(k, window * 2)
                return n <= limit, retry_after
            except Exception:
                log.exception("Redis недоступен, лимит считается локально")
        if len(self._mem) > 10_000:
            self._mem = {k: v for k, v in self._mem.items() if k[1] == bucket}
        n = self._mem.get((key_id, bucket), 0) + 1
        self._mem[(key_id, bucket)] = n
        return n <= limit, retry_after


class BudgetTracker:
    """Расход токенов (input+output): с начала месяца и за скользящее окно. Значения кэшируются на секунды."""

    def __init__(self, db: Database, ttl: float = 15.0):
        self.db, self.ttl = db, ttl
        self._cache: dict[tuple[int, str], tuple[float, int]] = {}

    @staticmethod
    def month_start() -> dt.datetime:
        n = dt.datetime.now(dt.timezone.utc)
        return dt.datetime(n.year, n.month, 1)

    async def _sum_since(self, key_id: int, kind: str, since: dt.datetime) -> int:
        hit = self._cache.get((key_id, kind))
        if hit and hit[0] > time.monotonic():
            return hit[1]
        q = select(func.coalesce(func.sum(UsageEvent.input_tokens + UsageEvent.output_tokens), 0)).where(
            UsageEvent.key_id == key_id, UsageEvent.ts >= since
        )
        async with self.db.session() as s:
            v = int((await s.execute(q)).scalar_one())
        self._cache[(key_id, kind)] = (time.monotonic() + self.ttl, v)
        return v

    async def used(self, key_id: int) -> int:
        return await self._sum_since(key_id, "m", self.month_start())

    async def window_used(self, key_id: int, hours: int) -> int:
        return await self._sum_since(key_id, "w", utcnow() - dt.timedelta(hours=hours))

    async def window_retry_after(self, key_id: int, hours: int, limit: int) -> int:
        """Через сколько секунд расход в окне опустится ниже лимита: ждём, пока устареют самые старые запросы."""
        now = utcnow()
        q = (
            select(UsageEvent.ts, UsageEvent.input_tokens + UsageEvent.output_tokens)
            .where(UsageEvent.key_id == key_id, UsageEvent.ts >= now - dt.timedelta(hours=hours))
            .order_by(UsageEvent.ts).limit(20000)
        )
        async with self.db.session() as s:
            rows = (await s.execute(q)).all()
        need = sum(r[1] for r in rows) - limit + 1
        acc = 0
        for ts, tokens in rows:
            acc += tokens
            if acc >= need:
                return max(int((ts + dt.timedelta(hours=hours) - now).total_seconds()) + 1, 1)
        return hours * 3600

    def add(self, key_id: int, tokens: int):
        for kind in ("m", "w"):
            hit = self._cache.get((key_id, kind))
            if hit:
                self._cache[(key_id, kind)] = (hit[0], hit[1] + tokens)
