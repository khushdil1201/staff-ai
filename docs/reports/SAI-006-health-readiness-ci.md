# Отчёт по реализации SAI-006: Health, Readiness и CI

## Результат

Добавлены независимый liveness endpoint `/health` и readiness endpoint `/ready`, проверяющий PostgreSQL и Redis. Redis-клиент создаётся без сетевого подключения при старте приложения и закрывается при shutdown. Добавлены тесты, конфигурация Ruff и GitHub Actions workflow.

## Реализация

- `GET /health` всегда отвечает `200 {"status":"ok"}` и не обращается к внешним зависимостям.
- `GET /ready` конкурентно выполняет `SELECT 1` и Redis `PING`. Каждый probe ограничен `HEALTH_CHECK_TIMEOUT` (по умолчанию 3 секунды). Успешный ответ — HTTP 200; ошибка или timeout любой зависимости — HTTP 503.
- Ответ readiness показывает только нейтральные статусы `ok` / `unavailable`. Логи содержат компонент и тип ошибки, но не её потенциально чувствительный текст.
- Redis-клиент и его timeout используют централизованные настройки. При закрытии Redis-клиента очищается кэш клиента; SQLAlchemy engine освобождается даже при ошибке закрытия Redis.
- Docker healthcheck API переключён с `/` на `/ready`.
- Добавлены dev-зависимости Pytest, HTTPX и Ruff, настройки проекта и workflow для Python 3.12. CI запускает lint, проверку форматирования затронутого кода, тесты и валидацию Compose.
- README и `.env.example` обновлены; SAI-006 отмечен выполненным в backlog.

## Изменённые файлы

- `src/staffai/api/routes/health.py`, `src/staffai/api/routes/__init__.py`
- `src/staffai/infrastructure/redis.py`
- `src/staffai/main.py`, `src/staffai/core/config.py`
- `tests/conftest.py`, `tests/test_health.py`
- `.github/workflows/ci.yml`
- `pyproject.toml`, `uv.lock`, `.env.example`, `compose.yaml`, `README.md`
- Промпт: `docs/prompts/01-project-initialization/SAI-006-health-readiness-ci.md`

## Проверки

| Команда / сценарий | Результат |
|---|---|
| `uv sync --locked --all-groups` | Успешно |
| `uv run ruff check .` | Успешно |
| `uv run ruff format --check src/staffai/main.py src/staffai/api/routes src/staffai/infrastructure/redis.py tests` | Успешно |
| `uv run pytest` | 11 тестов пройдены |
| `docker compose config --quiet` | Успешно |
| `git diff --check` | Успешно |
| Реальный запрос к локальному приложению и работающим PostgreSQL/Redis | `/health` вернул `200`; `/ready` вернул `200`, оба компонента — `ok` |

Тесты проверяют независимость liveness, оба состояния readiness-зависимостей, ошибки и timeout PostgreSQL/Redis, отсутствие деталей исключений в HTTP-ответе, закрытие Redis-клиента и освобождение engine при ошибке shutdown.

## Критерии приёмки

1. `/health` отвечает 200 без вызова проверок зависимостей — **выполнено**.
2. `/ready` возвращает 200 только при успехе обеих проверок и 503 при ошибке или timeout — **выполнено**.
3. Ответ readiness не раскрывает детали внутренних ошибок — **выполнено**.
4. Redis закрывается, SQLAlchemy engine освобождается при ошибке закрытия Redis — **выполнено**.
5. Docker healthcheck использует `/ready` — **выполнено**.
6. Тесты не требуют внешних инфраструктурных сервисов — **выполнено**.
7. Локальные Ruff, Pytest и Compose-проверка проходят; workflow настроен — **выполнено**.
8. README обновлён, SAI-006 отмечен выполненным — **выполнено**.

## Ограничения

GitHub Actions workflow не запускался на hosted runner. Docker image не пересобирался, действующие Compose-контейнеры не перезапускались. Для live-проверки приложение запускалось отдельно на локальном порту и обращалось к уже работающим PostgreSQL и Redis; этот процесс остановлен после проверки.

Следующий шаг по backlog — SAI-008: регистрация, подтверждение email, JWT и refresh-сессии.
