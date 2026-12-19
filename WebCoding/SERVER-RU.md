# WebCoding 2.3 · подготовка VPS

Начните с диагностики. Эта инструкция предполагает отдельную установку на Ubuntu 24.04 или Debian 12 с systemd. Действующий шлюз, существующий виртуальный хост или общая база требуют отдельного плана переноса. Не выполняйте установку поверх работающего сервиса. В этой версии серверная конфигурация лежит в ops, старые примеры deploy относятся к порту 8080.

## 1. Проверка с Windows

Откройте PowerShell в папке проекта. Замените user на имя учётной записи SSH вашего VPS. При первом подключении сверьте отпечаток ключа хоста с панелью провайдера.

~~~powershell
powershell.exe -NoProfile -File .\ops\Check-WebCoding.ps1 -Server user@185.23.239.167 -Port 22
~~~

Скрипт использует OpenSSH, читает системные сведения и сохраняет WebCoding-check-*.txt рядом с собой. Пароль вводится только в SSH. Отчёт содержит DNS и адреса слушающих портов, но не читает .env, пароли и базы. Если запуск PowerShell запрещён политикой, используйте из текущей папки запасной вариант.

~~~powershell
Get-Content .\ops\inspect.sh | ssh user@185.23.239.167 "tr -d '\015' | bash -s"
Resolve-DnsName webcoding.live
~~~

Сначала сверьте адрес VPS, ОС, свободный порт 18081 и действующие веб-сервисы. Не используйте IP из других проектов по умолчанию. При наличии панели хостинга или Caddy не устанавливайте второй веб-сервер.

## 2. Установка в отдельную папку

Передайте архив на проверенный сервер через SCP и распакуйте в новой папке под своей учётной записью. Пример из каталога с архивом

~~~powershell
scp .\WebCoding-v2.3.zip user@185.23.239.167:~/
ssh user@185.23.239.167
~~~

На Linux нужны Python 3.11 или 3.12 с venv и pip, unzip, runuser, systemd. Пример для Ubuntu с доступным apt

~~~bash
sudo apt-get install python3-venv unzip
mkdir ~/webcoding-stage-23
unzip ~/WebCoding-v2.3.zip -d ~/webcoding-stage-23
cd ~/webcoding-stage-23/WebCoding-v2.3
bash ops/inspect.sh
sudo bash ops/install.sh
sudoedit /etc/webcoding/webcoding.env
~~~

Скрипт создаёт системную учётную запись webcoding, /opt/webcoding, конфигурацию /etc/webcoding/webcoding.env со случайным ADMIN_TOKEN и службу webcoding.service. При совпадении имён установка прерывается. При сбое после создания ресурсов проверьте причину перед повторным запуском. Рабочая SQLite хранится отдельно в /var/lib/webcoding/gateway.db. Старая база не переносится.

Впишите ключ Anthropic в ANTHROPIC_API_KEY на сервере. Сохраните ADMIN_TOKEN в своём менеджере паролей. Не пересылайте секреты. Пока выбираете модели, не одобряйте заявки. Пустой список PORTAL_MODELS разрешает все модели. Для проверки доступа к провайдеру PORTAL_TEST_MODEL оставьте пустым.

~~~bash
sudo systemctl enable --now webcoding
python3 ops/check.py
sudo python3 ops/check.py --upstream
~~~

Последняя команда через локальный административный маршрут запрашивает первую страницу GET /v1/models. Проверка не создаёт сообщений. Успех подтверждает доступ к списку, но не проверяет генерацию и SSE. 401 означает проблему с ключом, 403 — ограничение доступа, 429 — лимит. При ошибке соединения проверьте сеть и системные сертификаты. Не публикуйте вывод с секретами. В файле окружения задайте PORTAL_MODELS как JSON-массив разрешённых ID в одинарных кавычках. Ограничение относится к новым ключам. Перезапустите службу после изменения настроек.

~~~bash
sudo systemctl restart webcoding
python3 ops/check.py
~~~

Админка доступна через локальный туннель. Откройте отдельное окно PowerShell, не закрывайте его во время работы.

~~~powershell
ssh -N -L 127.0.0.1:18082:127.0.0.1:18081 user@185.23.239.167
~~~

Адрес панели http://127.0.0.1:18082/ui. Рабочий шлюз слушает только 127.0.0.1:18081. Не открывайте порт 18081 в интернет.

## 3. Домен и TLS

У регистратора создайте записи A для @, www и api на 185.23.239.167, TTL 300. Если у этих имён остались записи парковки или CNAME, устраните конфликты. Сохраните почтовые записи. До выпуска сертификата дождитесь, чтобы все три имени указывали на этот VPS. Для прямого подключения A должен указывать на проверенный IPv4 сервера. При наличии AAAA настройте доступный IPv6 и соответствующие listen в Nginx до получения сертификата. Не меняйте MX или записи других доменов.

Пример только для Nginx с включённым /etc/nginx/conf.d/*.conf, доступными 80 и 443 и новым доменом. Сначала убедитесь, что для этого имени нет работающего виртуального хоста. При существующем сертификате используйте его реальные пути. Совместное использование сервера с другими проектами требует проверки действующих конфигураций.

~~~bash
sudo nginx -t
sudo nginx -T 2>/dev/null | grep -F 'webcoding.live'
~~~

Если имя уже найдено, не добавляйте второй блок. Иначе после проверки DNS и наличия Certbot

~~~bash
sudo mkdir -p /var/www/webcoding-acme
sudo test ! -e /etc/nginx/conf.d/webcoding.conf && sudo install -m 644 ops/acme.nginx /etc/nginx/conf.d/webcoding.conf
sudo nginx -t && sudo systemctl reload nginx
sudo certbot certonly --webroot -w /var/www/webcoding-acme --cert-name webcoding.live -d webcoding.live -d www.webcoding.live -d api.webcoding.live
~~~

После успешной выдачи проверьте пути сертификата в ops/webcoding.nginx. Следующий шаг открывает сайт в интернете. Выполняйте только после решения о публикации. Подтверждение email, боевые платежи и автоматическое восстановление доступа ещё не подключены.

~~~bash
sudo install -m 644 ops/webcoding.nginx /etc/nginx/conf.d/webcoding.conf
sudo nginx -t && sudo systemctl reload nginx
curl -fsS https://webcoding.live/healthz
curl -s -o /dev/null -w '%{http_code}\n' https://webcoding.live/ui
sudo certbot renew --dry-run
~~~

Дополнительно проверьте 308 для www, 401 для списка моделей без ключа и 404 для попытки открыть кабинет на поддомене API.

~~~bash
curl -I https://www.webcoding.live/
curl -i https://api.webcoding.live/v1/models
curl -i https://api.webcoding.live/portal/me
~~~

Ожидаются status ok и 404 для /ui. Убедитесь, что после продления сертификата Nginx перечитывает его. Для отката новой установки без удаления базы отключите только созданную здесь конфигурацию и службу.

~~~bash
sudo mv /etc/nginx/conf.d/webcoding.conf /etc/nginx/conf.d/webcoding.conf.disabled
sudo nginx -t && sudo systemctl reload nginx
sudo systemctl disable --now webcoding
~~~

После установки пройдите требования к боевой эксплуатации из PROD-RU.md: Postgres вместо SQLite, Redis при нескольких воркерах, резервное копирование с проверкой восстановления, мониторинг очереди usage и чек-лист приёмки перед приёмом платежей.
