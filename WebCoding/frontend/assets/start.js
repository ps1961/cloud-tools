if (manual || dashboard) {
  document.body.className = manual ? "manual" : "dashboard";
  nav.innerHTML = manual
    ? '<a href="/api#plans">Тарифы</a><a href="' + root + '">Личный кабинет</a>'
    : '<a href="' +
      dr +
      '">Документация ↗</a><button class="light address" onclick="copy(this,base)">' +
      esc(base) +
      " ⧉</button>";

  main.innerHTML = "";
  if (manual) {
    guidePage();
    refresh();
  } else {
    window.onhashchange = () => {
      if (m.open) m.close();
      offset = 0;
      model = "";
      panel();
    };
    m.addEventListener("close", () => {
      if (me.email) panel();
    });
    panel();
  }
} else
  refresh().then(() => {
    if (["/api/register", "/api/login"].includes(location.pathname))
      me.email ? account() : auth(location.pathname.endsWith("register"));
  });
