// Админ-раздел кабинета. Доступен только пользователям с ролью администратора:
// пункт меню не рисуется для остальных, а API /portal/admin/* отвечает 401.
async function admFetch(path, opts = {}) {
  const r = await fetch("/portal" + path, {
    credentials: "include",
    cache: "no-store",
    ...opts,
    headers: {
      "Content-Type": "application/json",
      "x-cloud-client": "portal",
      ...(opts.headers || {}),
    },
  });
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw Error(d.error?.message || "HTTP " + r.status);
  return d;
}
const admFmt = (n) =>
  n == null ? "без лимита" : Number(n).toLocaleString("ru-RU");
const admBar = (u, l) =>
  l == null
    ? admFmt(u) + " <small>/ без лимита</small>"
    : '<progress value="' +
      Math.min(u, l) +
      '" max="' +
      l +
      '"></progress><small>' +
      admFmt(u) +
      " / " +
      admFmt(l) +
      "</small>";
const admStat = (k, v) =>
  '<div class="pane"><small>' + k + "</small><h3>" + v + "</h3></div>";

async function renderAdmin(rev) {
  $("body").innerHTML = '<div class="pane table"><p class="hint">Загрузка…</p></div>';
  let info, keys, usage, orders, bills, users, secrets;
  try {
    [info, keys, usage, orders, bills, users, secrets] = await Promise.all([
      admFetch("/admin/info"),
      admFetch("/admin/keys"),
      admFetch("/admin/usage?days=30"),
      admFetch("/admin/requests"),
      admFetch("/admin/payments"),
      admFetch("/admin/users"),
      admFetch("/admin/settings"),
    ]);
  } catch (e) {
    if (rev !== seq) return;
    $("body").innerHTML =
      '<div class="pane"><h3>Нет доступа</h3><p>' + esc(e.message) + "</p></div>";
    return;
  }
  if (rev !== seq) return;
  const tariffs = ["Пробный", "PRO", "MAX", "ULTRA"];
  $("body").innerHTML =
    '<div class="stats">' +
    admStat("Ключей (активных)", info.keys_total + " (" + info.keys_active + ")") +
    admStat("База", esc(info.database)) +
    admStat("Redis", info.redis ? "да" : "нет") +
    admStat("Окно лимита", info.window_hours + " ч") +
    admStat("Потолок max_tokens", admFmt(info.max_tokens_cap)) +
    admStat("Очередь usage", info.usage_queue) +
    "</div>" +
    '<div class="pane table"><h3>Заявки на подписку</h3><div id="admOrders"></div></div>' +
    '<div class="pane table"><h3>Последние платежи</h3><div id="admPayments"></div></div>' +
    '<div class="pane table"><h3>Ключи</h3><div id="admKeys"></div></div>' +
    '<div class="pane table"><h3>Расход по ключам и моделям <small>30 дней</small></h3><div id="admUsage"></div></div>' +
    '<div class="pane table"><h3>Новый ключ</h3><div class="row adm-row">' +
    '<input id="admName" placeholder="name (напр. user-4821)" maxlength="100">' +
    '<input id="admTeam" placeholder="team" value="default">' +
    '<input id="admRpm" placeholder="rpm" type="number" min="1">' +
    '<input id="admMonth" placeholder="лимит токенов/мес" type="number" min="1">' +
    '<input id="admWindow" placeholder="лимит токенов/окно" type="number" min="1">' +
    '<button id="admMk">Создать</button></div><div id="admNewKey"></div></div>' +
    '<div class="pane table"><h3>Ключи доступа</h3>' +
    '<p class="hint">Значения хранятся в базе и не показываются целиком. Если очистить ключ, снова действует значение из файла окружения.</p>' +
    '<div class="row adm-row"><b style="flex:1 1 100%">Ключ Claude Platform (ANTHROPIC_API_KEY)</b>' +
    '<span id="admProvState" style="flex:1 1 100%"></span>' +
    '<input id="admProv" type="password" placeholder="sk-ant-api03-..." autocomplete="off">' +
    '<button id="admProvSet">Сохранить</button>' +
    '<button id="admProvClear" class="light">Вернуть из env</button></div>' +
    '<div class="row adm-row"><b style="flex:1 1 100%">Админский токен (ADMIN_TOKEN)</b>' +
    '<span id="admTokState" style="flex:1 1 100%"></span>' +
    '<input id="admTok" type="password" placeholder="новый токен, от 16 символов" autocomplete="off">' +
    '<button id="admTokSet">Сохранить</button>' +
    '<button id="admTokClear" class="light">Вернуть из env</button></div>' +
    '<div class="row adm-row"><b style="flex:1 1 100%">Адрес API провайдера (ANTHROPIC_BASE_URL)</b>' +
    '<span id="admBaseState" style="flex:1 1 100%"></span>' +
    '<input id="admBase" type="url" placeholder="https://api.anthropic.com" autocomplete="off" style="min-width:260px">' +
    '<button id="admBaseSet">Сохранить</button>' +
    '<button id="admBaseClear" class="light">Вернуть из env</button></div>' +
    '<div class="row"><button id="admCheckUp">Проверить подключение к провайдеру</button></div>' +
    '<div id="admSecMsg"></div></div>' +
    '<div class="pane table"><h3>Администраторы</h3><p class="hint">Доступ к админке получают зарегистрированные пользователи. Войдя в кабинет, администратор увидит этот раздел в меню.</p><div id="admUsers"></div></div>';

  $("admOrders").innerHTML = table(
    ["Email", "Тариф", "Действие"],
    orders.map((o, n) => [
      esc(o.email),
      esc(o.tariff),
      '<button class="link" data-n="' +
        n +
        '" data-action="approve">Активировать</button> <button class="link danger" data-n="' +
        n +
        '" data-action="reject">Отклонить</button>',
    ]),
    "Заявок нет",
  );
  $("admOrders")
    .querySelectorAll("button")
    .forEach((btn) => {
      btn.onclick = async () => {
        const o = orders[btn.dataset.n];
        if (!confirm(btn.textContent + " · " + o.email + " · " + o.tariff + "?"))
          return;
        try {
          await admFetch("/admin/requests/" + o.ticket + "/" + btn.dataset.action, {
            method: "POST",
            body: "{}",
          });
          panel();
        } catch (e) {
          alert(e.message);
        }
      };
    });

  $("admPayments").innerHTML = table(
    ["Дата, МСК", "Счёт", "Email", "Тариф", "₽", "Режим", "Статус"],
    bills.map((r) => [
      date(Date.parse(r.date), true),
      esc(r.number),
      esc(r.email),
      esc(r.tariff),
      fmt(r.amount),
      esc(r.mode),
      esc(r.state),
    ]),
    "Платежей нет",
  );

  $("admKeys").innerHTML = table(
    ["id", "name", "team", "префикс", "rpm", "месяц", "окно", "модели", "статус", ""],
    keys.map((r) => [
      r.id,
      esc(r.name),
      esc(r.team),
      "<code>" + esc(r.key_prefix) + "…</code>",
      r.rpm,
      admBar(r.used_this_month, r.monthly_token_limit),
      admBar(r.window_used, r.window_token_limit),
      r.allowed_models ? esc(r.allowed_models.join(", ")) : "<small>все</small>",
      r.active ? "активен" : '<span class="danger">отозван</span>',
      r.active
        ? '<button class="link danger" data-id="' + r.id + '">Отозвать</button>'
        : "",
    ]),
    "Ключей нет",
  );
  $("admKeys")
    .querySelectorAll("button[data-id]")
    .forEach((b) => {
      b.onclick = async () => {
        if (!confirm("Отозвать ключ " + b.dataset.id + "?")) return;
        try {
          await admFetch("/admin/keys/" + b.dataset.id, { method: "DELETE" });
          panel();
        } catch (e) {
          alert(e.message);
        }
      };
    });

  $("admUsage").innerHTML = table(
    ["ключ", "team", "модель", "запросов", "input", "output"],
    usage.map((r) => [
      esc(r.key_name),
      esc(r.team),
      esc(r.model),
      fmt(r.requests),
      fmt(r.input_tokens),
      fmt(r.output_tokens),
    ]),
    "Данных нет",
  );

  $("admMk").onclick = async () => {
    const num = (v) => (v === "" ? null : Number(v));
    try {
      const r = await admFetch("/admin/keys", {
        method: "POST",
        body: JSON.stringify({
          name: $("admName").value,
          team: $("admTeam").value || "default",
          rpm: num($("admRpm").value),
          monthly_token_limit: num($("admMonth").value),
          window_token_limit: num($("admWindow").value),
        }),
      });
      panel();
      show(
        "Ключ создан",
        '<p>Ключ показывается один раз, сохраните его сейчас.</p><code class="secret">' +
          esc(r.key) +
          "</code>",
      );
    } catch (e) {
      $("admNewKey").innerHTML = '<p class="danger">Ошибка: ' + esc(e.message) + "</p>";
    }
  };

  const showSecret = (s) => {
    $("admProvState").innerHTML =
      "Ключ провайдера: " +
      (s.provider.set
        ? "<code>" + esc(s.provider.preview) + "</code> · источник: " +
          (s.provider.source === "db" ? "база (админка)" : "файл окружения") +
          (s.provider.updated_at ? " · изменён " + date(s.provider.updated_at, true) + " МСК" : "")
        : "<span class='danger'>не задан</span>");
    $("admBaseState").innerHTML =
      "Адрес API: <code>" + esc(s.base_url.value) + "</code> · источник — " +
      (s.base_url.source === "db" ? "база (админка)" : "файл окружения") +
      (s.base_url.is_default ? " (прямой Anthropic)" : " (прокси)") +
      (s.base_url.updated_at ? " · изменён " + date(s.base_url.updated_at, true) + " МСК" : "");
    $("admTokState").innerHTML =
      "ADMIN_TOKEN: источник — " +
      (s.admin_token.source === "db" ? "база (админка)" : "файл окружения") +
      (s.admin_token.updated_at ? " · изменён " + date(s.admin_token.updated_at, true) + " МСК" : "") +
      ". После смены токена старый перестаёт работать (при нескольких воркерах — в пределах нескольких секунд).";
  };
  showSecret(secrets);
  const secCall = async (path, opts, okMsg) => {
    $("admSecMsg").innerHTML = "";
    try {
      const s = await admFetch(path, opts);
      showSecret(s);
      $("admSecMsg").innerHTML = '<p class="hint">' + okMsg + "</p>";
    } catch (e) {
      $("admSecMsg").innerHTML = '<p class="danger">Ошибка: ' + esc(e.message) + "</p>";
    }
  };
  $("admProvSet").onclick = async () => {
    const v = $("admProv").value.trim();
    if (!v) return;
    $("admProv").value = "";
    await secCall("/admin/settings/provider", { method: "POST", body: JSON.stringify({ value: v }) }, "Ключ провайдера сохранён.");
  };
  $("admProvClear").onclick = async () => {
    if (!confirm("Убрать ключ провайдера из базы и вернуть значение из файла окружения?")) return;
    await secCall("/admin/settings/provider", { method: "DELETE" }, "Ключ провайдера снова берётся из файла окружения.");
  };
  $("admBaseSet").onclick = async () => {
    const v = $("admBase").value.trim();
    if (!v) return;
    $("admBase").value = "";
    await secCall("/admin/settings/base-url", { method: "POST", body: JSON.stringify({ value: v }) }, "Адрес API сохранён. Проверьте подключение к провайдеру.");
  };
  $("admBaseClear").onclick = async () => {
    if (!confirm("Убрать адрес API из базы и вернуть значение из файла окружения?")) return;
    await secCall("/admin/settings/base-url", { method: "DELETE" }, "Адрес API снова берётся из файла окружения.");
  };
  $("admCheckUp").onclick = async () => {
    $("admSecMsg").innerHTML = "<p class='hint'>Проверяю…</p>";
    try {
      const r = await admFetch("/admin/check-upstream");
      if (r.ok) {
        $("admSecMsg").innerHTML =
          "<p class='hint'>Провайдер доступен: <code>" + esc(r.upstream || "") + "</code>, моделей: " +
          (r.models || []).length + ". " +
          (r.models ? "Доступные модели: " + esc(r.models.slice(0, 12).join(", ")) + (r.models.length > 12 ? " …" : "") : "") +
          "</p>";
      } else {
        $("admSecMsg").innerHTML =
          "<p class='danger'>Провайдер недоступен: " +
          esc(r.provider_status ? "HTTP " + r.provider_status : r.reason || "нет ответа") +
          (r.upstream ? " · " + esc(r.upstream) : "") + "</p>";
      }
    } catch (e) {
      $("admSecMsg").innerHTML = "<p class='danger'>Ошибка: " + esc(e.message) + "</p>";
    }
  };
  $("admTokSet").onclick = async () => {
    const v = $("admTok").value.trim();
    if (!v) return;
    $("admTok").value = "";
    await secCall("/admin/settings/admin-token", { method: "POST", body: JSON.stringify({ value: v }) }, "Новый ADMIN_TOKEN сохранён. Старый токен больше не работает (при нескольких воркерах — в пределах нескольких секунд).");
  };
  $("admTokClear").onclick = async () => {
    if (!confirm("Убрать ADMIN_TOKEN из базы и вернуть значение из файла окружения?")) return;
    await secCall("/admin/settings/admin-token", { method: "DELETE" }, "ADMIN_TOKEN снова берётся из файла окружения.");
  };

  $("admUsers").innerHTML = table(
    ["Email", "Тариф", "Подписка", "Администратор", ""],
    users.map((r) => [
      esc(r.email),
      r.plan >= 0 ? tariffs[r.plan] : "—",
      r.active ? "активна" : "—",
      r.is_admin ? "да" : "нет",
      '<button class="link" data-email="' +
        esc(r.email) +
        '" data-admin="' +
        (r.is_admin ? "0" : "1") +
        '">' +
        (r.is_admin ? "Снять админа" : "Сделать админом") +
        "</button>",
    ]),
    "Пользователей нет",
  );
  $("admUsers")
    .querySelectorAll("button[data-email]")
    .forEach((btn) => {
      btn.onclick = async () => {
        const make = btn.dataset.admin === "1";
        if (
          !confirm(
            (make ? "Выдать доступ к админке " : "Снять доступ к админке ") +
              btn.dataset.email +
              "?",
          )
        )
          return;
        try {
          await admFetch("/admin/admins", {
            method: "POST",
            body: JSON.stringify({ email: btn.dataset.email, admin: make }),
          });
          panel();
        } catch (e) {
          alert(e.message);
        }
      };
    });
}
