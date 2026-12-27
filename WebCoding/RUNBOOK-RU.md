# WebCoding · запуск с нуля на новом VPS

Пошаговая инструкция для чистого сервера. Каждый шаг проверен на стенде:
Postgres 18 и SQLite, один и четыре воркера, реальные HTTP-запросы.

Порядок важен: сначала закрытый стенд, потом домен и TLS, и только потом —
приём платежей. Пока ключ провайдера не вписан и документы не утверждены,
платежи недоступны, а это сделано намеренно.

Требования к боевой эксплуатации — в PROD-RU.md, юридическая часть — в
DEPLOY-RU.md.

---

## Шаг 0. Что понадобится

| Что | Зачем | Где взять |
|---|---|---|
| VPS с Ubuntu 24.04 или Debian 12 | целевая система | у провайдера |
| Домены `webcoding.live`, `www`, `api` | три имени на один адрес | у регистратора |
| Ключ Anthropic API | запросы клиентов проходят через провайдера | у Anthropic |
| Аккаунт Robokassa | приём оплаты | robokassa.ru |
| Реквизиты самозанятого | ФИО, ИНН, город, телефон, email | свои данные |
| `ADMIN_TOKEN` | запасной вход в админку и доступ к метрикам | сгенерирует установщик |
| Email администратора | вход в раздел «Админка» в личном кабинете | `pavel.shtemenko@gmail.com` (по умолчанию) |

Перед началом прочитайте DEPLOY-RU.md: там юридическая часть — можно ли
продавать такую услугу, применим ли НПД и куда размещать базу.

---

## Шаг 1. Диагностика сервера

Подключитесь по SSH. На Windows откройте PowerShell и выполните проверку
перед копированием файлов — она ничего не меняет и не читает секреты.

~~~powershell
powershell.exe -NoProfile -File .\ops\Check-WebCoding.ps1 -Server user@IP -Port 22
~~~

Или прямо на сервере, из папки с распакованным проектом:

~~~bash
bash ops/inspect.sh
~~~

Скрипт покажет ОС, версию Python, наличие systemd, занятые порты
(80, 443, 8080, 18081) и DNS всех трёх доменов.

**Что должно быть:**

- `PID 1: systemd` — иначе установщик откажется работать;
- `Python: 3.11` или новее;
- порт **18081 свободен** — установщик проверяет это и откажется, если занят;
- DNS всех трёх доменов указывает на IP этого сервера.

Если DNS ещё не настроен, вернитесь сюда после шага 6 — сертификат
не выдастся, пока имена не указывают на сервер.

---

## Шаг 2. Подготовка системы

~~~bash
sudo apt-get update
sudo apt-get install -y python3-venv python3-pip nginx certbot postgresql postgresql-contrib
sudo systemctl enable --now nginx postgresql
~~~

Redis в этом списке нет: по умолчанию шлюз работает в одном воркере
(`WEB_CODING_WORKERS=1`) и считает лимиты запросов в памяти процесса —
Redis нужен только для нескольких воркеров (см. шаг 5.2). Установить его
можно в любой момент: `sudo apt-get install -y redis-server`.

Проверьте версию Python:

~~~bash
python3 --version
~~~

Нужна 3.11 или новее. На Ubuntu 24.04 и Debian 12 это выполнено по умолчанию.

---

## Шаг 3. Копирование проекта

С локальной машины:

~~~bash
scp -r ./WebCoding user@IP:~/
~~~

На сервере:

~~~bash
ssh user@IP
mkdir -p ~/webcoding-stage
mv ~/WebCoding ~/webcoding-stage/
cd ~/webcoding-stage/WebCoding
~~~

---

## Шаг 4. Установка

~~~bash
sudo bash ops/install.sh
~~~

Установщик:

- создаёт системную учётную запись `webcoding` без пароля и входа;
- кладёт код в `/opt/webcoding` (только чтение для всех);
- создаёт `/etc/webcoding/webcoding.env` с правами 600 и случайным
  `ADMIN_TOKEN`;
- ставит зависимости в `/opt/webcoding/.venv`;
- кладёт юнит в `/etc/systemd/system/webcoding.service`.

Каталог `/var/lib/webcoding` создаёт не установщик, а systemd при первом
старте службы (`StateDirectory=webcoding`): владелец `webcoding`, права 700.
Руками его создавать не нужно.

