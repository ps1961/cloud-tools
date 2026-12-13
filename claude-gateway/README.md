# Claude Gateway

Прокси между вашими клиентами и Claude API (Python, FastAPI, httpx).

## Возможности
- Внутренние API-ключи (хранятся как SHA-256), ключ Anthropic знают только сервер
- Лимит запросов в минуту на ключ (Redis или память)
- Месячный бюджет токенов на ключ, allowlist моделей, потолок `max_tokens`
- Потоковые ответы (SSE) без буферизации, учёт токенов из потока
- Ретраи 429/5xx с backoff до начала ответа, ошибки в формате Anthropic
- Учёт использования в БД (пачками, в фоне), `/admin/usage`
- Prometheus `/metrics`, `/healthz`
- Содержимое промптов и ответов не логируется

## Запуск
    cp .env.example .env          # впишите ANTHROPIC_API_KEY и ADMIN_TOKEN
    pip install -r requirements.txt
    uvicorn gateway.main:create_app --factory --port 8080

Продакшен: `docker compose up -d` (шлюз + Redis + Postgres).

## Админка
    # создать ключ (показывается один раз)
    curl -X POST localhost:8080/admin/keys -H "x-admin-token: $ADMIN_TOKEN" \
      -H "content-type: application/json" \
      -d '{"name":"alice","team":"data","rpm":30,"monthly_token_limit":5000000,"allowed_models":["claude-sonnet-4-5"]}'
    curl localhost:8080/admin/keys  -H "x-admin-token: $ADMIN_TOKEN"
    curl "localhost:8080/admin/usage?days=7" -H "x-admin-token: $ADMIN_TOKEN"
    curl -X PATCH localhost:8080/admin/keys/1 -H "x-admin-token: $ADMIN_TOKEN" \
      -H "content-type: application/json" -d '{"rpm":100}'
    curl -X DELETE localhost:8080/admin/keys/1 -H "x-admin-token: $ADMIN_TOKEN"

## Клиенты
    import anthropic
    c = anthropic.Anthropic(base_url="https://gw.example.com", api_key="gw-...")

Claude Code: `ANTHROPIC_BASE_URL=https://gw.example.com` и `ANTHROPIC_API_KEY=gw-...`.

## Масштабирование
Сервис stateless: общие лимиты в Redis, учёт в Postgres. Добавляйте реплики за балансировщиком
и укажите `REDIS_URL`, иначе лимиты считаются отдельно на каждый инстанс.
В nginx для стриминга: `proxy_buffering off; proxy_read_timeout 600s;`.
`/metrics` и `/admin` закройте на уровне сети или reverse proxy. TLS терминируйте на входе.

## Ограничения
- В бюджет входят input+output токены (кэш не учитывается).
- Месячный бюджет проверяется до запроса, поэтому последний запрос может его превысить.
- Нет миграций (таблицы создаются автоматически); при росте схемы добавьте Alembic.
- Тесты: `pip install -r requirements-dev.txt && pytest`
