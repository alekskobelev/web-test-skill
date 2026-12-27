# CI/CD и вынос `web-test` в отдельный репозиторий

**Язык:** **RU** | [EN](en/ci-cd.md)

Скилл `web-test` не привязан к одной CI-платформе. Вся логика проверок вынесена в единый скрипт **[scripts/ci_check.py](../scripts/ci_check.py)**, а конфиги для **GitHub Actions**, **GitLab CI** и **Jenkins** — тонкие обёртки вокруг него.

---

## 1. Единая проверка (`scripts/ci_check.py`)

Запускается одинаково локально и в любом CI:

```bash
# Базовая проверка: unittest + чистота корня + окончания строк (LF/CRLF)
python -B scripts/ci_check.py

# Опциональный реальный браузерный smoke-тест (локальная HTML-фикстура + headless Chrome)
python -B scripts/ci_check.py --skip-tests --browser-smoke
```

Что проверяет:
1. Полный набор `python -B -m unittest discover -s tests -v`.
2. Чистоту корня скилла (`webtest.check_skill_root()` — нет мусорных файлов и `__pycache__`).
3. Окончания строк в соответствии с `.gitattributes` (`scripts/pw`, `*.sh`, `*.py`, `*.md`, `*.yml`, `*.json` — `LF`; `*.cmd`, `*.ps1` — `CRLF`).

---

## 2. Поддерживаемые CI-платформы

| Платформа | Файл | Обычный push/PR | Опциональный `browser-smoke` |
|---|---|---|---|
| **GitHub Actions** | [.github/workflows/ci.yml](../.github/workflows/ci.yml) | Матрица `ubuntu-latest` + `windows-latest` × Python `3.12`/`3.13` | `workflow_dispatch` (`browser_smoke=true`) и еженедельный `schedule` (`cron: "0 4 * * 1"`) |
| **GitLab CI** | [.gitlab-ci.yml](../.gitlab-ci.yml) | `unit_linux` (`python:3.12-slim`) + опциональный `unit_windows` | `schedule` или ручной запуск (`when: manual`) |
| **Jenkins** | [Jenkinsfile](../Jenkinsfile) | Declarative stage `Check (Tests, Root, EOL)` (`sh` / `bat`) | Параметр сборки `BROWSER_SMOKE = true` |

> Все CI-шаблоны с `browser-smoke` используют **Node.js 26** (`> 25`) и закреплённый `@playwright/cli@0.1.27`.

---

## 3. Запуск в Docker и API-синхронизация (`sync-bugs`)

```bash
# Сборка и проверка в изолированном контейнере (Node 26 + Python 3 + playwright-cli + Chromium)
docker compose build
docker compose run --rm web-test
docker compose run --rm web-test python3 -B scripts/ci_check.py

# Синхронизация багов по REST API (токены только из env, идемпотентность в meta/sync-state.json)
# Провайдеры: github (GITHUB_TOKEN), yandex-tracker (YANDEX_TRACKER_TOKEN + YANDEX_TRACKER_ORG_ID),
#             webhook (WEBTEST_SYNC_WEBHOOK_URL, опционально WEBTEST_SYNC_WEBHOOK_TOKEN для TestIT/REST)
python -B scripts/webtest.py sync-bugs "<run_dir>" --provider github --target owner/repo --dry-run
```

## 4. Quality Gate и регрессионный `diff` в пайплайне

После прогона тестов против вашего стенда:

```bash
# 1. Сгенерировать JUnit XML и JSON-отчёт
python -B scripts/webtest.py report "<run_dir>" --format junit
python -B scripts/webtest.py report "<run_dir>" --format json

# 2. Проверить порог качества (вернёт exit 1 при нарушении)
python -B scripts/webtest.py gate "<run_dir>" \
  --max-failed 0 \
  --min-coverage 90 \
  --fail-on-severity critical,major

# 3. Сравнить с предыдущим прогоном (exit 1 при регрессиях или новых critical/major багах)
python -B scripts/webtest.py diff "<prev_run_dir>" "<run_dir>" \
  --format md --out "<run_dir>/diff.md" --fail-on-regression
```

Что архивировать как артефакты CI:
- `web-test-runs/**/report.junit.xml` — публикация результатов в интерфейсе тестов (GitLab, Jenkins, GitHub);
- `web-test-runs/**/report.md`, `report.json`, `diff.md` — отчёты;
- `web-test-runs/**/evidence/**` — скриншоты, снапшоты и логи.

---

## 4. Как вынести `web-test/` в отдельный git-репозиторий

Если сейчас папка лежит внутри общего каталога без собственного репозитория, вынести её можно так:

```bash
cd /path/to/web-test
git init -b main
git status                  # убедитесь, что web-test-runs/ и __pycache__/ игнорируются (.gitignore)
git add .
git commit -m "feat: initial web-test skill with cross-CI support"

# Для GitHub:
git remote add origin https://github.com/<org>/<repo>.git
git push -u origin main

# Или для GitLab:
git remote add origin https://gitlab.com/<group>/<repo>.git
git push -u origin main

# Для Jenkins:
# Создайте Pipeline job → "Pipeline script from SCM" → укажите URL репозитория и Script Path: Jenkinsfile
```

### Совет перед первым коммитом

Проверьте, что локальная проверка зелёная:

```bash
python -B scripts/ci_check.py
```

Если команда завершилась с кодом `0`, первый CI-прогон на GitHub / GitLab / Jenkins пройдёт штатно.