**Установщик ничего не перезаписывает.** Если `/opt/webcoding`,
`/etc/webcoding`, юнит или учётная запись уже существуют — он прервётся с
сообщением и ничего не изменит. Для повторной установки сначала отключите и
удалите старую:

~~~bash
sudo systemctl disable --now webcoding
sudo rm -f /etc/systemd/system/webcoding.service
sudo rm -rf /opt/webcoding /etc/webcoding /var/lib/webcoding
sudo userdel webcoding
~~~

**Служба ещё не запущена** — в файле окружения пустой ключ провайдера.

---

## Шаг 5. Настройка окружения

~~~bash
sudoedit /etc/webcoding/webcoding.env
~~~

Обязательные поля:

| Поле | Значение | Примечание |
|---|---|---|
| `ANTHROPIC_API_KEY` | ключ провайдера | без него запросы не пройдут |
| `PORTAL_MODELS` | `["claude-x"]` | список моделей для новых ключей |
| `PORTAL_TEST_MODEL` | одна из моделей выше | для кнопки «Тестовый запрос» |
| `DATABASE_URL` | Postgres, см. шаг 5.1 | по умолчанию SQLite |
| `ADMIN_EMAILS` | `'["you@example.com"]'` | email пользователей портала, которым разрешена админка (см. шаг 10) |

Несколько важных моментов:

- `PORTAL_MODELS` — JSON-массив **в одинарных кавычках**. Пустой массив `[]`
  разрешает все модели, но в боевом режиме (`RK_MODE=live`) платежи останутся
  недоступны, пока список не заполнен. Это предохранитель.
- `ADMIN_TOKEN` сгенерирован установщиком. **Сохраните его в менеджере
  паролей** — он нужен для метрик и как запасной вход в админку, и больше
  нигде не сохраняется. Если строка `ADMIN_EMAILS` в файле отсутствует,
  действует значение по умолчанию `["pavel.shtemenko@gmail.com"]`.
- Значения с пробелами заключайте в двойные кавычки.
- Файл принадлежит root, права 600. Не пересылайте его и не кладите в Git.

### 5.1. Postgres вместо SQLite

SQLite годится для стенда. Для боевой работы база должна быть Postgres:
при нескольких воркерах запись сериализуется всем файлом, растёт время
ответа.

~~~bash
sudo -u postgres createuser --pwprompt webcoding
sudo -u postgres createdb --owner=webcoding webcoding
~~~

`createuser` — это отдельная команда Postgres, а не SQL: через
`psql -c "createuser ..."` она не сработает.

В `/etc/webcoding/webcoding.env`:

~~~
DATABASE_URL=postgresql+asyncpg://webcoding:пароль@127.0.0.1:5432/webcoding
~~~

### 5.2. Redis и число воркеров (необязательно)

Для базовой установки ничего делать не нужно: установщик ставит
`WEB_CODING_WORKERS=1` и оставляет `REDIS_URL` закомментированным. Шлюз
работает без Redis — счётчики запросов в минуту и лимит входа живут в
памяти процесса и при одном воркере считаются точно.

Redis нужен, **только если воркеров больше одного**. Без него каждый
воркер считает свой счётчик, и лимиты **умножаются на число воркеров**:
замерено 229 разрешённых запросов при лимите 60 на ключ и 46 попыток
входа вместо 15 на IP.

Если хотите несколько воркеров — установите Redis и включите его в
`/etc/webcoding/webcoding.env`:

~~~bash
sudo apt-get install -y redis-server
sudo systemctl enable --now redis-server
~~~

~~~
REDIS_URL=redis://127.0.0.1:6379/0
WEB_CODING_WORKERS=4
~~~

Затем `sudo systemctl restart webcoding`. Начните с одного воркера и
поднимайте число только вместе с Redis.

### 5.3. Реквизиты продавца и оплата

Те же поля добавляются из `ops/seller.env.example`. Заполните `SELLER_NAME`
(полное ФИО), `SELLER_INN` (12 цифр с верной контрольной суммой),
`SELLER_CITY`, `SELLER_PHONE` (формат `+7...` без пробелов), `SELLER_EMAIL`,
`PRIVACY_DETAILS` (утверждённый текст о размещении баз и сроках хранения).

`LEGAL_APPROVED=true` ставится **только после** проверки документов
владельцем: флаг убирает пометку «проект документа» со страниц оферты и
политики.

