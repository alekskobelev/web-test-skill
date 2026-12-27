---
name: web-test
description: "Тестирует сайты и веб-приложения в реальном браузере через Playwright CLI: анализирует запрос (ссылка, тест-кейс, требование, баг-репорт), применяет техники тест-дизайна, пишет план с ожидаемыми результатами, прогоняет кейсы, фиксирует баги и выдаёт отчёт. Используй, когда просят протестировать сайт, страницу или фичу, выполнить или проверить тест-кейс, найти баги, проверить логин, форму, сортировку, корзину, оплату, оформить баг-репорт или отчёт о тестировании — даже без слова «тест»: «проверь, что работает», «посмотри, не сломалось ли», «прогони по ссылке». Also for English requests: end-to-end black-box web testing in a browser (analyze, test design, plan with expected results, execute, bugs, report) driven by Playwright CLI."
---

# web-test — операционный плейбук

**Язык:** **RU** | [EN](docs/en/SKILL.en.md)

Скилл проводит один прогон от запроса до отчёта в реальном браузере через `@playwright/cli`.
Ниже `<skill>` — базовая директория скилла (подставляй полный путь).

## 1. Принципы

1. **Чёрный ящик.** Действуем как пользователь: клики, ввод, навигация. Код приложения не трогаем; JavaScript (`eval`, `run-code`) — только для чтения состояния.
2. **Ожидаемое — до фактического.** Наблюдаемый `expected` записывается в `plan.json` до прогона и не переписывается задним числом.
3. **Атомарность кейсов.** Один кейс проверяет одно утверждение/критерий. Не смешивай функциональную проверку (например, отсутствие горизонтального скролла) с косметической полировкой (отступ стрелки, форма точки).
4. **Доказательство увидено.** Файл скриншота из CLI — ещё не наблюдение. Открой PNG через `Read` и только потом ставь вердикт.
5. **Чистота корня и честный статус.** Никаких временных файлов в корне скилла/проекта. Упал — баг; нельзя выполнить — `blocked` с причиной.

## 2. Структура скилла и папки прогона

```text
<skill>/                          # неизменяемый каталог скилла
├── README.md                     # входная точка для людей (установка, быстрый старт)
├── SKILL.md                      # этот плейбук (для агента)
├── docs/                         # tester-guide.md (руководство тестировщика)
├── references/                   # справочники и досье на сайты
├── scripts/                      # webtest.py, case_structure.py, pw, pw.py, pw.cmd, pw.ps1
├── tests/                        # unittest-набор (совместим с pytest)
└── evals/                        # оценочные сценарии

<runs_root>/                      # ./web-test-runs (или $WEBTEST_RUNS_DIR / --out)
└── YYYY-MM-DD_HH-MM-SS_<host>_<slug>/
    ├── plan.json                 # план: анализ, техники, атомарные кейсы
    ├── observations.md           # опционально: наблюдения, не ставшие багами
    ├── report.md                 # итоговый отчёт (генерируется)
    ├── meta/
    │   └── cli.config.json       # конфиг playwright-cli (outputDir -> ../raw)
    ├── results/TC-001.json       # вердикт по кейсу
    ├── bugs/B-001.json           # баг-репорт
    ├── evidence/
    │   ├── screenshots/          # *.png
    │   ├── snapshots/            # *.yml / *.yaml
    │   └── logs/                 # *.log / *.txt / *.json
    └── raw/                      # автоснапшоты, автологи и cwd для pw/batch
```

## 3. Быстрый старт по ОС

