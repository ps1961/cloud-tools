const book = [
  [
    "",
    "Быстрый старт",
    "Пройдите путь от регистрации до первого ответа тестового API.",
    [
      "Создайте аккаунт",
      "Откройте регистрацию, введите email и придумайте пароль от 8 символов. Подтверждение почты пока отключено.",
      null,
      "/api/register",
      "Зарегистрироваться",
    ],
    [
      "Получите API-ключ",
      "В разделе «Подписка» выберите тариф или 40 пробных запросов. После активации тарифа откройте «API-ключи» и нажмите «Выпустить ключ». В локальном режиме первый ключ создаётся автоматически. Скопируйте его до закрытия окна. Дополнительные ключи выпускаются на вкладке «API-ключи».",
      null,
      root + "#keys",
      "Открыть ключи",
    ],
    [
      "Выполните запрос",
      "Если настроена тестовая модель, в окне выпуска нажмите «Тестовый запрос». В рабочем режиме он расходует лимит. Успешный ответ подтверждает, что сервер принял ключ. Для проверки из кода откройте руководство API.",
      null,
      dr + "api/",
      "Примеры API",
    ],
    [
      "Проверьте расход",
      "В «Истории запросов» появится запись с именем модели и временем по Москве. Один успешный вызов занимает одну единицу лимита.",
      null,
      root + "#history",
      "Посмотреть историю",
    ],
  ],
  [
    "setup/",
    "Установка в одну команду",
    "Установка Claude Code через npm для Windows, macOS и Linux.",
    [
      "Подготовьте терминал",
      "Установите актуальную LTS-версию Node.js с npm. В Windows откройте PowerShell, на macOS или Linux — терминал.",
      "node --version\nnpm --version",
      "https://nodejs.org/",
      "Скачать Node.js",
    ],
    [
      "Установите клиент",
      "Команда устанавливает CLI глобально. Она не меняет параметры доступа и не передаёт ключ.",
      "npm install -g @anthropic-ai/claude-code",
    ],
    [
      "Проверьте версию",
      "Если система не находит команду, перезапустите терминал и проверьте PATH. Затем выберите инструкцию для своей ОС.",
      "claude --version",
      "https://code.claude.com/docs",
      "Документация Claude Code",
    ],
  ],
  [
    "guides/claude-code-windows/",
    "Claude Code на Windows",
    "Параметры PowerShell для текущего сеанса.",
    [
      "Откройте PowerShell",
      "Сначала установите клиент. Подготовьте адрес рабочего шлюза и ключ из кабинета.",
      null,
      dr + "setup/",
      "Установить Claude Code",
    ],
    [
      "Настройте окружение",
      "Замените адрес на рабочий. Введите ключ по запросу в своём терминале. Не добавляйте /v1 или Bearer.",
      '$env:ANTHROPIC_BASE_URL = "' +
        base +
        '"\n$env:ANTHROPIC_API_KEY = Read-Host "API key"\nclaude',
    ],
    [
      "Проверьте подключение",
      "В клиенте введите /status и проверьте адрес. При смене ключа выйдите из клиента и повторите настройку. После закрытия окна эти переменные исчезнут.",
      "/status",
    ],
  ],
  [
    "guides/claude-code-macos-linux/",
    "Claude Code на macOS и Linux",
    "Настройка в оболочке bash без записи ключа в историю команд.",
    [
      "Задайте переменные",
      "Откройте bash. Укажите рабочий адрес без /v1. При вводе ключа символы не отображаются.",
      'export ANTHROPIC_BASE_URL="' +
        base +
        '"\nread -rs -p "API key: " ANTHROPIC_API_KEY\nexport ANTHROPIC_API_KEY\nclaude',
    ],
    [
      "Сверьте адрес",
      "Введите /status в Claude Code. Если видите старый адрес, проверьте настройки проекта и перезапустите клиент из того же терминала.",
    ],
    [
      "Удалите настройки",
      "Завершите клиент и выполните команду в исходном окне.",
      "unset ANTHROPIC_API_KEY ANTHROPIC_BASE_URL",
    ],
  ],
  [
    "guides/claude-desktop/",
    "Claude Desktop",
    "Настройка для сборок с поддержкой стороннего шлюза.",
    [
      "Откройте настройки",
      "Если доступно, выберите Help → Troubleshooting → Enable Developer Mode. Откройте Developer → Configure Third-Party Inference.",
    ],
    [
      "Настройте Gateway",
      "Выберите подключение через шлюз. Подставьте адрес рабочего сервера и ключ.",
      "Type: Gateway\nGateway base URL: " +
        base +
        "\nGateway API key: ВАШ_КЛЮЧ\nAuth scheme: bearer\nCredential kind: Static API key",
    ],
    [
      "Перезапустите приложение",
      "Полностью закройте клиент, включая значок в трее. Выберите доступную модель, задайте короткий вопрос и сверьте журнал. Если настройки шлюза нет, воспользуйтесь CLI.",
      null,
      dr + "setup/",
      "Перейти к CLI",
    ],
  ],
  [
    "guides/ide/",
    "VS Code и JetBrains",
    "Подключение Claude Code в среде разработки.",
    [
      "VS Code",
      "Установите расширение Claude Code. Откройте пользовательский файл ~/.claude/settings.json. В Windows это %USERPROFILE%\\.claude\\settings.json. Объедините env с существующими полями. Не сохраняйте ключ в репозитории.",
      docs[0][2],
    ],
    [
      "JetBrains",
      "Установите плагин Claude Code. В терминале IDE проверьте, что доступна команда claude. Запустите её из каталога проекта.",
      "claude --version\nclaude",
    ],
    [
      "Проверьте настройки",
      "После обновления переменных перезапустите IDE. Сравните /status в терминале редактора и обычной оболочке.",
    ],
  ],
  [
    "guides/openai-compatible/",
    "Совместимость клиентов",
    "Какие протоколы принимает шлюз.",
    [
      "Claude Code и Desktop",
      "Используйте формат Anthropic и адрес сервера без /v1.",
    ],
    [
      "Cursor и Codex CLI",
      "В этой сборке нет маршрутов OpenAI Chat Completions и Responses. Клиенту с обязательным OpenAI API нужен отдельный адаптер. Не вставляйте ключ этого шлюза в сторонние сервисы.",
    ],
  ],
  [
    "api/",
    "API для приложений",
    "Шлюз поддерживает протокол Anthropic Messages.",
    [
      "Список моделей",
      "Ключ передавайте в x-api-key или в заголовке Authorization со схемой Bearer. Пример для той же страницы в браузере. Никому не передавайте ваш ключ.",
      'await fetch("' +
        base +
        '/v1/models", {\n  headers: {"x-api-key": "ВАШ_КЛЮЧ"}\n}).then(r => r.json())',
    ],
    [
      "Messages",
      "Замените ВАШ_КЛЮЧ. Ответ на POST /v1/messages находится в content[0].text. Для потока используйте stream: true только в рабочем режиме. Укажите доступную модель вместо MODEL_ID.",
      docs[1][2],
    ],
    [
      "Подсчёт токенов",
      "POST /v1/messages/count_tokens принимает модель и сообщения в формате Anthropic. Проверка не расходует квоту сообщений, но учитывается в частоте запросов.",
    ],
  ],
  [
    "guides/key-not-working/",
    "Ошибки подключения",
    "Что проверить, если первый запрос не прошёл.",
    [
      "Клиент просит войти",
      "Проверьте переменные в терминале, из которого запущен клиент. Уберите конфликтующие настройки проекта. Проверьте доступность адреса сервера из сети клиента.",
    ],
    [
      "400 · Формат запроса",
      "Проверьте JSON, название модели и путь.",
    ],
    [
      "401 · Неверный ключ",
      "Применяйте полный ключ, а не сокращённую строку из таблицы. Проверьте отсутствие пробелов и двойного Bearer. Если ключ потерян, отзовите его.",
      null,
      root + "#keys",
      "Управление ключами",
    ],
    [
      "403 · Нет доступа",
      "Проверьте срок действия подписки и вход в закрытый сайт.",
    ],
    [
      "429 · Исчерпан лимит",
      "Сверьте расход за последние 5 часов и 7 дней. Лимиты общие для всех ключей. На пробном плане 40 запросов за весь срок.",
      null,
      root,
      "Проверить подписку",
    ],
  ],
];
let current = Math.max(
    0,
    book.findIndex(
      (d) =>
        location.pathname.replace(/\/$/, "") === (dr + d[0]).replace(/\/$/, ""),
    ),
  ),
  doc = book[current],
  parts = doc.slice(3);