Для приёма оплаты:

~~~
RK_MODE=off
RK_LOGIN=логин_магазина
RK_TEST_PASSWORD1=...
RK_TEST_PASSWORD2=...
RK_LIVE_PASSWORD1=...
RK_LIVE_PASSWORD2=...
RK_SEND_RECEIPT=true
RK_LIVE_APPROVED=true
~~~

`RK_MODE=off` — заявки принимаются вручную, без списаний. `test` — тестовый
режим магазина: счета не оплачиваются, подписка не активируется. `live` —
боевые платежи; включайте только после заполнения `PORTAL_MODELS` и
утверждения документов.

Пароли test и live должны различаться. Их задаёт магазин, в файле они
хранятся в открытом виде — поэтому `/etc/webcoding/webcoding.env` имеет
права 600.

---

## Шаг 6. DNS

В регистраторе создайте записи A на IP сервера, TTL 300:

| Имя | Тип | Значение |
|---|---|---|
| `webcoding.live` | A | IP сервера |
| `www.webcoding.live` | A | IP сервера |
| `api.webcoding.live` | A | IP сервера |

Уберите старые записи парковки и CNAME, которые конфликтуют. MX-записи
не трогайте.

Проверьте с сервера:

~~~bash
getent ahosts webcoding.live
getent ahosts api.webcoding.live
~~~

Все три имени должны указывать на IP этого сервера.

---

## Шаг 7. Запуск службы

~~~bash
sudo systemctl enable --now webcoding
systemctl status webcoding
~~~

Должно быть `active (running)`. Проверка:

~~~bash
curl -fsS http://127.0.0.1:18081/healthz
~~~

Ответ: `{"status":"ok"}`.

Если служба не стартует:

~~~bash
sudo journalctl -u webcoding -n 50 --no-pager
~~~

Частые причины: нет ключа провайдера (пустое `ANTHROPIC_API_KEY`),
неверный `DATABASE_URL`, занят порт 18081.

---

## Шаг 8. Проверка приложения

Скрипт проверки идёт по локальному адресу, наружу не выходит:

~~~bash
cd ~/webcoding-stage/WebCoding
sudo python3 ops/check.py
~~~

Ожидается: `Portal OK, gateway and admin authentication required`.

Проверка доступа к провайдеру — без создания сообщений, только список моделей:

~~~bash
sudo python3 ops/check.py --upstream
~~~

Успех: `"ok": true`. Ошибки: 401 — проблема с ключом, 403 — ограничение
доступа, 429 — лимит. Флаг `test_model_listed` покажет, доступна ли модель
из `PORTAL_TEST_MODEL`.

---

## Шаг 9. TLS и публикация

Сначала временная конфигурация для ACME — она отдаёт только challenge,
весь остальной трафик на 80-м порту отвечает 404:

~~~bash
sudo mkdir -p /var/www/webcoding-acme
sudo install -m 644 ops/acme.nginx /etc/nginx/conf.d/webcoding.conf
sudo nginx -t && sudo systemctl reload nginx
~~~

Если для этого домена уже есть работающий виртуальный хост — не добавляйте
второй блок, проверьте существующий конфиг. Две конфигурации на одно имя
не работают.

Выпуск сертификата на все три имени:

~~~bash
sudo certbot certonly --webroot -w /var/www/webcoding-acme --cert-name webcoding.live \
  -d webcoding.live -d www.webcoding.live -d api.webcoding.live
~~~

Теперь боевая конфигурация:

~~~bash
sudo install -m 644 ops/webcoding.nginx /etc/nginx/conf.d/webcoding.conf
sudo nginx -t && sudo systemctl reload nginx
~~~

Она делает так:

- `webcoding.live` — сайт и кабинет; `/ui`, `/admin`, `/metrics`, `/v1`,
  `/me` снаружи дают 404. API админки живёт внутри кабинета —
  `/portal/admin/*`: снаружи он доступен, но отвечает 401 без сессии
  администратора (и 403 без заголовка `x-cloud-client: portal`);
- `www.webcoding.live` — 308 на основной домен;
- `api.webcoding.live` — только `/v1/*`, `/me`, `/healthz`, остальное 404.

Откройте наружу только 80 и 443:

~~~bash
sudo ufw allow 80/tcp && sudo ufw allow 443/tcp && sudo ufw enable
sudo ufw status
~~~

