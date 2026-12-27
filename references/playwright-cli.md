# Playwright CLI для web-test

**Язык:** **RU** | [EN](en/playwright-cli.md)

Проверено на `@playwright/cli` 0.1.27 (macOS, Chrome, viewport 1280×720) 24.12.2026; поддерживается Windows 11 (`scripts/pw.cmd`, `scripts/pw.ps1`, `scripts/pw.py`, `python <skill>/scripts/webtest.py pw`).
Полная документация — официальные файлы репозитория [microsoft/playwright-cli](https://github.com/microsoft/playwright-cli), вложенные в этот скилл: [playwright-cli/README.md](playwright-cli/README.md) и справочники в `playwright-cli/references/` (мокинг сети, storage state, трассировка, видео, запуск Playwright-тестов). Если нужной команды здесь нет — открывай их.

## Запуск

Все команды идут через обёртку скилла. Она находит установленный `playwright-cli` или берёт закреплённую версию пакета через `npx` — без глобальной установки, sudo и `sh` / Git Bash.

```bash
# Кроссплатформенно (Windows, macOS, Linux); --run задаёт cwd=<run_dir>/raw для защиты корня
python -B <skill>/scripts/webtest.py pw --run "<run_dir>" -s=webtest open https://example.com/ --config "<run_dir>/meta/cli.config.json"

# Пакетный запуск нескольких шагов в одной живой сессии браузера
python -B <skill>/scripts/webtest.py batch "<run_dir>" steps.json --session webtest

# Короткие обёртки по ОС
<skill>/scripts/pw -s=webtest open https://example.com/ --config "<run_dir>/meta/cli.config.json"       # macOS / Linux
<skill>\scripts\pw.cmd -s=webtest open https://example.com/ --config "<run_dir>/meta/cli.config.json"   # Windows cmd.exe
<skill>\scripts\pw.ps1 -s=webtest open https://example.com/ --config "<run_dir>/meta/cli.config.json"   # Windows PowerShell
```

- `-s=webtest` — именованная сессия. Обязательна: без неё команды попадают в сессию `default`, которой может пользоваться кто-то ещё.
- Первый вызов качает пакет в кэш npm (секунды), дальше около 0.7 с на команду. По умолчанию берётся установленный Chrome, отдельная загрузка браузера не нужна; `install-browser` — только если Chrome на машине нет.
- В zsh не клади команду с пробелами в переменную: `$PW` не разобьётся на слова. Пиши вызов целиком или заведи функцию.
- В конце — `close`. Headless-сессия и сама гаснет через час бездействия; тогда следующая команда скажет, что браузер не открыт, — сделай `open` снова.

## Цикл: снапшот → цель → действие → наблюдение

| Задача | Команда | Что вернёт |
|---|---|---|
| Структура страницы | `snapshot` | YAML-дерево ARIA с рефами, прямо в ответе |
| Снапшот в файл | `snapshot --filename=f.yml` | файл (рекомендуется вместо `--raw snapshot > f.yml`: в PowerShell 5.1 оператор `>` пишет UTF-16 LE с BOM) |
| Искать в снапшоте | `find "Add to cart"`, `find --regex "\\$[0-9]+\\.[0-9]{2}"` | совпадения с контекстом |
| Часть страницы | `snapshot e34`, `snapshot --depth=4`, `snapshot --boxes` | поддерево, ограничение глубины, координаты |
| Открыть, перейти | `open [url]`, `goto <url>` | статус страницы и **ссылку на файл снапшота** |
| Действия | `click <цель>`, `fill <цель> "текст"`, `select <цель> "Price (low to high)"` (значение или подпись опции), `check`, `hover`, `press Enter` | `fill` и `select` — только код; `click` с переходом — статус и снапшот |
| Скриншот | `screenshot --filename=…png [--full-page]` | файл и ссылку на него |
| Консоль | `console [error]`, `console --clear` | `Total messages: N (Errors: X, Warnings: Y)` и строки |
| Сеть | `requests [--static]`, `requests --clear`, `request <n>` | пронумерованные запросы, по умолчанию без статики |
| Диалог | `dialog-accept [текст]`, `dialog-dismiss` | закрыть alert, confirm или prompt |
| Прочитать состояние | `eval "<выражение>"`, `run-code "async page => {…}"` | результат выражения или функции |
| Перемещение | `resize 1280 720`, `go-back`, `go-forward`, `reload` | — |
| Сохранить состояние | `state-save f.json`, `state-load f.json` | cookies и localStorage |

### Цель действия

Реф из последнего снапшота (`e15`), CSS-селектор или локатор Playwright, которые ты реально видел. CLI сам показывает селекторы в блоке `Ran Playwright code` — например `[data-test="username"]`. Селекторы не угадываются.

### Что печатает действие

После `open`, `goto` и `click` с переходом в ответе есть `### Page` (URL, заголовок, счётчики консоли) и `### Snapshot rN` — ссылка на файл снапшота; само дерево не печатается. Когда изменение маленькое, CLI допечатывает diff `### Snapshot changes since rN`: `-` ушло, `+` появилось, `...` без изменений.

````
> playwright-cli click e15
### Ran Playwright code
```js
await page.locator('[data-test="login-button"]').click();
```
### Page
- Page URL: https://www.saucedemo.com/inventory.html
- Page Title: Swag Labs
- Console: 7 errors, 0 warnings
### Snapshot r2
- [Snapshot](.playwright-cli/page-2026-12-24T17-00-00-602Z.yml)
````

Новые рефы появляются только с новым снапшотом: прочитай файл или сделай `snapshot`, прежде чем действовать дальше.

### Наблюдение

- Нужен конкретный факт — не читай весь снапшот. `--raw eval` с выражением по текущему DOM отвечает точечно и дёшево. Только чтение, без изменения страницы:
  - `--raw eval "location.pathname"` → `/inventory.html`
  - `--raw eval "(document.querySelector('[data-test=\"error\"]') || {}).textContent || 'no error'"`
  - `--raw eval "[...document.querySelectorAll('[data-test=\"inventory-item-price\"]')].map(e => e.textContent)"`
- `--raw` убирает статус страницы и сгенерированный код — удобно для точечных проверок в stdout; для сохранения в файл надёжнее `--filename=…` (особенно в PowerShell 5.1).
- `run-code` — для многошаговых проверок: одна функция `async page => {…}`, без `require`.
- Действие не сработало — не повторяй то же самое: новый `snapshot`, новая цель.

### Скриншот — это файл, который надо открыть

`screenshot --filename=<run_dir>/evidence/screenshots/TC-001_01_after_login.png` сохраняет PNG и печатает ссылку. Картинки в ответе CLI нет. **Открой файл через Read**: только увиденный скриншот — доказательство.

### Консоль и сеть

- `console error` — только ошибки. Счётчики видны в статусе страницы: `Console: 1 errors, 0 warnings`.
- Ошибки сторонних доменов (аналитика, телеметрия) — не дефект продукта. Их место — `observations.md`; в баг попадают ошибки ресурсов самого приложения. Известный шум можно объявить в `plan.json` (`ignore_hosts`, `ignore_console_patterns`) — в `webtest.py batch` он автоматически фильтруется для шагов `console` и `requests` (`filter_noise: true`), а очищенные логи сохраняются через `save_log` в `evidence/logs/`.
- В начале каждого кейса: `console --clear` и `requests --clear`, чтобы логи относились к этому кейсу.
- Негативные сценарии по сети: `route "**/api/**" --status=500`, `network-state-set offline`. Подробности — в [playwright-cli/references/request-mocking.md](playwright-cli/references/request-mocking.md).

### Диалоги

Открытый `alert` блокирует следующие команды. CLI ответит: `… is blocked by an open "alert" dialog with message "…"; run dialog-accept or dialog-dismiss first`. Текст диалога — уже наблюдение: запиши его как фактический результат, затем закрой диалог.

### Конфиг прогона

`webtest.py new` пишет `<run_dir>/meta/cli.config.json` с абсолютным `outputDir`, указывающим на `<run_dir>/raw/`. С `--config` автоснапшоты и логи консоли гарантированно ложатся в `<run_dir>/raw/` независимо от рабочей папки, а ссылки в ответах печатаются абсолютными путями. Прочие настройки — таймауты, viewport, цветовая схема — описаны в схеме конфигурации [playwright-cli/README.md](playwright-cli/README.md). После прогона содержимое `raw/` можно очистить командой `webtest.py prune "<run_dir>" [--keep-failed-only] [--dry-run]`.

## Форматы вывода

- По умолчанию — текст с секциями `### Result`, `### Page`, `### Snapshot`, `### Ran Playwright code`.
- `--raw` — только результат: `--raw eval "1+1"` → `2`.
- `--json` — JSON: `--json --raw eval "1+1"` → `{"result": "2"}`.
- Ошибка запуска и разбора аргументов — код выхода 1 и текст ошибки.

## Особенности Windows 11 / PowerShell

1. **`python` или `py` вместо `python3`.** На Windows 11 `python3` часто является заглушкой Microsoft Store и не запускает интерпретатор. Везде используй `python` (или `py -3`).
2. **Запуск без `sh` / Git Bash и защита корня.** Доступны `scripts/pw.cmd`, `scripts/pw.ps1`, `python -B <skill>/scripts/pw.py` и рекомендуемые `webtest.py pw --run "<run_dir>" ...` / `webtest.py batch "<run_dir>" steps.json`. **Не вызывай `pw.resolve_cli()` напрямую** в обход `pw.build_cli_command()` / `pw.run_cli()` — иначе запросы попадут в `npx.CMD` через `cmd.exe`, и символ `>` (например, из стрелочной функции JS `=>`) создаст мусорные файлы прямо в корне.
3. **Символ `>` в JS `eval` и Windows Job Object.**
   - На Windows при работе через любые внешние `.cmd`-обёртки в `eval` безопаснее писать ES5-функции (`function(x){...}` без `=>`) или выносить код в `run-code --filename=script.js`.
   - Каждая отдельная команда оболочки в некоторых средах Windows завершает дочерний процесс браузера (Job Object), поэтому для многошаговых прогонов в одной сессии используй `webtest.py batch`.
4. **Символ `&` в URL.** `cmd.exe` и PowerShell воспринимают `&` как разделитель команд и обрезают URL с несколькими параметрами. По [playwright-cli/README.md](playwright-cli/README.md):
   - в PowerShell используй `--%` (stop-parsing): `python -B <skill>/scripts/webtest.py pw --% goto "https://example.com/?a=1&b=2"`;
   - в `cmd.exe` передавай URL с `&` в двойных кавычках (`"https://example.com/?a=1&b=2"`) через `pw.cmd` или `webtest.py pw`.
5. **Кавычки и `$` в `eval` / `run-code`.** В PowerShell двойные кавычки интерполируют `$` — оборачивай выражения с `$` или вложенными кавычками в одинарные кавычки `'...'` или выноси код в файл: `run-code --filename=script.js`.
6. **Кодировка при перенаправлении.** В PowerShell 5.1 оператор `>` пишет файлы в UTF-16 LE с BOM, что ломает UTF-8-инструменты. Используй встроенный `--filename=...` (например, `snapshot --filename=<run_dir>/evidence/snapshots/TC-001.yml`) или `Out-File -Encoding utf8`.
7. **Скорость запуска.** На Windows каждый вызов через `npx` добавляет ощутимую задержку (`webtest.py doctor` в этом случае выводит `[tip] Windows speed: run "npm install -g @playwright/cli@0.1.27" to skip per-command npx overhead`). Чтобы ускорить команды, установи закреплённую версию глобально: `npm install -g @playwright/cli@0.1.27` — обёртка подхватит её автоматически.

## Если что-то не так

| Симптом | Что делать |
|---|---|
| `playwright-cli: command not found` | вызывай через `python <skill>/scripts/webtest.py pw` или `scripts/pw` / `scripts/pw.cmd` / `scripts/pw.ps1`; проверь `python <skill>/scripts/webtest.py doctor` |
| Следующая команда говорит, что браузер не открыт | сессия погасла по таймауту — `open` снова и вернись к предусловиям кейса |
| Действие виснет и падает по таймауту | новый `snapshot`: элемента нет, он перекрыт или страница ещё грузится; медленный сайт — увеличь `timeouts.action` в конфиге |
| Ответ заблокирован диалогом | `dialog-accept` или `dialog-dismiss` |
| Не та страница или чужая сессия | `pw list` показывает открытые сессии; работай только в `-s=webtest` |
