# Артефакты прогона

**Язык:** **RU** | [EN](en/artifacts.md)

Один прогон — одна папка, её создаёт `webtest.py new`. Отчёт и валидация собираются из этих файлов.

```text
<runs_root>/                               # ./web-test-runs (или $WEBTEST_RUNS_DIR / --out)
└── YYYY-MM-DD_HH-MM-SS_<host>_<slug>/
    ├── plan.json                          # план: анализ, техники, атомарные кейсы с ожидаемым результатом
    ├── observations.md                    # необязательно: наблюдения, не ставшие багами
    ├── report.md                          # отчёт (пишет команда report)
    ├── meta/
    │   └── cli.config.json                # конфиг для `pw open --config=…` (outputDir -> ../raw)
    ├── results/TC-001.json                # вердикт по кейсу (пишет команда result)
    ├── bugs/B-001.json                    # баг-репорт (пишет команда bug)
    ├── evidence/
    │   ├── screenshots/                   # *.png
    │   ├── snapshots/                     # *.yml / *.yaml
    │   └── logs/                          # *.log / *.txt / *.json
    └── raw/                               # автоснапшоты, автологи playwright-cli и cwd для pw/batch
```

`validate` проверяет, что в корне `<run_dir>/` нет лишних файлов, а доказательства в `evidence/` разложены по подпапкам `screenshots/`, `snapshots/` и `logs/`.

`results/` и `bugs/` заполняются только командами `result` и `bug`: они проверяют значения по ходу и связывают кейс с багом в обе стороны.

## plan.json

Пишется один раз на этапе планирования. `webtest.py new` создаёт заготовку — заполни `title`, `input_type`, `scope`, `assumptions`, `environment`, `design`, `cases`.

```json
{
  "schema_version": 1,
  "run_id": "2026-12-24-www-saucedemo-com-smoke",
  "created_at": "2026-12-24T20:30:00+03:00",
  "title": "SauceDemo: вход и сортировка",
  "url": "https://www.saucedemo.com/",
  "input_type": "url",
  "scope": {
    "in": [
      "вход",
      "каталог и сортировка"
    ],
    "out": [
      "оформление заказа",
      "ссылки в футере"
    ]
  },
  "assumptions": [
    "Сортировка по цене даёт строго возрастающий или убывающий порядок цен"
  ],
  "environment": {
    "browser": "Chrome (playwright-cli 0.1.27, headless)",
    "viewport": "1280x720"
  },
  "design": [
    {
      "technique": "smoke",
      "applied_to": "вход standard_user",
      "cases": [
        "TC-001"
      ]
    },
    {
      "technique": "decision_table",
      "applied_to": "форма входа",
      "cases": [
        "TC-002"
      ]
    },
    {
      "technique": "use_case",
      "applied_to": "сортировка каталога",
      "cases": [
        "TC-003"
      ]
    }
  ],
  "cases": [
    {
      "id": "TC-001",
      "title": "Вход с валидными учётными данными",
      "priority": "P0",
      "technique": [
        "smoke"
      ],
      "type": "functional",
      "preconditions": [
        "Открыта страница /"
      ],
      "data": {
        "username": "standard_user",
        "password": "secret_sauce"
      },
      "steps": [
        {
          "action": "Заполнить Username: standard_user"
        },
        {
          "action": "Заполнить Password: secret_sauce"
        },
        {
          "action": "Нажать Login",
          "expected": "Открывается каталог"
        }
      ],
      "expected": "URL заканчивается на /inventory.html, в шапке „Products“, видны 6 товаров с ценами"
    },
    {
      "id": "TC-002",
      "title": "Вход заблокированного пользователя",
      "priority": "P1",
      "technique": [
        "decision_table"
      ],
      "type": "functional",
      "preconditions": [
        "Открыта страница /"
      ],
      "data": {
        "username": "locked_out_user",
        "password": "secret_sauce"
      },
      "steps": [
        {
          "action": "Заполнить Username: locked_out_user"
        },
        {
          "action": "Заполнить Password: secret_sauce"
        },
        {
          "action": "Нажать Login"
        }
      ],
      "expected": "Остаюсь на странице входа, вижу сообщение о блокировке, каталог не открывается"
    },
    {
      "id": "TC-003",
      "title": "Сортировка „Price (low to high)“",
      "priority": "P1",
      "technique": [
        "use_case"
      ],
      "type": "functional",
      "preconditions": [
        "Выполнен вход как standard_user",
        "Открыт каталог"
      ],
      "steps": [
        {
          "action": "Выбрать в сортировке „Price (low to high)“"
        }
      ],
      "expected": "Цены идут по возрастанию: 7.99, 9.99, 15.99, 15.99, 29.99, 49.99"
    }
  ]
}
```