Порт 18081 наружу не открывайте — это служебный адрес, доступный только
через SSH-туннель.

Проверка:

~~~bash
curl -fsS https://webcoding.live/healthz
curl -s -o /dev/null -w '%{http_code}\n' https://webcoding.live/ui
curl -I https://www.webcoding.live/
curl -i https://api.webcoding.live/v1/models
curl -i https://api.webcoding.live/portal/me
~~~

Ожидается: `ok` для healthz, 404 для `/ui`, 308 для `www`, 401 для
`/v1/models` без ключа, 404 для кабинета на API-поддомене.

Дополнительно проверьте, что админ-API кабинета закрыт для анонимов:

~~~bash
curl -s -o /dev/null -w '%{http_code}\n' https://webcoding.live/portal/admin/info
curl -s -o /dev/null -w '%{http_code}\n' -H 'x-cloud-client: portal' https://webcoding.live/portal/admin/info
~~~

Ожидается `403` без заголовка (guard портала: запрос не с сайта) и `401` с
заголовком (нет сессии администратора). С открытым в браузере кабинетом без
роли администратора тот же адрес отвечает `401`.

Продление сертификата:

~~~bash
sudo certbot renew --dry-run
~~~

---

## Шаг 10. Админка в личном кабинете

Админка — это раздел **«Админка»** в левом меню личного кабинета на сайте:
откройте `https://webcoding.live/api/account/` и нажмите «Админка» слева
(прямой адрес `https://webcoding.live/api/account/#admin`). Пункт меню видят
**только администраторы**: остальным пользователям он не показывается, а
API `/portal/admin/*` для них отвечает 401.

Отдельный логин не нужен: администратор входит в кабинет обычным способом —
email и пароль пользователя портала. Сначала зарегистрируйтесь на сайте с
нужным email (кнопка «Регистрация»). Первый администратор задаётся списком
`ADMIN_EMAILS` в `/etc/webcoding/webcoding.env` (по умолчанию
`pavel.shtemenko@gmail.com`): роль выдаётся при первом входе такого
пользователя, пока администраторов ещё нет. Дальше администраторов
добавляют и снимают в самом разделе «Админка», блок **«Администраторы»**:
там таблица всех зарегистрированных пользователей (email, тариф, статус
подписки, признак администратора) и кнопка «Сделать админом» / «Снять
админа». Снять последнего администратора нельзя. После снятия роли пункт
«Админка» у пользователя исчезает при следующей загрузке кабинета, а
`/portal/admin/*` сразу отвечает 401.

Что видно в разделе:

- **карточки состояния** — число ключей (активных), база (SQLite/Postgres),
  Redis, окно лимита, потолок `max_tokens`, размер очереди записи usage;
- **Заявки на подписку** — email, тариф, кнопки «Активировать» / «Отклонить»;
- **Последние платежи** — счета Robokassa, режим (`test`/`live`), статус;
- **Ключи** — лимиты месяца и окна, модели, статус, кнопка «Отозвать»;
- **Расход по ключам и моделям** за 30 дней;
- **Новый ключ** — ручной выпуск ключа шлюза (имя, команда, rpm, лимиты);
- **Ключи доступа** — смена ключа провайдера (`ANTHROPIC_API_KEY`), адреса
  API (`ANTHROPIC_BASE_URL`, например адрес прокси) и админского токена
  (`ADMIN_TOKEN`) прямо из панели. Значения хранятся в базе
  (`gateway_settings`), ключ и токен целиком не показываются, при сохранении
  сразу подхватываются (при нескольких воркерах — в пределах нескольких
  секунд). Кнопка «Вернуть из env» удаляет значение из базы, и снова
  действует значение из `/etc/webcoding/webcoding.env` (для адреса по
  умолчанию — `https://api.anthropic.com`). Адрес должен быть `http://` или
  `https://` с хостом, без логина/пароля, `?` и `#`; путь допустим (например
  `https://proxy.example.com/anthropic`). Кнопка «Проверить подключение к
  провайдеру» (и `ops/check.py --upstream`) запрашивает `<адрес>/v1/models`
  с текущим ключом;
- **Администраторы** — назначение и снятие админов из пользователей.

