const plans = cfg.plans,
  $ = (id) => document.getElementById(id),
  fmt = (n) => n.toLocaleString("ru-RU"),
  apiPage = location.pathname.includes("claude-code");
if (cfg.demo)
  document.querySelector(".badge").lastChild.textContent =
    " Локально · Без списаний";
const icons = [
  '<path fill="#3275ff" d="M1 4h3V2h10v2h2v10h-2v2H4v-2H1Z"/><path fill="white" d="M4 5h2v2h2v2H6v2H4V9h2V7H4Zm5 5h4v2H9Z"/>',
  '<path fill="#ff9214" d="M9 0h5v3h-2v3h4v2h-2v2h-2v2h-2v2H8v2H5v-5H1V9h2V7h2V5h2V3h2Z"/><path fill="#ffdc36" d="M10 1h2v2h-2v4h4v1h-2v2h-2v2H8v2H7V9H3V8h2V6h2V4h2V2h1Z"/>',
  '<path fill="#8545fa" d="M1 5h2V3h2V1h8v2h2v2h2v3h-2v2h-2v2h-2v2H9v2H7v-2H6v-2H4v-2H2V8H1Z"/><path fill="#c6a9ff" d="M5 3h7v2h2v1H3V5h2Zm1 5h5v2H9v3H8v-3H6Z"/><path fill="white" d="M6 3h3v2H6Z"/>',
];
$("cards").innerHTML = plans
  .slice(1)
  .map(
    ([name, c, f, w], i) =>
      '<article class="card ' +
      (i === 1 ? "hot" : "") +
      '"><div class="row"><div class="name"><svg viewBox="0 0 18 17">' +
      icons[i] +
      "</svg>" +
      name +
      "</div>" +
      (i === 1 ? '<span class="tag">Лимиты ×4</span>' : "") +
      "</div><p>" +
      [
        "Для первых проектов",
        "Для ежедневной работы",
        "Для интенсивной разработки",
      ][i] +
      '</p><div class="price">' +
      fmt(c) +
      ' ₽ <small>/ 30 дней</small></div><button onclick="buy(' +
      (i + 1) +
      ')">Выбрать ' +
      name +
      " →</button><ul><li>" +
      fmt(f) +
      " запросов за 5 часов</li><li>" +
      fmt(w) +
      " запросов за неделю</li><li>Claude через Anthropic API</li><li>" +
      (i === 2 ? "До 10 API-ключей" : "1 API-ключ") +
      "</li></ul></article>",
  )
  .join("");
if (apiPage) {
  document.querySelector("h1").innerHTML =
    "API для ботов<br><span>и приложений</span>";
  $("lead").textContent =
    "Подключайте Claude через Anthropic API из своего кода через единый шлюз.";
  $("how").innerHTML =
    '<h2>Подписка или API?</h2><p>Для работы в редакторе используйте <a class="link" href="/api#connect">инструкцию для клиентов</a>. Для своего бота или сервиса отправляйте HTTP-запросы с сервера. Ключи одного аккаунта расходуют общий лимит.</p>';
}
const docs = [
  [
    "Claude Code",
    "~/.claude/settings.json",
    JSON.stringify(
      { env: { ANTHROPIC_BASE_URL: base, ANTHROPIC_API_KEY: "ВАШ_КЛЮЧ" } },
      null,
      2,
    ),
    "Добавьте переменные в env и перезапустите Claude Code. Укажите адрес без /v1.",
  ],
  [
    "API",
    "Пример для консоли браузера на этой странице",
    "await fetch('" +
      base +
      "/v1/messages', {\n  method: 'POST',\n  headers: {'x-api-key': 'ВАШ_КЛЮЧ', 'Content-Type': 'application/json'},\n  body: JSON.stringify({model: '" +
      (cfg.testModel || "MODEL_ID") +
      "', max_tokens: 100,\n    messages: [{role:'user', content:'Привет'}]})\n}).then(r => r.json())",
    "POST /v1/messages принимает формат Anthropic. Список моделей — GET /v1/models. Вместо MODEL_ID укажите доступную модель.",
  ],
];
function tab(i) {
  $("tabs").innerHTML = docs
    .map(
      (d, k) =>
        '<button class="' +
        (k === i ? "" : "light") +
        '" onclick="tab(' +
        k +
        ')">' +
        d[0] +
        "</button>",
    )
    .join("");
  $("guide").innerHTML =
    '<div class="row"><b>' +
    docs[i][1] +
    '</b><button class="link" onclick="copyText(this,' +
    i +
    ')">Копировать</button></div><pre></pre><p>' +
    docs[i][3] +
    "</p><p>Подключайте клиенты с поддержкой Anthropic Messages. В локальном режиме ответы имитируются.</p>";
  document.querySelector("pre").textContent = docs[i][2];
}
tab(apiPage ? 1 : 0);
async function copyText(el, i) {
  try {
    await navigator.clipboard.writeText(i === undefined ? secret : docs[i][2]);
    el.textContent = "Скопировано";
  } catch {
    el.textContent = "Выделите текст вручную";
  }
}
let me = {},
  pending = null,
  secret = "";
