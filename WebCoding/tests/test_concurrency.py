"""Регрессионные тесты конкуренции.

Проверяют инварианты, которые держатся только при корректной блокировке:
- схема создаётся без гонки при параллельном старте воркеров;
- лимит ключей на аккаунт не превышается при параллельной выдаче;
- окна запросов не превышают квоту при параллельном резервировании слотов;
- слот освобождается при ошибке провайдера.
"""
import asyncio
import os

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text

from gateway.config import Settings
from gateway.db import Database
from gateway.main import create_app
from gateway.portal import PLANS, Slot, User
from gateway.db import Base


def upstream(req: httpx.Request) -> httpx.Response:
    if b"unavailable" in req.content:
        return httpx.Response(400, json={"error": "invalid"})
    return httpx.Response(
        200,
        json={"usage": {"input_tokens": 5, "output_tokens": 2},
              "content": [{"type": "text", "text": "OK"}]},
    )


@pytest.fixture
def app(tmp_path):
    cfg = Settings(
        _env_file=None,
        admin_token="test",
        anthropic_api_key="test",
        database_url=f"sqlite+aiosqlite:///{tmp_path}/race.db",
        redis_url=None,
        usage_flush_interval=0.05,
        portal_models=[],
    )
    with TestClient(create_app(cfg, transport=httpx.MockTransport(upstream)),
                    headers={"x-cloud-client": "portal"}) as c:
        yield c, cfg


PORTAL = {"x-cloud-client": "portal"}
ADMIN = {"x-admin-token": "test"}


def login(c, email):
    r = c.post("/portal/auth", json={"email": email, "pass": "testpass123", "register": True})
    assert r.status_code == 200, r.text


def approve(c, plan):
    assert c.post("/portal/checkout", json={"plan": plan}).json() == {"pending": True}
    for t in c.get("/admin/requests", headers=ADMIN).json():
        c.post(f"/admin/requests/{t['ticket']}/approve", headers=ADMIN)


def test_schema_creation_is_idempotent(tmp_path):
    """Создание схемы не падает при повторном вызове и не создаёт дублей."""
    url = f"sqlite+aiosqlite:///{tmp_path}/twice.db"

    async def run():
        db = Database(url)
        await db.init()
        await db.init()  # второй вызов на существующей схеме
        async with db.engine.begin() as conn:
            tables = (await conn.exec_driver_sql(
                "select name from sqlite_master where type='table'")).scalars().all()
            indexes = (await conn.exec_driver_sql(
                "select name from sqlite_master where type='index' and name not like 'sqlite_%'"
            )).scalars().all()
        await db.close()
        return tables, indexes

    tables, indexes = asyncio.run(run())
    for name in ("api_keys", "portal_users", "portal_sessions", "portal_owners",
                 "portal_slots", "usage_events"):
        assert name in tables, f"нет таблицы {name}"
    # индексы из моделей обязаны существовать, иначе запросы по истории и слотам тормозят
    for name in ("ix_api_keys_key_hash", "ix_portal_owners_uid",
                 "ix_portal_sessions_expires", "ix_portal_slot", "ix_usage_key_ts"):
        assert name in indexes, f"нет индекса {name}"


def test_parallel_schema_creation_is_safe(tmp_path):
    """Параллельное создание схемы не падает.

    При старте нескольких воркеров каждый вызывает Database.init() одновременно.
    Обычный create_all проверяет наличие таблицы, а потом создаёт её — проверка
    проходит у всех, и второй CREATE TABLE падает с "already exists", из-за чего
    сервис не поднимается. Регрессия ловится здесь.
    """
    import threading

    url = f"sqlite+aiosqlite:///{tmp_path}/parallel.db"
    errors = []

    def worker():
        async def run():
            db = Database(url)
            try:
                await db.init()
            except Exception as exc:  # noqa: BLE001 - тест должен показать саму ошибку
                errors.append(f"{type(exc).__name__}: {exc}")
            finally:
                await db.close()
        asyncio.run(run())

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors, f"параллельное создание схемы упало: {errors[:3]}"


POSTGRES_URL = os.environ.get("WEBCODING_TEST_POSTGRES_URL")


def _require_test_database():
    """Отказываемся работать с базой, имя которой не выглядит как тестовая.

    Тесты удаляют таблицы. Если в переменной окружения окажется адрес рабочей
    базы, эти таблицы будут уничтожены вместе с данными. Поэтому проверяем
    имя базы: в нём должно быть слово test.
    """
    if not POSTGRES_URL:
        pytest.skip("WEBCODING_TEST_POSTGRES_URL не задан")
    name = POSTGRES_URL.rstrip("/").rsplit("/", 1)[-1].split("?")[0]
    if "test" not in name.lower():
        pytest.fail(
            f"имя базы {name!r} не содержит 'test'. Эти тесты удаляют таблицы, "
            "указажите отдельную тестовую базу."
        )
    return POSTGRES_URL