Сессия администратора живёт 7 дней (как обычный вход в кабинет) и
передаётся cookie только на том же сайте — запросы `/portal/admin/*` с
чужих Origin и `Sec-Fetch-Site: cross-site` отклоняются. Лимит входа в
кабинет — 15 попыток в минуту на IP. Если забыли пароль — войдите по
`ADMIN_TOKEN` на старой странице `/ui` (см. ниже); смены пароля в кабинете
пока нет, новый пароль можно задать только вручную в базе (см. «Частые
проблемы»).

**Старая страница `/ui`** снаружи закрыта nginx (404). Она оставлена как
запасной вход по `ADMIN_TOKEN` (и для метрик) и доступна только через
SSH-туннель; формы входа по email на ней больше нет:

~~~powershell
ssh -N -L 127.0.0.1:18082:127.0.0.1:18081 user@IP
~~~

http://127.0.0.1:18082/ui → введите `ADMIN_TOKEN` из
`/etc/webcoding/webcoding.env` → «Загрузить».

---

## Шаг 11. Проверка на закрытом стенде

Пока платежи не подключены, пройдите сценарий целиком:

1. Зарегистрируйтесь на `https://webcoding.live` под тестовым email.
2. Выберите тариф и отправьте заявку.
3. В кабинете откройте раздел «Админка» (ссылка слева), найдите заявку,
   сверьте email и тариф, нажмите «Активировать».
4. Обновите кабинет, выпустите ключ.
5. Нажмите «Тестовый запрос» — ответ придёт от мок-сервера.
6. В истории видны входные и выходные токены.
7. Отзовите ключ и убедитесь, что следующий запрос получает 401.

Для настоящего запроса к провайдеру нужен `PORTAL_TEST_MODEL`. Проверка
расходует квоту и может тарифицироваться у провайдера.

---

## Шаг 12. Бэкапы и мониторинг

База — единственное, что нельзя восстановить. Дампы кладите не в
`/var/lib/webcoding` (он принадлежит `webcoding` с правами 700, а `pg_dump`
запущен от `postgres`), а в отдельный каталог:

~~~bash
sudo install -d -o postgres -g postgres -m 700 /var/backups/webcoding
sudo -u postgres pg_dump --format=custom --file=/var/backups/webcoding/backup-$(date +%F).dump webcoding
~~~

Проверяйте восстановление на отдельной базе, боевую не трогайте:

~~~bash
sudo -u postgres createdb --owner=webcoding webcoding_restore
sudo -u postgres pg_restore --dbname=webcoding_restore /var/backups/webcoding/backup-ГГГГ-ММ-ДД.dump
sudo -u postgres psql -d webcoding_restore -c "select count(*) from portal_users;"
sudo -u postgres dropdb webcoding_restore
~~~

Копии держите вне VPS — бэкап на том же сервере не спасает от потери
сервера. Периодичность — не реже раза в сутки, хранение — не меньше месяца.

Метрики Prometheus отдаются на `/metrics` с заголовком `X-Admin-Token`,
наружу маршрут закрыт:

~~~bash
ssh -N -L 127.0.0.1:18082:127.0.0.1:18081 user@IP
curl -s -H "X-Admin-Token: $(sudo grep '^ADMIN_TOKEN=' /etc/webcoding/webcoding.env | cut -d= -f2)" \
  http://127.0.0.1:18082/metrics | head -20
~~~

Контролируйте `gateway_requests_total`, `gateway_tokens_total`,
`gateway_request_seconds` и размер очереди usage из `/admin/info`. Рост
очереди означает, что база не успевает, и события скоро начнут теряться.

Подробности — в PROD-RU.md.

---

## Шаг 13. Включение приёма платежей

Только после проверки документов и успешного стенда:

1. Убедитесь, что `PORTAL_MODELS` заполнен, `LEGAL_APPROVED=true`,
   `RK_LIVE_APPROVED=true`, `RK_MODE=live`.
2. Проверьте, что страницы `/offer`, `/privacy`, `/refund`, `/contacts`
   показывают ваши реквизиты и **не** содержат пометку о проекте документа.
3. Перезапустите службу:

~~~bash
sudo systemctl restart webcoding
python3 ops/check.py
~~~

4. Сделайте тестовую оплату в режиме `test`, убедитесь, что счёт дошёл со
   статусом `test` и подписка **не** активировалась.
5. Включите `live` и проверьте первую боевую оплату: счёт должен получить
   статус `paid`, подписка активироваться.

---

## Запуск с командной строки для отладки сайта

