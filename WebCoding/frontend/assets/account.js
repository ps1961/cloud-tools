async function logout() {
  await post("logout");
  location.href = "/api";
}
function account() {
  if (!dashboard) {
    location.href = root;
    return;
  }
  m.close();
  return panel();
}
function newKey() {
  show(
    "Выпустить ключ",
    '<form id="newkey"><p>Название</p><input required maxlength="40" placeholder="Например, рабочий ноутбук"><p>Группа</p><select><option>Claude Code</option><option>Claude Desktop</option><option>API</option></select><button>Выпустить ключ</button></form>',
  );
  $("newkey").onsubmit = async (e) => {
    e.preventDefault();
    const f = e.target;
    await issue({ name: f[0].value, client: f[1].value });
  };
}
const tabs = [
  ["plan", "Подписка", "M2 5h20v14H2zM2 10h20M6 15h4"],
  [
    "keys",
    "API-ключи",
    "M14 4a5 5 0 1 1-1 9L5 21H2v-4l8-8a5 5 0 0 1 4-5M16 8h1",
  ],
  ["history", "История запросов", "M3 11a9 9 0 1 1 2 7M3 5v6h6M12 7v5l4 2"],
];
const icon = (d) =>
  '<svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="' +
  d +
  '"/></svg>';
let offset = 0,
  model = "",
  seq = 0;