Правила структуры:

- `id` кейса — `TC-001`…`TC-999`; `id` бага — `B-001`…`B-999`.
- `priority` — `P0`…`P3`. `type` — `functional`, `ui`, `usability`, `security`, `performance`, `compatibility`, `accessibility`.
- `technique` — список из карточек [test-design.md](test-design.md); каждая техника из `technique` кейса должна быть описана в `design`.
- `steps` — непустой список `{action, expected?}`; `expected` шага необязателен, но полезен там, где важен промежуточный результат.
- `expected` кейса обязателен: наблюдаемое конечное состояние, при котором кейс считается пройденным.
- `design` обязателен: план без перечня применённых техник не пройдёт валидацию.
- Трассируемость (опционально в кейсе): `source` (непустая строка — например, `"requirement"`, `"PRD §2.1"`, `"dossier"`, `"assumption"`, `"bug_report"`) и `requirement_id` (непустая строка — например, `"REQ-12"`, `"BUG-45"`). Если заданы, выводятся в `report.md` и всегда включаются в `report.json` (`null`, если отсутствуют).
- Фильтр шума (опционально в корне `plan.json`): `ignore_hosts` (список непустых строк — хосты сторонней телеметрии/среды) и `ignore_console_patterns` (список непустых строк — regex или подстроки, игнорируемые как шум; сравнение без учёта регистра).

## results — команда `result`

```bash
python -B <skill>/scripts/webtest.py result "<run_dir>" TC-001 passed \
  --actual "Открылся /inventory.html, 6 товаров" \
  --evidence "<run_dir>/evidence/screenshots/TC-001_01_after_login.png"
python -B <skill>/scripts/webtest.py result "<run_dir>" TC-004 blocked --note "Нет тестовой карты для оплаты"
```

Что важно:

- `passed` и `failed` требуют хотя бы один файл в `--evidence` (обычно скриншот), иначе `validate` не пропустит. Файл должен существовать на момент записи.
- `failed` требует `--actual` и ссылку на баг. Баг можно создать до или после: обе команды связывают их сами.
- Пути доказательств внутри run_dir хранятся относительными — отчёт переносим вместе с папкой. В `report.md` ссылки на файлы внутри `run_dir` остаются относительными, а ссылки на внешние абсолютные пути вне `run_dir` оформляются как URI `file:///`.

Файл `results/TC-001.json` получается таким:

```json
{
  "case_id": "TC-001",
  "status": "passed",
  "executed_at": "2026-12-24T20:41:12+03:00",
  "actual": "Открылся /inventory.html, 6 товаров",
  "evidence": [
    "evidence/screenshots/TC-001_01_after_login.png"
  ]
}
```

## bugs — команда `bug`

```bash
python <skill>/scripts/webtest.py bug "<run_dir>" --case TC-003 --severity major --priority P1 \
  --title "Каталог: сортировка „Price (low to high)“ не меняет порядок товаров у problem_user" \
  --step "Войти как problem_user" \
  --step "Выбрать в сортировке „Price (low to high)“" \
  --step "Сравнить порядок товаров с ценами" \
  --expected "Товары идут от дешёвых к дорогим: 7.99, 9.99, 15.99, 15.99, 29.99, 49.99" \
  --actual "Порядок не изменился: 29.99, 9.99, 15.99, 49.99, 7.99, 15.99" \
  --evidence "<run_dir>/evidence/screenshots/TC-003_01_after_sort.png" \
  --reproducibility "всегда (2/2)"
```

Необязательно: `--preconditions`, `--workaround`, `--console-error "…"` (повторяется), `--type` (`functional` по умолчанию), `--id` (иначе следующий свободный `B-NNN`).

## Шкалы

Серьёзность — влияние дефекта на пользователя и продукт:

| Серьёзность | Когда |
|---|---|
| `critical` | Потеря данных, основной сценарий невозможен, утечка данных, обходного пути нет |
| `major` | Важная функция сломана или даёт неверный результат; обходной путь есть, но неудобен |
| `minor` | Второстепенная функция или удобство страдают, обходной путь простой |
| `trivial` | Косметика, на функциональность не влияет |

Приоритет — как скоро нужно чинить:

| Приоритет | Когда |
|---|---|
| P0 | Чинить сразу, блокирует релиз |
| P1 | Чинить в текущей итерации |
| P2 | Бэклог |
| P3 | Хорошо бы |

Баг — это дефект продукта. Проблемы среды, тестовых данных, сторонней телеметрии — не баги: их место в `observations.md` или в `--note` кейса.

## Пакетный запуск — команда `batch`