Служба systemd удобна для боевой работы, но при правках сайта или
кабинета проще запустить шлюз вручную в окне терминала: логи и трассировки
идут прямо на экран, остановка — `Ctrl+C`.

Сборки нет: `frontend/` отдаётся как есть. Поправили HTML/CSS/JS или код в
`gateway/` — перезапустили процесс и обновили страницу в браузере.

### Вариант 1. Песочница без сети и секретов

`local.py` поднимает шлюз на `127.0.0.1:8080` с отдельной базой
`local-only.db` и подменяет провайдера мок-сервером: запросы никуда не
уходят, тарифы активируются сразу, деньги не списываются. Подходит, чтобы
смотреть вёрстку и работу кабинета.

~~~bash
cd ~/webcoding-stage/WebCoding
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python local.py
~~~

Откройте http://127.0.0.1:8080/. Если проект лежит на VPS, пробросьте порт
через туннель со своего компьютера:

~~~bash
ssh -N -L 127.0.0.1:8080:127.0.0.1:8080 user@IP
~~~

`local.py` только для отладки: никогда не ставьте его за прокси и не
открывайте наружу.

### Вариант 2. Настоящий шлюз из исходников, отдельный порт

Нужен боевой путь целиком — проверка входа, Postgres, оплата, работа с
несколькими процессами (Redis — по желанию).
Запускайте копию проекта из `~/webcoding-stage/WebCoding` со своим `.env`
и своим файлом базы, на порту, который не слушает служба. Боевую установку
в `/opt/webcoding` и её базу это не трогает.

~~~bash
cd ~/webcoding-stage/WebCoding
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
cp .env.example .env
nano .env
~~~

В `.env` обязательны `ANTHROPIC_API_KEY`, `ADMIN_TOKEN` (любая длинная
случайная строка) и `PORTAL_MODELS`. Для проверки без денежных запросов к
провайдеру хватит фиктивного ключа и `ANTHROPIC_BASE_URL=http://127.0.0.1:1`
— кнопку «Тестовый запрос» при этом не нажимайте.

~~~bash
set -a; . ./.env; set +a
.venv/bin/python -m uvicorn gateway.main:create_app --factory \
  --host 127.0.0.1 --port 18083 --proxy-headers --forwarded-allow-ips=127.0.0.1
~~~

С `--reload` процесс сам перезапускается при изменении `gateway/*.py`
(полезно для отладки API; статические файлы `frontend/` достаточно
обновить в браузере):

~~~bash
.venv/bin/python -m uvicorn gateway.main:create_app --factory \
  --host 127.0.0.1 --port 18083 --reload
~~~

Адрес `http://127.0.0.1:18083/` — сайт; кабинет — `/api/account/`, раздел
«Админка» в левом меню (виден администраторам); `/ui` — старая панель по
`ADMIN_TOKEN`; `/metrics` — метрики с заголовком `X-Admin-Token`. Снаружи
порт 18083 не открыт, с компьютера — через туннель
`ssh -N -L 127.0.0.1:18083:127.0.0.1:18083 user@IP`.

При запуске из репозитория `PORTAL_MODELS='[]'` в `.env.example` открывает
все модели, а `./gateway.db` в каталоге проекта хранит тестовые данные.
Не копируйте этот `.env` в `/etc/webcoding/`.

### Вариант 3. Боевой процесс вручную, без systemd

Бывает нужно увидеть логи настоящего процесса с боевой конфигурацией и
базой. Остановите службу (иначе порт 18081 занят), запустите шлюз в том же
виде, что и юнит, но в окне терминала, а после отладки верните службу.

~~~bash
sudo systemctl stop webcoding
sudo bash -c 'set -a; . /etc/webcoding/webcoding.env; set +a; \
  cd /opt/webcoding; exec runuser -u webcoding -- env PYTHONUNBUFFERED=1 \
  /opt/webcoding/.venv/bin/python -m uvicorn gateway.main:create_app --factory \
  --host 127.0.0.1 --port 18081 --proxy-headers --forwarded-allow-ips=127.0.0.1'
~~~

Здесь есть доступ-лог и живой вывод приложения. Остановка — `Ctrl+C`;
затем:

~~~bash
sudo systemctl start webcoding
sudo systemctl status webcoding
~~~

Для правок кода этот вариант не годится: `/opt/webcoding` принадлежит
root и предназначен только для чтения. Меняйте файлы в репозитории и
переустанавливайте через `sudo bash ops/install.sh` (раздел «Откат»).