@pytest.mark.skipif(not POSTGRES_URL, reason="нужен Postgres: только он отменяет транзакцию при сбое")
def test_failed_migration_does_not_roll_back_schema():
    """Сбой миграции не откатывает уже созданную схему.

    В Postgres неудачный оператор отменяет всю транзакцию, и следующий COMMIT
    превращается в ROLLBACK. Если ошибка миграции поймана, но не изолирована
    SAVEPOINT, таблицы, созданные _create_all в той же транзакции, исчезнут,
    а init() вернёт успех с пустой базой.

    SQLite ведёт себя иначе: сбой одного оператора не отменяет транзакцию,
    поэтому проверка имеет смысл только на Postgres.
    """
    url = _require_test_database()

    async def run():
        db = Database(url)
        async with db.engine.begin() as conn:
            await conn.execute(text("DROP TABLE IF EXISTS usage_events, portal_slots, "
                                    "portal_owners, portal_sessions, portal_users, "
                                    "rk_invoices, api_keys, probe_keep CASCADE"))
        # api_keys в старой форме: без window_token_limit, поэтому ALTER
        # в _migrate действительно попытается выполниться.
        async with db.engine.begin() as conn:
            await conn.execute(text(
                "CREATE TABLE api_keys (id serial primary key, name varchar(100) not null, "
                "team varchar(100) not null, key_hash varchar(64) not null unique, "
                "key_prefix varchar(16) not null, rpm integer not null, "
                "monthly_token_limit bigint, allowed_models json, active boolean not null, "
                "created_at timestamp not null)"))

        # Вторая сессия держит ACCESS EXCLUSIVE на api_keys: ALTER из миграции
        # ждёт блокировку и отваливается по lock_timeout.
        blocker = await db.engine.connect()
        await blocker.execute(text("BEGIN"))
        await blocker.execute(text("LOCK TABLE api_keys IN ACCESS EXCLUSIVE MODE"))

        try:
            async with db.engine.connect() as conn:
                async with conn.begin():
                    await conn.execute(text("SET lock_timeout = '1s'"))
                    # работа, которая должна пережить сбой миграции
                    await conn.execute(text("CREATE TABLE probe_keep (id int)"))
                    # настоящий _migrate: ошибка внутри него ПOGЛОЩАЕТСЯ
                    await conn.run_sync(Database._migrate)
                    # транзакция должна остаться рабочей
                    await conn.execute(text("SELECT 1"))
            async with db.engine.begin() as conn:
                names = (await conn.exec_driver_sql(
                    "select table_name from information_schema.tables "
                    "where table_schema='public'")).scalars().all()
        finally:
            await blocker.rollback()
            await blocker.close()
            await db.close()
        return names

    names = asyncio.run(run())
    assert "probe_keep" in names, "схема пропала после сбоя миграции: probe_keep нет"


@pytest.mark.skipif(not POSTGRES_URL, reason="нужен Postgres: advisory lock есть только там")
def test_parallel_init_on_postgres_is_safe():
    """Параллельный init() на Postgres не падает.

    На Postgres IF NOT EXISTS не спасает: составной тип таблицы создаётся
    отдельным CREATE TYPE, и на нём возникает та же гонка, что и на обычной
    таблице. Без advisory lock воркеры падают с "already exists" или с
    deadlock. На SQLite проверка бессмысленна: там гонки нет.
    """
    import threading

    url = _require_test_database()
    errors = []

    def worker(i):
        async def run():
            db = Database(url)
            try:
                await db.init()
            except Exception as exc:  # noqa: BLE001 - тест должен показать саму ошибку
                errors.append(f"worker{i}: {type(exc).__name__}: {str(exc)[:120]}")
            finally:
                await db.close()
        asyncio.run(run())

    # сбрасываем схему, чтобы воркеры создавали её с нуля
    async def reset():
        db = Database(url)
        async with db.engine.begin() as conn:
            await conn.execute(text("DROP TABLE IF EXISTS usage_events, portal_slots, "
                                    "portal_owners, portal_sessions, portal_users, "
                                    "rk_invoices, api_keys CASCADE"))
        await db.close()

    asyncio.run(reset())

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors, f"параллельный init на Postgres упал: {errors[:3]}"