Для многошаговых прогонов (особенно на Windows 11, где завершение отдельной команды оболочки закрывает процесс браузера) используй `batch`: все команды выполняются в **одной живой сессии** с `cwd=<run_dir>/raw` и безопасным `pw.run_cli()`.

```bash
python -B <skill>/scripts/webtest.py batch "<run_dir>" steps.json --session webtest
```

Формат `steps.json` (либо `-` для чтения из `stdin`) — список массивов аргументов или объектов `{id?, args, raw?, expect_contains?, expect_regex?, save_log?, filter_noise?}`:

```json
[
  {"id": "open", "args": ["open", "https://example.com/", "--config", "<run_dir>/meta/cli.config.json"]},
  {"id": "shot", "args": ["screenshot", "--filename=<run_dir>/evidence/screenshots/TC-001_01.png"]},
  {"id": "console", "args": ["console", "error"], "save_log": "TC-001_console.log", "filter_noise": true},
  {"id": "title", "args": ["eval", "document.title"], "raw": true, "expect_contains": "Example"}
]
```

Опциональные ключи шага:
- `expect_contains`: строка или список строк — каждая подстрока должна присутствовать в `stdout` (после редактирования секретов).
- `expect_regex`: регулярное выражение (`re.search` по `stdout`); невалидный regex записывается как ошибка assertion.
- `save_log`: относительный путь внутри `evidence/logs/` — сохраняет отредактированный (и при необходимости отфильтрованный) `stdout` (плюс `stderr`, если непуст). Переход `..` и абсолютные пути вне `evidence/logs/` отклоняются.
- `filter_noise`: `bool`; по умолчанию `true` для шагов `console` и `requests`, если в `plan.json` заданы `ignore_hosts` или `ignore_console_patterns`.

В записи результата шага добавляются `assertions: {"passed": bool, "errors": [...]}`, `filtered_lines` (если удалены строки шума) и `log_file` (`evidence/logs/...` при `save_log`). При провале assertion шаг помечается `failed` (учитывается `--stop-on-error`). Сессия закрывается автоматически в конце (если не передан `--keep-open`).

## Доказательства

Имена файлов и подпапки:
- `evidence/screenshots/TC-003_01_before.png`, `evidence/screenshots/TC-003_02_after_sort.png`
- `evidence/snapshots/TC-003_after.yml` (`snapshot --filename=…yml`)
- `evidence/logs/TC-003_console.log`

Для упавшего кейса нужны: скриншот состояния после шага, снапшот структуры, при наличии — `console error` и `requests`.

`observations.md` — свободный текст того, что не стало багом: шум сторонней телеметрии/антивируса в консоли, замечания по удобству без нарушения функции, пожелания. Отчёт вставляет его разделом «Прочие наблюдения».

## report, gate и экспорт

Собирается командой `report` из плана, результатов и багов:
- `--format md` (по умолчанию) → `report.md` (`--lang ru|en`);
- `--format json` → `report.json` (машиночитаемая сводка с кейсами и багами);
- `--format junit` → `report.junit.xml` (JUnit XML для CI/CD).

Метрики: `Покрытие = (passed + failed) / total`, `Прохождение = passed / (passed + failed)` (`blocked` и `skipped` отображаются отдельно и не искажают процент прохождения).

Quality Gate для CI:
```bash
python -B <skill>/scripts/webtest.py gate "<run_dir>" --max-failed 0 --min-coverage 90 --fail-on-severity critical,major
```

Экспорт в TMS и баг-трекеры:
```bash
python -B <skill>/scripts/webtest.py export-cases "<run_dir>" --format testit-csv --out "<run_dir>/exports/cases.csv"
python -B <skill>/scripts/webtest.py export-bugs "<run_dir>" --format tracker-md --out "<run_dir>/exports/bugs_tracker.md"
python -B <skill>/scripts/webtest.py export-bugs "<run_dir>" --format github-md --out "<run_dir>/exports/bugs_github.md"
```
В `export-cases` (CSV) к 9 базовым колонкам в конец добавляются `Source` и `Requirement ID` (порядок существующих колонок не меняется).

## Очистка автоартефактов — команда `prune`

```bash
python -B <skill>/scripts/webtest.py prune "<run_dir>" [--keep-failed-only] [--dry-run]
```

- Работает строго внутри `<run_dir>/raw/` (сама папка `raw/` сохраняется).
- `--keep-failed-only`: если в `results/` есть хотя бы один кейс `failed` или `blocked`, содержимое `raw/` остаётся нетронутым с пояснением в выводе.
- `--dry-run`: только показывает, сколько файлов и байт будет удалено, ничего не удаляя.
