#!/usr/bin/env bash
# Тестовый HTTP-проброс: http://SERVER_IP/gw/...  ->  127.0.0.1:8080/...
# Запуск: sudo ./deploy/gw-http.sh [SERVER_IP] [ADMIN_IP]
# ADMIN_IP: если задан, /gw/admin и /gw/metrics открыты только с него.
set -euo pipefail
IP="${1:-80.190.84.105}"; ADMIN_IP="${2:-}"; UPSTREAM="${UPSTREAM:-127.0.0.1:8080}"
CONF=/etc/nginx/conf.d/claude-gateway-http.conf
ACL=""; [ -n "$ADMIN_IP" ] && ACL="allow $ADMIN_IP; allow 127.0.0.1; deny all;"

cat > "$CONF" <<CONF_EOF
limit_req_zone \$binary_remote_addr zone=gwhttp_ip:10m rate=20r/s;

server {
    listen 80;
    server_name $IP;
    client_max_body_size 32m;

    location = /gw  { return 301 /gw/ui; }
    location = /gw/ { return 302 /gw/ui; }

    # админка и метрики (regex-location приоритетнее префиксного)
    location ~ ^/gw/(admin|metrics) {
        $ACL
        rewrite ^/gw/(.*)\$ /\$1 break;
        proxy_pass http://$UPSTREAM;
        proxy_set_header Host \$host;
    }

    location /gw/ {
        limit_req zone=gwhttp_ip burst=40 nodelay;
        proxy_pass http://$UPSTREAM/;
        proxy_http_version 1.1;
        proxy_set_header Connection "";
        proxy_set_header Host \$host;
        proxy_set_header X-Forwarded-For \$remote_addr;
        proxy_buffering off;            # стриминг SSE
        proxy_request_buffering off;
        proxy_read_timeout 600s;
        proxy_send_timeout 600s;
    }
}
CONF_EOF

nginx -t
systemctl reload nginx 2>/dev/null || nginx -s reload 2>/dev/null || nginx
echo "Готово: http://$IP/gw/ui   (API: http://$IP/gw/v1/messages)"
[ -z "$ADMIN_IP" ] && echo "ВНИМАНИЕ: ADMIN_IP не задан, /gw/admin открыт всем (только по токену, без шифрования)."
exit 0