async function panel() {
  const rev = ++seq;
  await refresh();
  if (rev !== seq) return;
  if (!me.email) {
    main.innerHTML =
      '<div class="wrap empty"><h2>Личный кабинет</h2><p>Войдите по электронной почте, чтобы управлять подпиской.</p><button onclick="auth(false)">Войти</button> <button class="light" onclick="auth(true)">Регистрация</button></div>';
    auth(false);
    return;
  }
  // Пункт «Админка» виден только администраторам (признак приходит из /portal/me).
  const list = me.is_admin
    ? tabs.concat([["admin", "Админка", "M12 3a4 4 0 1 1 0 8 4 4 0 0 1 0-8M4 21c0-4 4-6 8-6s8 2 8 6"]])
    : tabs;
  let active = list.find((t) => t[0] === location.hash.slice(1)) || list[0],
    p = plans[me.plan],
    max = me.plan === 3 ? 10 : 1;
  document.title = active[1] + " · WebCoding";
  main.innerHTML =
    '<aside><div class="side">' +
    list
      .map(
        ([id, n, d]) =>
          '<a class="' +
          (id === active[0] ? "selected" : "") +
          '" href="#' +
          id +
          '">' +
          icon(d) +
          n +
          "</a>",
      )
      .join("") +
    '</div></aside><div class="work"><div class="row heading"><h2>' +
    active[1] +
    "</h2><small>" +
    esc(me.email) +
    '</small></div><div id="body"></div></div>';
  const meter = (title, n, total, next) =>
    '<div class="meter"><small>' +
    title +
    "</small><b>" +
    fmt(n) +
    " <small>/ " +
    fmt(total) +
    '</small></b><progress value="' +
    n +
    '" max="' +
    total +
    '"></progress><small>' +
    (next
      ? "Лимит начнёт восстанавливаться · " + date(next, true) + " МСК"
      : "") +
    "</small></div>";
  if (active[0] === "admin") {
    return renderAdmin(rev);
  }
  if (active[0] === "plan") {
    $("body").innerHTML =
      '<div class="pane overview"><div><small>МОЯ ПОДПИСКА</small><h3>' +
      (me.active ? "Тариф " + p[0] : "Нет подписки") +
      "</h3><p>" +
      (me.active
        ? "До " + date(me.expires, true) + " МСК"
        : "Выберите тариф для выпуска ключа") +
      "</p></div>" +
      (me.active
        ? meter(
            me.plan ? "За 5 часов" : "Всего запросов",
            me.f,
            p[2],
            me.plan && me.next5 ? me.next5 + 18000000 : null,
          ) +
          (me.plan
            ? meter(
                "За неделю",
                me.w,
                p[3],
                me.next7 ? me.next7 + 604800000 : null,
              )
            : "")
        : me.trial
          ? ""
          : '<button onclick="buy(0)">40 запросов за 10 ₽ →</button>') +
      '</div><div class="row sub"><h3>Тарифы</h3><button class="link" onclick="limits()">Как работают лимиты?</button></div><div class="grid">' +
      cards +
      '</div><p class="hint">' +
      (cfg.demo
        ? "Локальный режим · Списаний нет"
        : me.pending != null
          ? "Заявка на " +
            plans[me.pending][0] +
            " ожидает подтверждения. Обновите страницу для проверки."
          : cfg.payment==="test" ? "Тестовый режим Робокассы. Доступ не активируется."
          : cfg.payment==="live" ? "Разовая оплата на 30 дней. Автопродления нет."
          : "Выберите тариф, чтобы отправить заявку администратору.") +
      "</p>";
    $("body").insertAdjacentHTML("beforeend",'<section id="ordersList"></section>');
    post("orders").then(rows=>{
      if(rev!==seq || (!rows.length && cfg.payment==="off"))return;
      const labels={created:"Оплата не подтверждена",test:"Тест без активации",review:"Требуется сверка",paid:"Оплачен"};
      $("ordersList").innerHTML='<div class="row"><h3>История оплат</h3><button class="link" onclick="panel()">Обновить</button></div>'+
        table(["Дата, МСК","Счёт","Тариф","Сумма","Статус"],rows.map(r=>[
        date(Date.parse(r.date),true),esc(r.number),esc(r.tariff),fmt(r.amount)+" ₽",esc(labels[r.state]||r.state)
        ]),"Счетов пока нет")+'<p>Если деньги списаны, не платите повторно. Обновите страницу или <a href="/contacts">свяжитесь с нами</a>.</p>';
    }).catch(()=>{if(rev===seq && $("ordersList"))$("ordersList").textContent="Не удалось загрузить счета. Обновите страницу.";});
    document.querySelectorAll(".work .card").forEach((el, i) => {
      const current = me.active && me.plan === i + 1;
      if (me.quotes?.[i + 1] != null && me.quotes[i + 1] < plans[i + 1][1])
        el.querySelector(".price").innerHTML =
          fmt(Number(me.quotes[i + 1])) +
          " ₽<br><small>С учётом текущей подписки</small>";
      el.classList.toggle("hot", current);
      el.querySelector(".tag")?.remove();
      if (current)
        el.querySelector(".row").insertAdjacentHTML(
          "beforeend",
          '<span class="tag">Активен</span>',
        );
      el.querySelector("button").textContent = current
        ? "Продлить"
        : "Выбрать тариф";
      el.append(el.querySelector("button"));
    });
    return;
  }
  const stats = [
    ["Тариф", me.active ? p[0] : "—"],
    ["API-ключи", me.keys.length],
    ["Запросы", fmt(me.requests)],
    ["Токены", fmt(me.tokens)],
    ...(me.plan === 0
      ? [["Пробный", me.f, 40]]
      : [
          ["За 5 часов", fmt(me.f), p?.[2]],
          ["За неделю", fmt(me.w), p?.[3]],
        ]),
  ];
  $("body").innerHTML =
    '<div class="stats">' +
    stats
      .map(
        ([n, v, t]) =>
          '<div class="pane"><small>' +
          n +
          "</small><h3>" +
          v +
          "</h3>" +
          (t ? "<small>из " + fmt(t) + "</small>" : "") +
          "</div>",
      )
      .join("") +
    '</div><div class="pane table" id="table"></div>';
  if (active[0] === "keys") {
    $("table").innerHTML =
      '<div class="row"><h3>Мои ключи <small>' +
      me.keys.length +
      " / " +
      (me.active ? max : 0) +
      "</small></h3>" +
      (me.active
        ? me.keys.length < max
          ? '<button onclick="newKey()">＋ Выпустить ключ</button>'
          : '<a class="link" href="#plan">Лимит ключей · Тарифы →</a>'
        : '<a class="btn" href="#plan">Выбрать тариф</a>') +
      "</div>" +
      table(
        ["Название", "Ключ", "Создан", "Группа", "Действие"],
        me.keys.map((k) => [
          esc(k.name),
          "<code>" + esc(k.label) + "</code>",
          date(k.created),
          esc(k.client),
          '<button class="link danger" data-id="' +
            esc(k.id) +
            '" onclick="removeKey(this.dataset.id)">Отозвать</button>',
        ]),
        "Ключей пока нет",
      ) +
      '<p class="hint">Полный ключ можно скопировать только при выпуске. Если потеряли его, отзовите и создайте новый.</p>';
  } else {
    const a = await post("history", { offset, model });
    if (rev !== seq) return;
    $("table").innerHTML =
      '<div class="row"><h3>Журнал <small>МСК</small></h3><button class="link" onclick="panel()">Обновить</button><select aria-label="Фильтр по модели" onchange="model=this.value;offset=0;panel()"><option value="">Все модели</option>' +
      a.models
        .map(
          (v) =>
            "<option " +
            (model === v ? "selected" : "") +
            ">" +
            esc(v) +
            "</option>",
        )
        .join("") +
      "</select></div>" +
      table(
        ["Время", "Модель", "Ключ", "Вход", "Выход", "Задержка"],
        a.rows.map((r) => [
          date(r.stamp, true),
          esc(r.model),
          esc(r.key_label || "—"),
          fmt(r.input_tokens),
          fmt(r.output_tokens),
          r.latency == null ? "—" : r.latency + " мс",
        ]),
        "Запросов пока нет. Выпустите ключ и нажмите «Тестовый запрос».",
      ) +
      '<div class="row hint">' +
      (offset
        ? '<button class="link" onclick="offset-=25;panel()">← Назад</button>'
        : "") +
      "<span>" +
      (cfg.demo
        ? "Локальные данные · Токены условные"
        : "Успешные обращения · Данные обновляются с небольшой задержкой") +
      "</span>" +
      (a.more
        ? '<button class="link" onclick="offset+=25;panel()">Далее →</button>'
        : "") +
      "</div>";
  }
}
function table(headers, rows, empty) {
  return (
    '<div class="scroll"><table><thead><tr>' +
    headers.map((t) => "<th>" + t + "</th>").join("") +
    "</tr></thead><tbody>" +
    rows
      .map(
        (r) => "<tr>" + r.map((v) => "<td>" + v + "</td>").join("") + "</tr>",
      )
      .join("") +
    "</tbody></table></div>" +
    (rows.length ? "" : '<p class="empty">' + empty + "</p>")
  );
}
