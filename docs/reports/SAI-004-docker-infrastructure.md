# Отчёт по реализации SAI-004: Docker Infrastructure

## Цель

Подготовить воспроизводимое локальное Docker-окружение для StaffAI с сервисами:

- FastAPI API
- PostgreSQL 16
- Redis 7

## Выполненные шаги

1. Проверил структуру проекта, `pyproject.toml`, `uv.lock`, `main.py`, конфигурацию Pydantic Settings, `.env.example` и `.gitignore`.
2. Согласовал runtime-платформу проекта с требованием технического задания: Python был изменён на версию 3.12 в `pyproject.toml` и `.python-version`.
3. Обновил `uv.lock` для Python 3.12 командой `uv lock --python 3.12`.
4. Создал multi-stage `Dockerfile` для сборки и запуска backend-приложения.
5. Создал `compose.yaml` с сервисами `api`, `postgres` и `redis`.
6. Добавил именованные volumes `postgres_data` и `redis_data`.
7. Добавил сетевой healthcheck для API, PostgreSQL и Redis.
8. Расширил `.env.example` параметрами приложения и инфраструктуры.
9. Создал `.dockerignore`, исключающий секреты, локальное окружение и служебные артефакты.
10. Дополнил `README.md` разделом Docker Development Setup.
11. Собрал и запустил Docker Compose, проверил API, Swagger UI, PostgreSQL и Redis.
12. Создал Git-коммит с реализацией инфраструктуры.

## Изменения в коде и конфигурации

### Dockerfile

Создан [`Dockerfile`](../../Dockerfile) с двумя stages:

- `builder` устанавливает зависимости и пакет StaffAI через `uv sync --frozen --no-dev`;
- `runtime` копирует готовое виртуальное окружение и исходный код в облегчённый образ Python 3.12 slim.

Backend запускается от непривилегированного пользователя `appuser` с UID `10001`.

Команда запуска контейнера:

