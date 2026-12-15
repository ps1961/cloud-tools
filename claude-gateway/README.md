# Claude Gateway

Прокси между вашими клиентами и Claude API (Python, FastAPI, httpx).

## Возможности
- Внутренние API-ключи (хранятся как SHA-256), ключ Anthropic знают только сервер
- Лимит запросов в минуту на ключ (Redis или память)
- Лимит токенов за скользящее окно (по умолчанию 6 часов) и месячный бюджет на ключ, allowlist моделей, потолок `max_tokens`
- Потоковые ответы (SSE) без буферизации, учёт токенов из потока
- Ретраи 429/5xx с backoff до начала ответа, ошибки в формате Anthropic
- Учёт использования в БД (пачками, в фоне), `/admin/usage`
- Prometheus `/metrics`, `/healthz`
- Содержимое промптов и ответов не логируется

## Запуск (screen)
Нужны `python3`, `python3-venv`, `screen` (`sudo apt install screen python3-venv`).

    cp .env.example .env          # впишите ANTHROPIC_API_KEY и ADMIN_TOKEN
    ./gateway.sh start            # screen-сессия "claude-gateway", порт 8080

    ./gateway.sh status           # жива ли сессия и отвечает ли /healthz
    ./gateway.sh attach           # консоль шлюза (выйти не останавливая: Ctrl+A, затем D)
    ./gateway.sh logs [N]         # tail лога logs/gateway.log
    ./gateway.sh restart | stop

Имя сессии, порт и лог задаются в `.env` или окружении: `SCREEN_NAME`, `PORT`, `HOST`,
`WORKERS`, `LOG_FILE`. Лог пишется и в консоль screen, и в файл. Если шлюз упал, окно
screen остаётся открытым с последними строками. Сессия не переживает перезагрузку сервера:
для автозапуска добавьте в cron `@reboot cd /путь/claude-gateway && ./gateway.sh start`.

## Публикация в интернет
Шлюз по умолчанию слушает только `127.0.0.1`. Напрямую выставлять uvicorn наружу не стоит:
нет TLS, нет защиты от медленных клиентов и перебора ключей, `/admin` и `/metrics` станут публичными.
Поставьте перед ним reverse proxy (готовые конфиги в `deploy/`):

- `deploy/Caddyfile`: проще всего, TLS автоматически;
- `deploy/nginx.conf`: если уже используете nginx (сертификат через certbot).

Чек-лист:
1. Наружу открыты только порты 80 и 443 (например, `ufw allow 80,443/tcp`, порт 8080 закрыт).
2. `/admin` и `/metrics` доступны только с вашего IP или через VPN.
3. Для стриминга отключена буферизация (в конфигах уже сделано).
4. Лимит запросов с одного IP на уровне proxy плюс лимиты по ключам в шлюзе.
5. Доступ к `.env` только у пользователя сервиса: `chmod 600 .env`.
6. Если proxy стоит на другой машине, задайте `HOST` на внутренний интерфейс и закройте порт фаерволом
   для всех, кроме proxy.

Конфиги не запускались в тестовой среде: проверьте их у себя (`caddy validate`, `nginx -t`).

## Лимит токенов за окно (6 часов)
`window_token_limit` на ключе ограничивает сумму input+output токенов за **последние** `WINDOW_HOURS`
часов (по умолчанию 6, задаётся в `.env`). Окно скользящее: запросы устаревают по одному, лимит
освобождается постепенно. При превышении шлюз отвечает 429 с `retry-after` (секунд до освобождения).
`GET /admin/keys/{id}` возвращает `window_used`, `window_remaining` и `window_available_at` (UTC,
заполнено только если лимит исчерпан). Ключи можно комбинировать с месячным лимитом.

    curl -X PATCH localhost:8080/admin/keys/1 -H "x-admin-token: $ADMIN_TOKEN" \
      -H "content-type: application/json" -d '{"window_token_limit":2000000}'

## Тестовый HTTP-проброс и веб-страница
    sudo ./deploy/gw-http.sh 80.190.84.105 ВАШ_IP     # второй аргумент: IP, с которого открыт /gw/admin
Шлюз станет доступен как `http://80.190.84.105/gw/...` (API: `/gw/v1/messages`), страница: `/gw/ui`
(разделы Admin по ADMIN_TOKEN и User по ключу gw-...). Только для тестов: HTTP не шифрует ключи и токены.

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
Сервис stateless: общие лимиты в Redis (`REDIS_URL`), учёт в Postgres (`DATABASE_URL`), оба ставятся
обычным пакетным менеджером. Для нескольких процессов задайте `WORKERS=N` (нужен Redis) или запустите
ещё один экземпляр с другими `SCREEN_NAME` и `PORT` за балансировщиком.
В nginx для стриминга: `proxy_buffering off; proxy_read_timeout 600s;`.
`/metrics` и `/admin` закройте на уровне сети или reverse proxy. TLS терминируйте на входе.

## Ограничения
- В бюджет входят input+output токены (кэш не учитывается).
- Месячный бюджет проверяется до запроса, поэтому последний запрос может его превысить.
- Нет миграций (таблицы создаются автоматически); при росте схемы добавьте Alembic.
- Тесты: `pip install -r requirements-dev.txt && pytest`
