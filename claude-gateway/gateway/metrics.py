from prometheus_client import Counter, Histogram

REQUESTS = Counter("gateway_requests_total", "Запросы к шлюзу", ["team", "model", "status"])
TOKENS = Counter("gateway_tokens_total", "Токены", ["team", "model", "kind"])
LATENCY = Histogram(
    "gateway_request_seconds", "Длительность запроса целиком", ["model"],
    buckets=(0.5, 1, 2, 5, 10, 20, 30, 60, 120, 300, 600),
)
