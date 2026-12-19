#!/usr/bin/env bash
# Управление шлюзом через screen: ./gateway.sh {start|stop|restart|status|attach|logs}
set -u
cd "$(dirname "$(readlink -f "$0")")"

# Настройки можно задать в .env или в окружении
if [ -f .env ]; then set -a; . ./.env; set +a; fi
NAME="${SCREEN_NAME:-claude-gateway}"
HOST="${HOST:-127.0.0.1}"   # наружу выставляет только reverse proxy
PORT="${PORT:-8080}"
WORKERS="${WORKERS:-1}"            # >1 только вместе с REDIS_URL, иначе лимиты считаются раздельно
LOG_FILE="${LOG_FILE:-logs/gateway.log}"
VENV="${VENV:-.venv}"

is_running() { screen -ls 2>/dev/null | grep -q "[0-9]\.${NAME}[[:space:]]"; }
proc_alive() { pgrep -f "gateway.main:create_app.*--port ${PORT}" >/dev/null 2>&1; }

start() {
  command -v screen >/dev/null || { echo "screen не установлен: sudo apt install screen"; exit 1; }
  [ -f .env ] || { echo "Нет .env: cp .env.example .env и заполните ключи"; exit 1; }
  if is_running; then echo "Уже запущен в screen '$NAME' (./gateway.sh attach)"; exit 0; fi

  if [ ! -d "$VENV" ]; then
    echo "Создаю виртуальное окружение $VENV ..."
    python3 -m venv "$VENV" || exit 1
  fi
  "$VENV/bin/pip" install -q -r requirements.txt || exit 1
  mkdir -p "$(dirname "$LOG_FILE")"

  # Вывод идёт и в консоль screen, и в файл лога. После остановки uvicorn окно
  # остаётся открытым, чтобы можно было прочитать причину падения.
  screen -U -dmS "$NAME" bash -c "
    cd '$PWD'
    export PYTHONUNBUFFERED=1
    echo \"[\$(date '+%F %T')] gateway start: screen=$NAME port=$PORT\" | tee -a '$LOG_FILE'
    '$VENV/bin/uvicorn' gateway.main:create_app --factory --host '$HOST' --port '$PORT' \
        --workers '$WORKERS' --proxy-headers 2>&1 | tee -a '$LOG_FILE'
    echo \"[\$(date '+%F %T')] gateway stopped (exit code \${PIPESTATUS[0]})\" | tee -a '$LOG_FILE'
    exec bash
  "
  sleep 2
  if is_running; then
    echo "Запущен: screen '$NAME', порт $PORT, лог $LOG_FILE"
    echo "Консоль: ./gateway.sh attach   (выйти без остановки: Ctrl+A, затем D)"
  else
    echo "Не удалось запустить, смотрите $LOG_FILE"; exit 1
  fi
}

stop() {
  if ! is_running; then echo "Не запущен"; return 0; fi
  # Ctrl+C: корректное завершение, оставшиеся записи usage сбросятся в БД
  screen -S "$NAME" -X stuff $'\003'
  for _ in $(seq 1 20); do proc_alive || break; sleep 0.5; done
  screen -S "$NAME" -X quit
  echo "Остановлен"
}

status() {
  if is_running; then
    echo "screen '$NAME': запущен"
    if command -v curl >/dev/null && curl -fsS "http://127.0.0.1:${PORT}/healthz" >/dev/null 2>&1; then
      echo "healthz: ok (порт $PORT)"
    else
      echo "healthz: нет ответа (шлюз упал или ещё стартует, смотрите ./gateway.sh logs)"
    fi
  else
    echo "screen '$NAME': не запущен"; return 1
  fi
}

case "${1:-}" in
  start)   start ;;
  stop)    stop ;;
  restart) stop; start ;;
  status)  status ;;
  attach)  is_running && exec screen -r "$NAME" || { echo "Не запущен"; exit 1; } ;;
  logs)    exec tail -n "${2:-100}" -F "$LOG_FILE" ;;
  *) echo "Использование: $0 {start|stop|restart|status|attach|logs [строк]}"; exit 1 ;;
esac