```dockerfile
CMD ["uvicorn", "staffai.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

### Docker Compose

Создан [`compose.yaml`](../../compose.yaml).

Сервис `api`:

- собирается из локального Dockerfile;
- публикует порт API;
- ожидает healthy-состояние PostgreSQL и Redis;
- использует внутренние DNS-имена `postgres` и `redis`;
- проверяет работоспособность через `GET /`.

Сервис `postgres`:

- использует образ `postgres:16-alpine`;
- хранит данные в volume `postgres_data`;
- проверяется командой `pg_isready`;
- публикуется только на `127.0.0.1:15432` по умолчанию.

Сервис `redis`:

- использует образ `redis:7-alpine`;
- включает AOF persistence;
- хранит данные в volume `redis_data`;
- проверяется командой `redis-cli ping`;
- публикуется только на `127.0.0.1:16379` по умолчанию.

### Pydantic Settings

В [`core/config.py`](../../src/staffai/core/config.py) добавлены типобезопасные инфраструктурные параметры:

- `APP_PORT`
- `POSTGRES_HOST`
- `POSTGRES_PORT`
- `POSTGRES_DB`
- `POSTGRES_USER`
- `POSTGRES_PASSWORD`
- `REDIS_HOST`
- `REDIS_PORT`
- `REDIS_DB`

Это позволяет API читать общий набор переменных окружения без отключения валидации Pydantic.

### Переменные окружения

В [`.env.example`](../../.env.example) добавлены параметры запуска API, PostgreSQL и Redis.

Значения для контейнера API переопределяются в Compose:

```yaml
POSTGRES_HOST: postgres
POSTGRES_PORT: 5432
REDIS_HOST: redis
REDIS_PORT: 6379
```

Для локального запуска вне Docker используются host-значения `localhost`.

## Команды запуска

Подготовка переменных окружения:

```bash
cp .env.example .env
```

Сборка и запуск всего окружения:

```bash
docker compose up --build -d
```

Просмотр состояния:

```bash
docker compose ps
```

Просмотр логов:

```bash
docker compose logs -f api
docker compose logs -f postgres
docker compose logs -f redis
```

Повторная сборка:

```bash
docker compose build --no-cache
docker compose up -d
```

Остановка контейнеров с сохранением данных:

```bash
docker compose down
```

Предупреждение: следующая команда удаляет постоянные volumes PostgreSQL и Redis вместе с данными:

```bash
docker compose down -v
```

## Команды проверки

Проверка конфигурации:

```bash
docker compose config --quiet
```

Проверка API:

```text
GET http://localhost:8000/
GET http://localhost:8000/docs
```

Проверка PostgreSQL:

```bash
docker compose exec postgres pg_isready
docker compose exec postgres psql -U staff_ai -d staff_ai -c "SELECT 1;"
```

Проверка Redis:

```bash
docker compose exec redis redis-cli ping
```

Ожидаемый ответ Redis: `PONG`.

Проверка локального запуска вне Docker:

```bash
uv sync
uv run uvicorn staffai.main:app --reload --host 127.0.0.1 --port 8000
```

## Результаты проверки

- Docker Compose конфигурация валидна.
- Docker image FastAPI собран успешно.
- API и PostgreSQL используют согласованную версию Python 3.12.
- Сервисы `api`, `postgres` и `redis` запущены.
- Все три healthcheck-состояния получили статус `healthy`.
- `/` и `/docs` ответили HTTP 200.
- PostgreSQL принимает подключения и выполняет `SELECT 1`.
- Redis ответил `PONG`.
- Контейнер API работает от UID `10001`, а не от root.
- `.env` отсутствует внутри runtime-контейнера и исключён из Docker build context.
- Локальный запуск через uvicorn на отдельном порту сохранён.

## Diff изменений

### `.python-version`

```diff
-3.14
+3.12
```

### `pyproject.toml`

```diff
-requires-python = ">=3.14"
+requires-python = ">=3.12"
```

### `src/staffai/core/config.py`

Добавлены переменные инфраструктуры и кэш-функция получения настроек:

```diff
+from functools import lru_cache
 from typing import Literal

 class Settings(BaseSettings):
@@
     API_V1_PREFIX: str = "/api/v1"
     LOG_LEVEL: str = "INFO"
+    APP_PORT: int = 8000
+    POSTGRES_HOST: str = "localhost"
+    POSTGRES_PORT: int = 5432
+    POSTGRES_DB: str = "staff_ai"
+    POSTGRES_USER: str = "staff_ai"
+    POSTGRES_PASSWORD: str = "change_me"
+    REDIS_HOST: str = "localhost"
+    REDIS_PORT: int = 6379
+    REDIS_DB: int = 0

-settings = Settings()
+@lru_cache
+def get_settings() -> Settings:
+    return Settings()
+
+
+settings = get_settings()
```

### `.env.example`

Добавлены параметры, которые используются Docker Compose и локальным приложением:

```diff
 LOG_LEVEL=INFO