| Действие | macOS / Linux | Windows 11 (PowerShell / cmd) |
|---|---|---|
| Интерпретатор | `python3` или `python` | `python` или `py` (`python3` часто заглушка Store) |
| Проверка среды | `python3 <skill>/scripts/webtest.py doctor` | `python -B <skill>/scripts/webtest.py doctor` |
| Новый прогон | `python3 <skill>/scripts/webtest.py new --url URL --title "Название"` | `python -B <skill>/scripts/webtest.py new --url URL --title "Название"` |
| Команда браузера | `<skill>/scripts/pw -s=webtest ...` | `python -B <skill>/scripts/webtest.py pw --run "<run_dir>" -s=webtest ...` |
| Пакетный прогон | `python3 <skill>/scripts/webtest.py batch "<run_dir>" steps.json` | `python -B <skill>/scripts/webtest.py batch "<run_dir>" steps.json` |
| Валидация + чистота | `python3 <skill>/scripts/webtest.py validate "<run_dir>" --check-root` | `python -B <skill>/scripts/webtest.py validate "<run_dir>" --check-root` |
| Отчёт | `python3 <skill>/scripts/webtest.py report "<run_dir>" [--format md\|json\|junit]` | `python -B <skill>/scripts/webtest.py report "<run_dir>" [--format md\|json\|junit]` |
| Quality Gate | `python3 <skill>/scripts/webtest.py gate "<run_dir>" --max-failed 0` | `python -B <skill>/scripts/webtest.py gate "<run_dir>" --max-failed 0` |
| Экспорт | `python3 <skill>/scripts/webtest.py export-cases\|export-bugs "<run_dir>"` | `python -B <skill>/scripts/webtest.py export-cases\|export-bugs "<run_dir>"` |
| Сравнение прогонов | `python3 <skill>/scripts/webtest.py diff "<run_a>" "<run_b>" [--fail-on-regression]` | `python -B <skill>/scripts/webtest.py diff "<run_a>" "<run_b>" [--fail-on-regression]` |
| Очистка `raw/` | `python3 <skill>/scripts/webtest.py prune "<run_dir>" [--keep-failed-only] [--dry-run]` | `python -B <skill>/scripts/webtest.py prune "<run_dir>" [--keep-failed-only] [--dry-run]` |

## 4. Чек-лист этапов 0–5 и критерии готовности (DoD)

### Этап 0. Подготовка
- [ ] Запустить `webtest.py doctor` (Node ≥ 22 LTS, рекомендуется 26+, `playwright-cli`, наличие Chrome).
- [ ] Создать прогон: `webtest.py new --url https://example.com/ --title "Корзина"`.
- [ ] Открыть сайт в именованной сессии `-s=webtest` с `--config "<run_dir>/meta/cli.config.json"`.
- **DoD:** папка `YYYY-MM-DD_HH-MM-SS_<host>_<slug>` создана, `meta/cli.config.json` на месте, сайт открыт.

### Этап 1. Анализ запроса
Определи `input_type`:

| `input_type` | Что пришло | Что делать |
|---|---|---|
| `url` | ссылка или «протестируй сайт» | Разведка: снапшот, карта функций. Если в `references/` есть досье — прочитай до разведки. |
| `test_case` | шаги и/или ожидаемый результат | Исполнить дословно + добавить варианты данных и негативные проверки. |
| `requirements` | описание фичи / критерии приёмки | Каждый критерий → кейс; для полей и условий — классы, границы, таблицы решений. |
| `bug_report` | «не работает X» | Репродукция + похожие места и соседние сценарии. |
| `checklist` | список пунктов | Каждый пункт → атомарный кейс с ожидаемым результатом. |

- [ ] Зафиксировать `scope.in`, `scope.out`, `assumptions`, `environment`.
- [ ] Остановиться и спросить пользователя, только если нужны деньги/реальные операции, неизвестные креды или затрагиваются данные реальных пользователей (такие кейсы пометить `blocked`/`skipped` с причиной).
- **DoD:** `input_type`, границы и допущения записаны.

### Этап 2. Тест-дизайн и план
- [ ] Прочитать `references/test-design.md` и выбрать техники под `input_type`.
- [ ] Заполнить `plan.json` по схеме `references/artifacts.md` (`design` обязателен; опционально: `source`/`requirement_id` в кейсах для трассируемости и `ignore_hosts`/`ignore_console_patterns` в плане для фильтра шума).
- [ ] Проверить атомарность: функциональные проверки и визуальная полировка разделены на разные кейсы.
- [ ] Убедиться, что `expected` наблюдаем (URL, текст, количество, числа, `scrollWidth <= clientWidth`), а не «работает корректно».
- [ ] Прогнать `webtest.py validate "<run_dir>"` → `OK`.
- [ ] Показать пользователю таблицу плана (ID, название, приоритет, техника) и сразу переходить к прогону.
- **DoD:** `validate` без ошибок; для «просто ссылки» обычно достаточно 8–20 кейсов (P0 → P3).

### Этап 3. Прогон
- [ ] Предпочитать `webtest.py batch` (или `webtest.py pw --run "<run_dir>"`): на Windows 11 отдельные команды терминала завершают daemon браузера (Job Object), поэтому многошаговый сценарий гоняется в одной сессии.
- [ ] В начале кейса очищать логи (`console --clear`, `requests --clear`).
- [ ] Сохранять артефакты **только в подпапки**:
  - скриншоты: `--filename="<run_dir>/evidence/screenshots/TC-001_01_step.png"`
  - снапшоты: `snapshot --filename="<run_dir>/evidence/snapshots/TC-001_after.yml"`
  - логи: `<run_dir>/evidence/logs/...`