const m = $("modal");
function show(title, html) {
  m.innerHTML =
    '<button class="x" aria-label="Закрыть" onclick="m.close()">×</button><h3>' +
    title +
    "</h3>" +
    html +
    '<div role="alert" id="err"></div>';
  if (!m.open) m.showModal();
}
m.onclose = () => {
  pending = null;
  secret = "";
};
function limits() {
  show(
    "Как работают лимиты",
    "<p>Запрос учитывается в двух окнах одновременно — за последние 5 часов и 7 дней. Когда одно из них заполнится, новые обращения временно недоступны.</p><p>Например, на PRO после 500 запросов за час первый слот освободится через 5 часов после самого раннего запроса, если недельный лимит ещё не исчерпан.</p><p>На пробном тарифе доступны 40 запросов всего. Все ключи используют одну квоту.</p>",
  );
}
window.onunhandledrejection = (e) => {
  if (!m.open) show("Ошибка", "");
  $("err").textContent = e.reason.message || "Попробуйте ещё раз";
};
async function refresh() {
  me = await post("me");
  $("login").textContent = me.email ? me.email[0].toUpperCase() : "Войти ↗";
  $("login").classList.toggle("avatar", !!me.email);
  document.querySelector(".register").hidden = !!me.email;
  $("emailText").textContent = me.email || "";
}
function enter() {
  pending = null;
  if (me.email) $("profile").hidden = !$("profile").hidden;
  else auth(false);
}
function buy(i) {
  pending = i;
  me.email ? pay() : auth(true);
}
function auth(reg) {
  show(
    reg ? "Создать аккаунт" : "Войти в кабинет",
    (cfg.demo
      ? "<p>Демоверсия · Используйте тестовый адрес и отдельный пароль.</p>"
      : "") +
      '<form id="form"><input type="email" autocomplete="email" placeholder="Электронная почта" required maxlength="254"><input type="password" autocomplete="' +
      (reg ? "new-password" : "current-password") +
      '" placeholder="Пароль от 8 символов" minlength="8" maxlength="128" required><p><a href="/privacy" target="_blank" rel="noopener">Политика обработки персональных данных ↗</a></p><button>' +
      (reg ? "Зарегистрироваться" : "Войти") +
      '</button></form><button class="link" onclick="auth(' +
      !reg +
      ')">' +
      (reg ? "Уже есть аккаунт? Войти" : "Создать аккаунт") +
      "</button>",
  );
  $("form").onsubmit = async (e) => {
    e.preventDefault();
    const f = e.target;
    f.querySelector("button").disabled = true;
    try {
      await post("auth", {
        email: f[0].value,
        pass: f[1].value,
        register: reg,
      });
    } finally {
      f.querySelector("button").disabled = false;
    }
    await refresh();
    pending === null ? account() : pay();
  };
}
function pay() {
  const [name, price, f, w] = plans[pending],
    c = me.quotes?.[pending] ?? price;
  show(
    name + " · " + fmt(c) + " ₽",
    "<p>" +
      (pending
        ? fmt(f) +
          " запросов за 5 часов, " +
          fmt(w) +
          " за неделю. Доступ на 30 дней."
        : "40 запросов на 30 дней. Доступен один раз.") +
      "</p>" +
      (cfg.demo ? "<p>Тестовая оплата. Деньги не списываются.</p>" : "") +
      "" +
      (me.active && pending === me.plan
        ? "<p>Текущий срок продлится на 30 дней. Расход сохранится.</p>"
        : me.active
          ? "<p>Новый тариф заменит текущий. Расход сохранится. При переходе с ULTRA останется только первый ключ.</p>"
          : "") +
      '<p><a target="_blank" rel="noopener" href="/refund">Оплата и возврат ↗</a> · <a target="_blank" rel="noopener" href="/privacy">Обработка данных ↗</a></p>' +
      (cfg.payment !== "off"
        ? (cfg.payment==="test" ? "<p>Тест Робокассы. Списания и активации не будет.</p>" : "<p>Разовый платёж без автопродления. Email будет передан Робокассе.</p>") +
          '<label class="accept"><input type="checkbox" id="accept">Принимаю условия <a href="/offer" rel="noopener" target="_blank">публичной оферты ↗</a></label>'
        : cfg.demo ? "" : "<p>Заявка заменит предыдущую. Активация после подтверждения администратором.</p>") +
      '<button onclick="checkout(this)">' +
      (cfg.demo ? "Активировать в демо" : cfg.payment==="test" ? "Проверить оплату" : cfg.payment==="live" ? "Оплатить через Робокассу" : "Отправить заявку") +
      "</button>",
  );
}
async function checkout(el) {
  if(cfg.payment!=="off" && !$("accept")?.checked) return alert("Примите условия оферты для оплаты.");
  el.disabled = true;
  try {
    const result = await post("checkout", { plan: pending, agreement: cfg.agreement });
    if(result.fields){
      const form=document.createElement("form");
      form.method="POST";
      form.action="https://auth.robokassa.ru/Merchant/Index.aspx";
      for(const [name,value] of Object.entries(result.fields)){
        const field=document.createElement("input");
        Object.assign(field,{type:"hidden",name,value});
        form.append(field);
      }
      document.body.append(form);
      form.submit();
      return;
    }
    if (result.pending) {
      pending = null;
      await refresh();
      show(
        "Заявка отправлена",
        '<p>Активацию подтверждает администратор. После подтверждения обновите кабинет и выпустите ключ.</p><button onclick="account()">В кабинет</button>',
      );
      return;
    }
  } finally {
    el.disabled = false;
  }
  pending = null;
  await refresh();
  if (!me.keys.length) await issue();
  else await account();
}
async function issue(data = {}) {
  secret = (await post("key", data)).key;
  show(
    "Ваш API-ключ",
    '<p>Сохраните его сейчас. После закрытия окна ключ будет скрыт.</p><code class="secret">' +
      esc(secret) +
      '</code><button onclick="copyText(this)">Копировать ключ</button><button class="light" onclick="testKey(this)">Тестовый запрос</button><p id="result"></p><button class="link" onclick="account()">В кабинет →</button>',
  );
}
async function testKey(el) {
  if (!cfg.testModel) {
    $("result").textContent =
      "Для этой проверки администратор должен задать PORTAL_TEST_MODEL.";
    return;
  }
  if (
    !cfg.demo &&
    !confirm(
      "Отправить платный запрос к " + cfg.testModel + "? Он расходует лимит.",
    )
  )
    return;
  const a = await post(
    "v1/messages",
    {
      model: cfg.testModel,
      max_tokens: 20,
      messages: [{ role: "user", content: "test" }],
    },
    secret,
  );
  $("result").textContent = a.content[0].text;
  el.disabled = true;
}
async function removeKey(id) {
  if (confirm("Отозвать ключ? Он сразу перестанет работать.")) {
    await post("remove", { id });
    await account();
  }
}

const root = "/api/account/",
  dr = "/api/docs/",
  dashboard = location.pathname.startsWith("/api/account"),
  manual = location.pathname.startsWith("/api/docs"),
  main = document.querySelector("main"),
  nav = document.querySelector("nav"),
  cards = $("cards").innerHTML;
const esc = (x) =>
  String(x)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
const date = (t, clock = false) =>
  t
    ? new Date(t).toLocaleString("ru-RU", {
        timeZone: "Europe/Moscow",
        dateStyle: "short",
        ...(clock ? { timeStyle: "short" } : {}),
      })
    : "—";
async function copy(el, t) {
  try {
    await navigator.clipboard.writeText(t);
    let old = el.innerHTML;
    el.textContent = "Скопировано";
    setTimeout(() => (el.innerHTML = old), 1500);
  } catch {
    show("Скопируйте вручную", "<pre>" + esc(t) + "</pre>");
  }
}
document.addEventListener("click", (e) => {
  if (!e.target.closest("#profile,#login")) $("profile").hidden = true;
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") $("profile").hidden = true;
});
