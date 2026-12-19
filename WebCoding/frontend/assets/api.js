// Все сетевые операции интерфейса проходят через этот адаптер.
const cfg = window.CLOUD;
const base = (cfg.gateway || location.origin).replace(/\/+$/, "");
const apiBase = (cfg.apiBase || location.origin).replace(/\/+$/, "");

function requestFor(action, data) {
  const path = cfg.routes[action];
  if (!path) throw Error("Не настроен маршрут " + action);
  return { path, method: "POST", data };
}

function normalize(action, result) {
  // Здесь можно преобразовать поля и единицы измерения вашего бэкенда.
  if (action === "me" && !result?.email) return {};
  return result;
}

async function post(action, data = {}, key = "") {
  const gateway = action.startsWith("v1/");
  const req = requestFor(action, data);
  const headers = { "Content-Type": "application/json" };
  if (!gateway) headers["x-cloud-client"] = "portal";
  if (gateway) {
    if (!key) throw Error("Требуется ключ");
    headers["x-api-key"] = key;
  }
  const response = await fetch((gateway ? base : apiBase) + req.path, {
    method: req.method,
    credentials: gateway ? "omit" : "include",
    headers,
    redirect: "error",
    cache: "no-store",
    body: req.method === "GET" ? undefined : JSON.stringify(req.data),
  });
  if (action === "me" && response.status === 401) return {};
  const body = await response.text();
  let result = {};
  if (body) {
    try {
      result = JSON.parse(body);
    } catch {
      throw Error(
        "Ожидался JSON. Проверьте маршрут " +
          req.path +
          " (HTTP " +
          response.status +
          ")",
      );
    }
  }
  if (!response.ok)
    throw Error(
      result?.error?.message || result?.message || "HTTP " + response.status,
    );
  return normalize(action, result);
}
