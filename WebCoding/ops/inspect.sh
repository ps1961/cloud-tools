#!/usr/bin/env bash
# Read-only. No sudo, no credential files, no client records.
set -u
domain=webcoding.live
echo '=== WebCoding preflight ==='
grep '^PRETTY_NAME=' /etc/os-release 2>/dev/null || echo 'OS unknown'
uname -m
printf 'Python: '; python3 --version || true
python3 -c 'import venv,ensurepip;print("venv: OK")' 2>/dev/null || echo 'venv: unavailable'
printf 'PID 1: '; ps -p 1 -o comm=
df -h / | tail -1
for cmd in nginx caddy apache2 certbot docker; do
  command -v "$cmd" || echo "$cmd not in PATH"
done
if command -v systemctl >/dev/null; then
  for s in nginx caddy apache2 webcoding claude-gateway; do
    printf '%s: ' "$s"; systemctl is-active "$s" 2>/dev/null || true
  done
fi
echo 'Listening TCP ports (80/443/8080/18081 only):'
if command -v ss >/dev/null; then
  ss -H -ltn | awk '$4 ~ /:(80|443|8080|18081)$/ {print $4}'
else echo 'ss unavailable'; fi
for f in /opt/webcoding /etc/webcoding /etc/systemd/system/webcoding.service /etc/nginx/conf.d/webcoding.conf /var/lib/webcoding; do
  if test -e "$f"; then echo "Already exists: $f"; fi
done
for name in "$domain" "www.$domain" "api.$domain"; do
echo "DNS: $name (expected 185.23.239.167)" 
getent ahosts "$name" | awk '{print $1}' | sort -u
done
echo '=== end ==='