+
+APP_PORT=8000
+
+POSTGRES_HOST=localhost
+POSTGRES_PORT=5432
+POSTGRES_HOST_PORT=15432
+POSTGRES_DB=staff_ai
+POSTGRES_USER=staff_ai
+POSTGRES_PASSWORD=change_me
+
+REDIS_HOST=localhost
+REDIS_PORT=6379
+REDIS_HOST_PORT=16379
+REDIS_DB=0
```

### `.dockerignore`

Создан новый файл, исключающий исходный контекст сборки:

```diff
+.git
+.gitignore
+.venv
+.env
+.env.*
+!.env.example
+__pycache__
+*.py[cod]
+.pytest_cache
+.mypy_cache
+.ruff_cache
+.cache
+.idea
+.vscode
+*.log
+build
+dist
+*.egg-info
+.DS_Store
+Thumbs.db
```

### `Dockerfile`

Создан новый multi-stage образ для сборки и runtime:

```diff
+# syntax=docker/dockerfile:1
+
+FROM python:3.12-slim AS builder
+
+COPY --from=ghcr.io/astral-sh/uv:0.13.8 /uv /uvx /bin/
+
+WORKDIR /app
+ENV UV_COMPILE_BYTECODE=1 \
+    UV_LINK_MODE=copy
+
+COPY pyproject.toml uv.lock README.md ./
+COPY src ./src
+
+RUN uv sync --frozen --no-dev
+
+FROM python:3.12-slim AS runtime
+
+ENV PYTHONDONTWRITEBYTECODE=1 \
+    PYTHONUNBUFFERED=1 \
+    PATH="/app/.venv/bin:$PATH"
+
+WORKDIR /app
+
+RUN useradd --create-home --uid 10001 appuser
+
+COPY --from=builder --chown=appuser:appuser /app/.venv /app/.venv
+COPY --chown=appuser:appuser src ./src
+
+USER appuser
+
+EXPOSE 8000
+
+CMD ["uvicorn", "staffai.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

### `compose.yaml`

Создан compose-файл с API, PostgreSQL и Redis:

```diff
+services:
+  api:
+    build:
+      context: .
+      dockerfile: Dockerfile
+    env_file:
+      - path: .env
+        required: false
+    environment:
+      POSTGRES_HOST: postgres
+      POSTGRES_PORT: 5432
+      REDIS_HOST: redis
+      REDIS_PORT: 6379
+    ports:
+      - "${APP_PORT:-8000}:8000"
+    depends_on:
+      postgres:
+        condition: service_healthy
+      redis:
+        condition: service_healthy
+    healthcheck:
+      test: ["CMD", "python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/', timeout=5).read()"]
+      interval: 10s
+      timeout: 5s
+      retries: 5
+      start_period: 10s
+    networks:
+      - staffai

+  postgres:
+    image: postgres:16-alpine
+    environment:
+      POSTGRES_DB: "${POSTGRES_DB:-staff_ai}"
+      POSTGRES_USER: "${POSTGRES_USER:-staff_ai}"
+      POSTGRES_PASSWORD: "${POSTGRES_PASSWORD:-change_me}"
+    ports:
+      - "127.0.0.1:${POSTGRES_HOST_PORT:-15432}:5432"
+    volumes:
+      - postgres_data:/var/lib/postgresql/data
+    healthcheck:
+      test: ["CMD-SHELL", "pg_isready -U \"$${POSTGRES_USER}\" -d \"$${POSTGRES_DB}\""]
+
+  redis:
+    image: redis:7-alpine
+    command: ["redis-server", "--appendonly", "yes"]
+    ports:
+      - "127.0.0.1:${REDIS_HOST_PORT:-16379}:6379"
+    volumes:
+      - redis_data:/data
+    healthcheck:
+      test: ["CMD", "redis-cli", "ping"]
+
+networks:
+  staffai:
+
+volumes:
+  postgres_data:
+  redis_data:
```

### `README.md`

Добавлен раздел Docker Development Setup с подготовкой `.env`, запуском, логами, остановкой, подключением к PostgreSQL, проверкой Redis и доступом к Swagger UI.

Ключевой фрагмент diff:

```diff
+## Docker Development Setup
+
+Для локальной разработки контейнеризуются FastAPI, PostgreSQL 16 и Redis 7.
+
+```bash
+cp .env.example .env
+docker compose up --build -d
+docker compose ps
+docker compose logs -f api
+docker compose exec postgres pg_isready
+docker compose exec redis redis-cli ping
+docker compose down
+docker compose down -v
+```
```

### `uv.lock`

Обновлён lock-файл под Python 3.12. Основное изменение верхнего ограничения:

```diff
-requires-python = ">=3.14"
+requires-python = ">=3.12"
```

## Git-коммит

Изменения зафиксированы коммитом:

```text
f679a32 chore(infrastructure): set up Docker Compose with PostgreSQL and Redis
```
