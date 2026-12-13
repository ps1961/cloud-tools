# OpenChat — десктопный клиент для Claude API (C++/Qt 6)

Собственный клиент (не копия Claude Desktop): чат со стримингом, работа напрямую с API Anthropic
или через ваш шлюз (LiteLLM и т. п.), история чатов, подсчёт токенов и оценка расходов.

## Возможности
- Стриминг ответа (SSE), Markdown и блоки кода в ответах
- Настройки: базовый URL, схема авторизации (`x-api-key` или `Bearer`), ключ, модель, системный промпт,
  максимум токенов, произвольный доп. заголовок (например, для учёта пользователей на шлюзе)
- Локальная история чатов (JSON), экспорт в Markdown
- Токены вход/выход по каждому чату и оценка стоимости (цены задаются вручную в настройках)

## Сборка

### Linux (Ubuntu/Debian)
    sudo apt install qt6-base-dev cmake g++ make
    cmake -B build -DCMAKE_BUILD_TYPE=Release
    cmake --build build -j
    ./build/openchat

### Windows
Нужны Qt 6 (MSVC или MinGW), CMake и компилятор. В «x64 Native Tools Command Prompt»:

    cmake -B build -DCMAKE_PREFIX_PATH=C:\Qt\6.x.x\msvc2019_64
    cmake --build build --config Release
    windeployqt build\Release\openchat.exe

Папку с `openchat.exe` и DLL можно переносить на другие машины.
Готовую сборку обеих ОС делает workflow `.github/workflows/build.yml` (GitHub Actions).

## Тест разбора потока
`build/sse_test <порт> <ключ>` — проверяет клиент против локального имитатора API.

## Известные ограничения MVP
- API-ключ хранится в конфиге пользователя (QSettings) открытым текстом. Для командного использования
  замените на Windows Credential Manager / libsecret (например, библиотека QtKeychain)
  или используйте шлюз с индивидуальными ключами.
- Нет вложений (изображения/PDF), MCP и поиска по истории.
- Цены не зашиты в программу: они меняются, их вводят вручную.