def test_concurrent_key_issuance_respects_limit(app):
    """Параллельная выдача ключей не превышает лимит тарифа."""
    c, _ = app
    login(c, "race@example.test")
    approve(c, 1)  # PRO: один ключ
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda _: c.post("/portal/key", json={"name": "k"}), range(8)))
    assert sum(1 for r in results if r.status_code == 200) == 1
    assert all(r.status_code in (200, 409) for r in results), [r.status_code for r in results]
    assert len(c.post("/portal/me").json()["keys"]) == 1


def test_concurrent_slots_respect_quota(app):
    """Параллельные запросы не превышают квоту пробного тарифа (40 запросов)."""
    c, _ = app
    login(c, "quota@example.test")
    approve(c, 0)
    raw = c.post("/portal/key", json={}).json()["key"]
    h = {"x-api-key": raw}
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(max_workers=10) as pool:
        results = list(pool.map(
            lambda _: c.post("/v1/messages", json={"model": "ok", "messages": []}, headers=h),
            range(60)))
    allowed = sum(1 for r in results if r.status_code == 200)
    assert allowed == 40, f"разрешено {allowed} запросов при квоте 40"
    me = c.post("/portal/me").json()
    assert me["f"] == 40 and me["w"] == 40


def test_slot_released_on_provider_error(app):
    """Ошибка провайдера освобождает слот: квота не тратится."""
    c, _ = app
    login(c, "err@example.test")
    approve(c, 0)
    raw = c.post("/portal/key", json={}).json()["key"]
    h = {"x-api-key": raw}
    bad = c.post("/v1/messages", json={"model": "unavailable", "messages": []}, headers=h)
    assert bad.status_code == 400
    assert c.post("/portal/me").json()["f"] == 0, "слот не освобождён после ошибки"


def test_concurrent_activation_keeps_single_ticket(app):
    """Параллельные заявки не создают несколько ожидающих тикетов на один аккаунт."""
    c, _ = app
    login(c, "one-ticket@example.test")
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(lambda _: c.post("/portal/checkout", json={"plan": 1}), range(6)))
    tickets = [t for t in c.get("/admin/requests", headers=ADMIN).json()
               if t["email"] == "one-ticket@example.test"]
    assert len(tickets) == 1, f"ожидающих заявок: {len(tickets)}"


def test_concurrent_downgrade_keeps_one_active_key(app):
    """Смена ULTRA на PRO оставляет ровно один активный ключ."""
    c, _ = app
    login(c, "down@example.test")
    approve(c, 3)  # ULTRA: десять ключей
    for _ in range(10):
        assert c.post("/portal/key", json={}).status_code == 200
    assert c.post("/portal/checkout", json={"plan": 1}).json() == {"pending": True}
    for t in c.get("/admin/requests", headers=ADMIN).json():
        if t["email"] == "down@example.test":
            c.post(f"/admin/requests/{t['ticket']}/approve", headers=ADMIN)
    me = c.post("/portal/me").json()
    assert me["plan"] == 1
    assert len(me["keys"]) == 1, f"активных ключей: {len(me['keys'])}"


def test_cleanup_removes_stale_slots_and_events(app):
    """Очистка удаляет слоты старше окна и события старше срока хранения."""
    import datetime as dt

    from gateway.cleanup import EVENT_RETENTION_DAYS, SLOT_RETENTION_HOURS, purge
    from gateway.db import UsageEvent
    from gateway.portal import Slot

    c, cfg = app

    async def seed():
        db = Database(cfg.database_url)
        now = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
        old_slot = now - dt.timedelta(hours=SLOT_RETENTION_HOURS + 1)
        old_event = now - dt.timedelta(days=EVENT_RETENTION_DAYS + 1)
        async with db.session.begin() as s:
            s.add(Slot(id="stale-slot", uid=1, ts=old_slot))
            s.add(Slot(id="fresh-slot", uid=1, ts=now))
            s.add(UsageEvent(key_id=1, model="m", input_tokens=1, output_tokens=1,
                             status=200, latency_ms=1, ts=old_event))
            s.add(UsageEvent(key_id=1, model="m", input_tokens=1, output_tokens=1,
                             status=200, latency_ms=1, ts=now))
        slots, events = await purge(db)
        async with db.session() as s:
            left = (await s.execute(select(Slot.id))).scalars().all()
            ev = (await s.execute(select(func.count()).select_from(UsageEvent))).scalar_one()
        await db.close()
        return slots, events, left, ev

    slots, events, left_slots, event_count = asyncio.run(seed())
    assert slots == 1, f"удалено слотов: {slots}"
    assert events == 1, f"удалено событий: {events}"
    assert left_slots == ["fresh-slot"], f"остались слоты: {left_slots}"
    assert event_count == 1, f"осталось событий: {event_count}"