Если нужен только просмотр логов работающей службы — она уже пишет их в
journald:

~~~bash
sudo journalctl -u webcoding -f
sudo journalctl -u webcoding --since "1 hour ago" --no-pager
~~~

---

## Откат

Отключить публикацию, не удаляя базу:

~~~bash
sudo mv /etc/nginx/conf.d/webcoding.conf /etc/nginx/conf.d/webcoding.conf.disabled
sudo nginx -t && sudo systemctl reload nginx
sudo systemctl disable --now webcoding
~~~

Полное удаление:

~~~bash
sudo systemctl disable --now webcoding
sudo rm -f /etc/systemd/system/webcoding.service
sudo rm -rf /opt/webcoding /etc/webcoding /var/lib/webcoding
sudo userdel webcoding
sudo systemctl daemon-reload
~~~

База в Postgres переживёт удаление службы — снесите её отдельно, если
нужно: `sudo -u postgres dropdb webcoding`.

---

## Частые проблемы

| Симптом | Причина | Что делать |
|---|---|---|
| `install.sh` пишет «Already exists» | осталась прошлая установка | выполните команды отката из шага 4 |
| `install.sh` пишет «Requires systemd» | VPS без systemd | другой хостинг |
| Служба не стартует, порт занят | 18081 занят | `sudo ss -ltnp \| grep 18081` |
| 401 на `/v1/models` | неверный ключ провайдера | проверьте `ANTHROPIC_API_KEY` |
| 403 от провайдера | доступ ограничен регионом | проверьте условия Anthropic |
| `ops/check.py` не находит портал | служба упала | `journalctl -u webcoding -n 50` |
| certbot не выдаёт сертификат | DNS ещё не указывает на сервер | вернитесь к шагу 6 |
| Nginx не перезагружается | ошибка в конфиге | `sudo nginx -t` покажет строку |
| Ошибка 429 на тестовый запрос | исчерпан лимит RPM | подождите минуту, в логах `key=...` |
| Платежи недоступны, 503 | `RK_MODE=off` или не заполнен `PORTAL_MODELS` | проверьте шаг 5 |
| В кабинете нет ссылки «Админка» | пользователь не администратор | назначьте его в разделе «Админка» → «Администраторы» (у другого админа) или впишите email в `ADMIN_EMAILS` |
| В кабинете нет ссылки «Админка» у назначенного админа | открыта старая версия фронтенда/кэш браузера | обновите страницу (Ctrl+F5); проверьте `frontend/assets/admin.js` в `/opt/webcoding` |
| `/portal/admin/*` отвечает 401 | нет роли администратора или сессия истекла | войдите в кабинет заново; проверьте `is_admin` у пользователя |
| Вход через `/portal/auth` с `admin: true` отвечает 403 «Нет доступа к админке» | пользователь не администратор | это служебный вход со старой формы `/ui`; в кабинете достаточно обычного входа |
| После назначения админом у пользователя нет пункта «Админка» | сессия открыта до назначения, либо кэш браузера | обновите страницу (Ctrl+F5) или перезайдите в кабинет |
| Забыт пароль администратора | смены пароля в кабинете нет | войдите по `ADMIN_TOKEN`; новый пароль задаётся вручную (команда ниже) |

Задать новый пароль пользователя вручную (для SQLite-базы по умолчанию;
для Postgres — тот же `UPDATE` через `sudo -u postgres psql -d webcoding`):

~~~bash
sudo python3 - admin@example.com 'НовыйПароль123' <<'PY'
import hashlib, secrets, sqlite3, sys
email, password = sys.argv[1].lower().strip(), sys.argv[2]
salt = secrets.token_hex(16)
digest = salt + ":" + hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 600000).hex()
db = sqlite3.connect("/var/lib/webcoding/gateway.db")
db.execute("update portal_users set password=? where email=?", (digest, email))
db.execute("delete from portal_sessions where uid=(select id from portal_users where email=?)", (email,))
db.commit()
print("updated", db.total_changes)
PY
~~~

Пароль — от 8 до 128 символов. После команды старые сессии этого
пользователя удаляются, вход нужно выполнить заново.

Журналы:

~~~bash
sudo journalctl -u webcoding -f
sudo journalctl -u webcoding --since "1 hour ago" --no-pager
~~~
