"""Периодическая очистка растущих таблиц.

portal_slots нужны для скользящих окон подписки (5 часов и 7 суток),
usage_events — для месячного бюджета и статистики за 30 дней.
Без очистки обе таблицы растут на строку за каждый запрос.
"""
import asyncio
import datetime as dt
import logging

from sqlalchemy import delete

from .db import Database, UsageEvent, utcnow

log = logging.getLogger("gateway.cleanup")

SLOT_RETENTION_HOURS = 192   # 8 суток: окно 7 дней + запас
EVENT_RETENTION_DAYS = 35    # покрывает текущий месяц и статистику за 30 дней


async def purge(db: Database) -> tuple[int, int]:
    """Удаляет устаревшие слоты и события. Возвращает (слоты, события)."""
    from .portal import Slot

    now = utcnow()
    async with db.session.begin() as s:
        slots = await s.execute(
            delete(Slot).where(
                Slot.ts < now - dt.timedelta(hours=SLOT_RETENTION_HOURS)
            )
        )
        events = await s.execute(
            delete(UsageEvent).where(
                UsageEvent.ts < now - dt.timedelta(days=EVENT_RETENTION_DAYS)
            )
        )
    return slots.rowcount or 0, events.rowcount or 0


class Cleaner:
    """Фоновая задача: чистит раз в сутки, стартует с задержкой после подъёма."""

    def __init__(self, db: Database, interval: float = 86400.0, delay: float = 60.0):
        self.db, self.interval, self.delay = db, interval, delay
        self._task: asyncio.Task | None = None

    def start(self):
        self._task = asyncio.create_task(self._run())

    async def _run(self):
        try:
            await asyncio.sleep(self.delay)
            while True:
                try:
                    slots, events = await purge(self.db)
                    if slots or events:
                        log.info("Очистка: удалено слотов %d, событий %d", slots, events)
                except Exception:
                    log.exception("Не удалось очистить устаревшие записи")
                await asyncio.sleep(self.interval)
        except asyncio.CancelledError:
            pass

    async def stop(self):
        if self._task:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
