# web-test

[![CI](https://github.com/alekskobelev/web-test-skill/actions/workflows/ci.yml/badge.svg)](https://github.com/alekskobelev/web-test-skill/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg)
![Node.js 22+ LTS](https://img.shields.io/badge/Node.js-22%2B%20LTS%20%7C%2026%2B%20rec-339933.svg)

**Язык:** **RU** | [EN](README.en.md)

Скилл для сквозного black-box тестирования сайтов и веб-приложений в реальном браузере через **`@playwright/cli` 0.1.27** — от запроса и тест-дизайна до скриншотов, баг-репортов и отчёта.

> **Для тестировщика:** начните с [docs/tester-guide.md](docs/tester-guide.md) — там пошаговая инструкция простым языком, готовые шаблоны заданий (copy-paste) и чек-лист приёмки отчёта.
> **Для AI-агента:** основная инструкция находится в [SKILL.md](SKILL.md).

## Что умеет

- Открывает сайт в реальном headless Chrome и действует как пользователь (клики, ввод, навигация, мобильный вид, печать).
- Подбирает техники тест-дизайна (`smoke`, `decision_table`, `boundary_value`, `state_transition`, `error_guessing`, `accessibility`, `security`, `performance` и др.) и **записывает ожидаемый результат до прогона**.
- Сохраняет доказательства в строгую структуру папок с датой и временем запуска (`evidence/screenshots/`, `evidence/snapshots/`, `evidence/logs/`).
- Формирует баг-репорты, автоматически связывает их с упавшими кейсами и маскирует секреты (`Authorization`, `Cookie`, `token`, `password`, `api_key`).
- Проверяет целостность прогона и чистоту рабочей папки (`validate --check-root --strict`).
- Собирает отчёт в `Markdown` (`ru`/`en`), `JSON` и `JUnit XML`, экспортирует кейсы в CSV (TestIT) и баги в Markdown (Яндекс Трекер / GitHub Issues).

## Требования

- **Python 3.10+** (только стандартная библиотека, `pip install` не нужен)
- **Node.js 22+ LTS** (**26+ рекомендуется** — на `22–25` `doctor` и `setup` выдают `[warn]`)
- **Google Chrome** (или готовый Docker-образ ниже)

> На **Windows 11** используйте `python` или `py` — команда `python3` часто указывает на заглушку Microsoft Store. Git Bash / `sh` не требуются: в скилле есть встроенные `scripts/pw.py`, `scripts/pw.cmd`, `scripts/pw.ps1` и команда `webtest.py pw` / `batch`.

## Быстрая проверка среды

```bash
# macOS / Linux (диагностика; добавьте --install для глобальной установки @playwright/cli@0.1.27)
sh scripts/setup.sh

# Windows 11 (диагностика; добавьте -Install для глобальной установки @playwright/cli@0.1.27)
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\setup.ps1
```

Или напрямую: `python -B scripts/webtest.py doctor` (`python3` на macOS/Linux).

## Запуск в Docker (без локальной установки)

Для ограниченных корпоративных машин без Python, Node.js или Chrome:

```bash
docker compose build
docker compose run --rm web-test                                   # проверка doctor
docker compose run --rm web-test python3 -B scripts/ci_check.py    # полная проверка
```

Прогоны сохраняются на хосте через volume `./web-test-runs:/app/web-test-runs`.

## Подключение скилла

Папка скилла самодостаточна (нужны `SKILL.md`, `scripts/`, `references/`). Подключите её в ваш AI-инструмент:

- **Antigravity:** скопируйте папку `web-test` в директорию скиллов проекта или пользователя (либо откройте её как рабочий каталог). В чате просто опишите задачу тестирования — агент сам подхватит `SKILL.md`.
- **Claude Code / Codex / Cursor / VS Code / JetBrains AI и другие агенты:** добавьте папку в каталог скиллов или начните чат с `Прочитай <путь>/SKILL.md и следуй ему.` Подробная пошаговая таблица для любого IDE (включая чаты без терминала) — в [docs/tester-guide.md](docs/tester-guide.md#как-подключить-и-вызвать-скилл-любое-ide-и-любой-агент).

## Быстрый старт за 3 шага

1. Убедитесь, что `webtest.py doctor` показывает три `[ok]` (`node`, `playwright-cli`, `chrome`).
2. Дайте агенту понятное задание, например:
   ```text
   Протестируй https://www.saucedemo.com/ с помощью скилла web-test:
   проверь вход под standard_user, сортировку по цене и добавление товара в корзину.
   Нужен отчёт на русском со скриншотами и списком багов.
   ```
3. Откройте итоговый отчёт в папке прогона:
   ```text
   web-test-runs/YYYY-MM-DD_HH-MM-SS_<host>_<slug>/report.md
   ```

## Структура папки прогона

```text
web-test-runs/YYYY-MM-DD_HH-MM-SS_<host>_<slug>/
├── plan.json                 # план: техники, атомарные кейсы, ожидания до прогона
├── observations.md           # наблюдения и шум среды (не баги)
├── report.md                 # итоговый отчёт для человека
├── report.json               # опционально: машиночитаемый отчёт
├── report.junit.xml          # опционально: JUnit XML для CI/CD
├── meta/cli.config.json      # конфиг playwright-cli (outputDir -> raw/)
├── results/TC-001.json       # вердикт по каждому кейсу
├── bugs/B-001.json           # баг-репорты
├── evidence/
│   ├── screenshots/          # *.png
│   ├── snapshots/            # *.yml / *.yaml
│   └── logs/                 # *.log / *.txt / *.json
├── exports/                  # опционально: CSV / Markdown для TMS и трекеров
└── raw/                      # автоснапшоты и cwd для pw/batch
```

Папка `web-test-runs/` добавлена в `.gitignore` и не засоряет репозиторий.

## Короткая врезка для AQA и CI/CD

```bash
# Отчёты для пайплайнов
python -B scripts/webtest.py report "<run_dir>" --format json
python -B scripts/webtest.py report "<run_dir>" --format junit

# Quality Gate и регрессионное сравнение двух прогонов
python -B scripts/webtest.py gate "<run_dir>" --max-failed 0 --min-coverage 90 --fail-on-severity critical,major
python -B scripts/webtest.py diff "<prev_run_dir>" "<run_dir>" --format md --out "<run_dir>/diff.md" --fail-on-regression

# Единая CI-проверка (тесты + чистота корня + окончания строк)
python -B scripts/ci_check.py

# Экспорт в TestIT, Яндекс Трекер и GitHub Issues
python -B scripts/webtest.py export-cases "<run_dir>" --format testit-csv --out "<run_dir>/exports/cases.csv"
python -B scripts/webtest.py export-bugs "<run_dir>" --format tracker-md --out "<run_dir>/exports/bugs_tracker.md"
python -B scripts/webtest.py export-bugs "<run_dir>" --format github-md --out "<run_dir>/exports/bugs_github.md"

# Опциональная API-синхронизация (токены только из env; сначала --dry-run)
python -B scripts/webtest.py sync-bugs "<run_dir>" --provider github --target owner/repo --dry-run
python -B scripts/webtest.py sync-bugs "<run_dir>" --provider yandex-tracker --target QA --dry-run
python -B scripts/webtest.py sync-bugs "<run_dir>" --provider webhook --target https://tms.example.com/hook --dry-run

# Очистка автоснапшотов после прогона (сохраняет raw/, если есть failed/blocked)
python -B scripts/webtest.py prune "<run_dir>" --keep-failed-only

# Запуск тестов самого скилла (без сторонних зависимостей; совместимы с pytest)
python -B -m unittest discover -s tests -v
```

CI-конфигурации (GitHub Actions, GitLab CI, Jenkins): [docs/ci-cd.md](docs/ci-cd.md), [.github/workflows/ci.yml](.github/workflows/ci.yml), [.gitlab-ci.yml](.gitlab-ci.yml), [Jenkinsfile](Jenkinsfile).

## Документация

| Файл | Для кого | Содержание |
|---|---|---|
| [docs/tester-guide.md](docs/tester-guide.md) | Тестировщик (Manual QA) | Инструкция, шаблоны заданий, приёмка отчёта, частые проблемы |
| [docs/examples/sample-report.md](docs/examples/sample-report.md) | Все | Обезличенный пример готового отчёта о тестировании |
| [docs/ci-cd.md](docs/ci-cd.md) | AQA / DevOps | Единый `ci_check.py`, GitHub Actions, GitLab CI, Jenkins, вынос в отдельный git-репо |
| [SKILL.md](SKILL.md) | AI-агент | Операционный плейбук (этапы 0–5, DoD, правила чистоты корня) |
| [references/test-design.md](references/test-design.md) | Агент и QA | 17 техник тест-дизайна, правило атомарности и приоритеты |
| [references/artifacts.md](references/artifacts.md) | Агент и AQA | Схема `plan.json`, `results/`, `bugs/`, `batch`, `prune`, экспорт |
| [references/playwright-cli.md](references/playwright-cli.md) | Агент и AQA | Команды браузера и особенности Windows 11 / PowerShell |
| [references/saucedemo.md](references/saucedemo.md) | Агент и QA | Учебное досье на `https://www.saucedemo.com/` |