const docLink = (d, label) =>
  '<a href="' +
  dr +
  d[0] +
  '" class="' +
  (doc === d ? "selected" : "") +
  '">' +
  label +
  "</a>";
function searchDocs() {
  show(
    "Поиск по документации",
    '<input type="search" autofocus placeholder="Например, Cursor или 401" id="query"><div id="results"></div>',
  );
  $("query").oninput = () => {
    let q = $("query").value.toLowerCase().trim();
    $("results").innerHTML =
      book
        .filter((d) => d.slice(1).flat().join(" ").toLowerCase().includes(q))
        .map((d) => docLink(d, d[1]))
        .join("") || "<p>Ничего не найдено</p>";
  };
  $("query").oninput();
  $("query").focus();
}
function markdown() {
  return (
    "# " +
    doc[1] +
    "\n\n" +
    doc[2] +
    "\n\n" +
    parts
      .map(
        ([t, p, c, a, l]) =>
          "## " +
          t +
          "\n\n" +
          p +
          (c ? "\n\n~~~\n" + c + "\n~~~" : "") +
          (a ? "\n\n[" + l + "](" + new URL(a, location.origin) + ")" : ""),
      )
      .join("\n\n")
  );
}
function guidePage() {
  document.title = doc[1] + " · Документация WebCoding";
  main.innerHTML =
    '<aside><div class="side"><button class="light find" onclick="searchDocs()">Поиск <kbd>Ctrl K</kbd></button><select aria-label="Статья" onchange="location.href=this.value">' +
    book
      .map(
        (d) =>
          '<option value="' +
          dr +
          d[0] +
          '" ' +
          (d === doc ? "selected" : "") +
          ">" +
          d[1] +
          "</option>",
      )
      .join("") +
    "</select>" +
    book
      .map(
        (d, i) =>
          (({
            0: "<small>Начало работы</small>",
            2: "<small>Подключение</small>",
            7: "<small>Справочник</small>",
          })[i] || "") + docLink(d, d[1]),
      )
      .join("") +
    '</div></aside><article class="reader"><div class="row"><small>Документация / ' +
    (current + 1) +
    " из " +
    book.length +
    '</small><button class="link" onclick="copy(this,markdown())">Скопировать Markdown</button></div><h1>' +
    doc[1] +
    '</h1><p class="intro">' +
    doc[2] +
    '</p><div class="callout">' +
    (cfg.demo
      ? "Локальный режим. Ответы имитируются, деньги не списываются."
      : "Для подключения нужен действующий ключ. Реальные запросы расходуют лимит подписки.") +
    "</div>" +
    parts
      .map(
        ([t, p, c, a, l], i) =>
          '<section id="step-' +
          i +
          '"><h3>' +
          (i + 1) +
          ". " +
          t +
          ' <button class="link" title="Скопировать ссылку" onclick="copy(this,location.href.split(\'#\')[0]+\'#step-' +
          i +
          "')\">#</button></h3><p>" +
          esc(p) +
          "</p>" +
          (c
            ? '<div class="snippet"><button onclick="copy(this,parts[' +
              i +
              '][2])">Копировать</button><pre>' +
              esc(c) +
              "</pre></div>"
            : "") +
          (a ? '<a class="link" href="' + a + '">' + l + " ↗</a>" : "") +
          "</section>",
      )
      .join("") +
    '<div class="row pager">' +
    (current
      ? docLink(book[current - 1], "← " + book[current - 1][1])
      : "<span></span>") +
    (book[current + 1]
      ? docLink(book[current + 1], book[current + 1][1] + " →")
      : "") +
    '</div></article><aside class="toc"><div class="side"><small>На этой странице</small>' +
    parts.map(([t], i) => '<a href="#step-' + i + '">' + t + "</a>").join("") +
    "</div></aside>";
  document.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
      e.preventDefault();
      searchDocs();
    }
  });
  if (location.hash) $(location.hash.slice(1))?.scrollIntoView();
}