- [ ] Открыть каждый скриншот через `Read` до выставления вердикта.
- [ ] Записать вердикт сразу командой `webtest.py result`.

| Статус | Когда | Обязательно |
|---|---|---|
| `passed` | все ожидания подтверждены | `--actual`, доказательство в `evidence/screenshots/` |
| `failed` | факт разошёлся с ожиданием (дефект продукта) | `--actual`, скриншот + снапшот, баг в `bugs/` |
| `blocked` | выполнить нельзя (нет доступа, среда, сломан предусловие-шаг) | причина в `--actual` или `--note` |
| `skipped` | сознательно вне этого прогона | причина в `--note` |

- **DoD:** по каждому исполненному кейсу записан `results/TC-NNN.json`; скриншоты просмотрены.

### Этап 4. Баги
```bash
python -B <skill>/scripts/webtest.py bug "<run_dir>" --case TC-007 --severity major --priority P1 \
  --title "Каталог: сортировка «Price (low to high)» не меняет порядок товаров" \
  --step "Войти как problem_user" --step "Выбрать «Price (low to high)»" \
  --expected "7.99, 9.99, 15.99, 15.99, 29.99, 49.99" \
  --actual "29.99, 9.99, 15.99, 49.99, 7.99, 15.99" \
  --evidence "<run_dir>/evidence/screenshots/TC-007_01_after_sort.png" --reproducibility "всегда (2/2)"
```
- [ ] 1 проблема = 1 баг; воспроизводимые шаги; конкретные `expected`/`actual`.
- [ ] Шум среды, антивируса и сторонней телеметрии — **не баги**, записывай в `observations.md`.
- **DoD:** каждый `failed`-кейс ссылается на свой `B-NNN.json`.

### Этап 5. Отчёт и гигиена
- [ ] Запустить `webtest.py validate "<run_dir>" --check-root` → `OK`.
- [ ] Сгенерировать отчёт: `webtest.py report "<run_dir>"` (`--lang en` для английского).
- [ ] Убедиться, что браузерная сессия закрыта (`pw -s=webtest close`, в `batch` закрывается автоматически).
- [ ] Опционально очистить `raw/`: `webtest.py prune "<run_dir>" --keep-failed-only` (оставит логи при `failed`/`blocked`).
- [ ] В чате дать краткое резюме: цифры (`Покрытие`, `Прохождение` = `passed / (passed + failed)`, `blocked`, `skipped`), баги одной строкой с серьёзностью, риски и ссылки на `report.md` и ключевые скриншоты.
- **DoD:** отчёт собран, валидатор и `--check-root` зелёные, в корне скилла 0 лишних файлов.

## 5. Правила анти-мусора (Root Cleanliness)

1. Никогда не вызывай `pw.resolve_cli()` напрямую в обход `pw.build_cli_command()` / `pw.run_cli()`: на Windows это отправляет аргументы в `npx.CMD` через `cmd.exe`, где `>` из `=>` создаёт мусорные файлы в корне.
2. Не используй shell-редирект `>` в PowerShell 5.1 (пишет UTF-16 LE с BOM) — всегда указывай `--filename=` внутрь `evidence/screenshots/` или `evidence/snapshots/`.
3. Запускай команды с `python -B`, чтобы не плодить `__pycache__` (при `py_compile` — не используй его для проверки синтаксиса, используй `ast.parse`).
4. Все временные скрипты пиши в scratch/temp-директорию, **не** в корень скилла.

## 6. Справочники

| Файл | Когда читать |
|---|---|
| `README.md`, `docs/tester-guide.md` | тестировщику: подключение скилла, шаблоны заданий, приёмка отчёта |
| `docs/ci-cd.md` | AQA / DevOps: `scripts/ci_check.py`, GitHub Actions, GitLab CI, Jenkins |
| `references/test-design.md` | перед составлением плана — выбор техник и правило атомарности |
| `references/artifacts.md` | схема `plan.json`, `results/`, `bugs/`, `batch` и метрики `report.md` |
| `references/playwright-cli.md` | перед работой с браузером (особенно на Windows 11 / PowerShell) |
| `references/playwright-cli/` | вендорная документация `@playwright/cli`: мокинг сети, storage, trace, video |
| `references/saucedemo.md` | если цель — `https://www.saucedemo.com/` |
