import datetime as dt

from sqlalchemy import JSON, BigInteger, Boolean, DateTime, Index, Integer, String, text
from sqlalchemy import inspect as sa_inspect
from sqlalchemy.exc import NoSuchTableError, OperationalError, ProgrammingError
from sqlalchemy.schema import CreateIndex, CreateTable
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

ADVISORY_LOCK_KEY = 8274193  # произвольный ключ для pg_advisory_xact_lock при создании схемы


def utcnow() -> dt.datetime:
    # naive UTC: одинаково ведёт себя в SQLite и Postgres
    return dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)


class Base(DeclarativeBase):
    pass


class ApiKey(Base):
    __tablename__ = "api_keys"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    team: Mapped[str] = mapped_column(String(100), default="default")
    key_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    key_prefix: Mapped[str] = mapped_column(String(16))
    rpm: Mapped[int] = mapped_column(Integer)
    monthly_token_limit: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    window_token_limit: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    allowed_models: Mapped[list | None] = mapped_column(JSON, nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)


class UsageEvent(Base):
    __tablename__ = "usage_events"
    __table_args__ = (Index("ix_usage_key_ts", "key_id", "ts"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    key_id: Mapped[int] = mapped_column(Integer)
    ts: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)
    model: Mapped[str] = mapped_column(String(100))
    input_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    output_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    cache_read_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    cache_creation_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    status: Mapped[int] = mapped_column(Integer)
    latency_ms: Mapped[int] = mapped_column(Integer)
    request_id: Mapped[str | None] = mapped_column(String(100), nullable=True)


class Database:
    def __init__(self, url: str):
        self.engine = create_async_engine(url, pool_pre_ping=True)
        self.session = async_sessionmaker(self.engine, expire_on_commit=False)

    async def init(self):
        async with self.engine.begin() as conn:
            await conn.run_sync(self._create_all)
            await conn.run_sync(self._migrate)

    @staticmethod
    def _create_all(sync_conn):
        """Создаёт таблицы и индексы по одному, с IF NOT EXISTS, под advisory lock.

        Обычный create_all сначала проверяет наличие таблицы, а потом создаёт её.
        При параллельном старте нескольких воркеров проверка проходит у всех,
        и второй CREATE TABLE падает с "already exists" — сервис не поднимается.

        IF NOT EXISTS в Postgres тоже не спасает: составной тип таблицы создаётся
        отдельным CREATE TYPE, и на нём возникает та же гонка. Поэтому схему
        создаём под advisory lock: выигравший воркер создаёт объекты, остальные
        ждут и видят готовую схему.
        """
        dialect = sync_conn.dialect.name
        if dialect == "postgresql":
            # Блокировка живёт до конца транзакции, поэтому отдельный unlock не нужен.
            sync_conn.execute(text("SELECT pg_advisory_xact_lock(CAST(:k AS bigint))"),
                              {"k": ADVISORY_LOCK_KEY})
        for table in Base.metadata.sorted_tables:
            sync_conn.execute(CreateTable(table, if_not_exists=True))
            for index in table.indexes:
                sync_conn.execute(CreateIndex(index, if_not_exists=True))

    @staticmethod
    def _migrate(sync_conn):
        """Добавляет колонки, появившиеся после первого запуска (create_all их не добавляет).

        Вся проверка и ALTER выполняются в SAVEPOINT. В Postgres неудачный
        оператор отменяет всю транзакцию, и следующий COMMIT превращается в
        ROLLBACK: тогда таблицы, только что созданные _create_all, исчезли бы,
        а init() вернул бы успех с пустой базой. SAVEPOINT откатывает только
        неудачную часть и оставляет остальную транзакцию рабочей.
        """
        for table, column, sql in (
            ("api_keys", "window_token_limit",
             "ALTER TABLE api_keys ADD COLUMN window_token_limit BIGINT"),
            ("portal_users", "is_admin",
             "ALTER TABLE portal_users ADD COLUMN is_admin BOOLEAN NOT NULL DEFAULT FALSE"),
        ):
            # одна миграция — один SAVEPOINT: сбой одной не мешает остальным
            nested = sync_conn.begin_nested()
            try:
                cols = {c["name"] for c in sa_inspect(sync_conn).get_columns(table)}
                if column not in cols:
                    sync_conn.execute(text(sql))
                nested.commit()
            except (OperationalError, ProgrammingError, NoSuchTableError):
                # колонку добавил параллельный воркер, либо проверка не прошла
                nested.rollback()

    async def close(self):
        await self.engine.dispose()
