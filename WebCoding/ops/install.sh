#!/usr/bin/env bash
# New, isolated installation only. Does not change the public web server.
set -euo pipefail
cd "$(dirname "$0")/.."
[[ $EUID -eq 0 ]] || { echo 'Run with sudo'; exit 1; }
[[ -d /run/systemd/system ]] || { echo 'Requires systemd'; exit 1; }
python3 -c 'import sys,venv,ensurepip,socket;assert sys.version_info>=(3,11);socket.socket().bind(("127.0.0.1",18081))'
for f in /opt/webcoding /etc/webcoding /etc/systemd/system/webcoding.service /var/lib/webcoding; do
  if [[ -e "$f" || -L "$f" ]]; then echo "Already exists: $f. Nothing overwritten."; exit 1; fi
done
if id webcoding &>/dev/null || getent group webcoding >/dev/null || systemctl cat webcoding.service &>/dev/null; then
  echo 'Existing account, group or unit. Aborting.'; exit 1
fi
useradd --system --user-group --home-dir /var/lib/webcoding --no-create-home --shell /usr/sbin/nologin webcoding
install -d -m 755 /opt/webcoding
install -d -m 700 /etc/webcoding
cp -R gateway frontend requirements.txt /opt/webcoding/
chown -R root:root /opt/webcoding
chmod -R u=rwX,go=rX /opt/webcoding
install -d -o webcoding -g webcoding /opt/webcoding/.venv
runuser -u webcoding -- python3 -m venv /opt/webcoding/.venv
runuser -u webcoding -- /opt/webcoding/.venv/bin/python -m pip install --no-cache-dir -r /opt/webcoding/requirements.txt
chown -R root:root /opt/webcoding/.venv
umask 077
python3 - <<'PY'
import secrets
with open('/etc/webcoding/webcoding.env','x') as out:
    print('ADMIN_TOKEN='+secrets.token_urlsafe(48),file=out)
    print('ANTHROPIC_API_KEY=',file=out)
    print('DATABASE_URL=sqlite+aiosqlite:////var/lib/webcoding/gateway.db',file=out)
    # Один воркер: Redis не нужен, лимиты считаются в памяти процесса.
    # Для нескольких воркеров укажите REDIS_URL, иначе лимиты умножатся на их число.
    print('# REDIS_URL=redis://127.0.0.1:6379/0',file=out)
    # Число воркеров. Больше одного требует REDIS_URL, иначе лимиты умножатся.
    print('WEB_CODING_WORKERS=1',file=out)
    print("PORTAL_MODELS='[]'",file=out)
    print('PORTAL_TEST_MODEL=',file=out)
PY
cat ops/seller.env.example >> /etc/webcoding/webcoding.env
install -m 644 ops/webcoding.service /etc/systemd/system/webcoding.service
systemctl daemon-reload
echo 'Set ANTHROPIC_API_KEY and allowed models with sudoedit /etc/webcoding/webcoding.env'
echo 'Then: sudo systemctl enable --now webcoding'
