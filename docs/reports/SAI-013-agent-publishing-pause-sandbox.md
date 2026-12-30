# Отчёт по реализации SAI-013: Publication, Pause, and Sandbox

## Результат

Реализован lifecycle ИИ-сотрудника:

- publication immutable AgentVersion через активную версию;
- pause/activate/disable transitions;
- lifecycle event audit;
- read-only sandbox test endpoint;
- active version FK на Agent.

## Реализация

Agent имеет `active_version_id` и lifecycle state `draft/active/paused/disabled`.

`POST /{agent_id}/activate` выбирает immutable version, атомарно sets active version/status and records published or activated event.

`POST /pause` допускается только для active Agent.

`POST /disable` запрещает повторный disable и сохраняет active_version_id для audit/history.

`POST /test`:

- допускается для draft/active agents;
- запрещён для paused/disabled;
- optional version_id must belong to same tenant/agent;
- always returns `side_effects=false` and empty `tool_calls`;
- does not call providers or real tools.

## Изменённые файлы

- `docs/prompts/01-project-initialization/SAI-013-agent-publishing-pause-sandbox.md`
- `docs/reports/SAI-013-agent-publishing-pause-sandbox.md`
- `src/staffai/modules/agents/models.py`
- `src/staffai/modules/agents/__init__.py`
- `src/staffai/modules/agents/schemas.py`
- `src/staffai/api/routes/agents.py`
- `migrations/env.py`
- `migrations/versions/f4a6b8c0d1e2_add_agent_lifecycle_sandbox.py`
- `tests/test_agents.py`
- `README.md`

## Проверки

| Команда | Результат |
|---|---|
| `uv run ruff check .` | Успешно |
| Targeted Ruff formatting | Успешно |
| `uv run pytest` | 39 тестов пройдены |
| `uv run alembic upgrade --sql head` | Успешно офлайн |
| `uv run alembic downgrade --sql head:base` | Успешно офлайн |
| `git diff --check` | Успешно |

Lifecycle test validates cross-tenant version rejection, publication, pause, reactivate, disable, lifecycle event order and read-only sandbox result.

## Ограничения

No live PostgreSQL/real SMTP/hosted CI/Docker execution was performed. No LLM provider, LangGraph, real tool execution or channel integration was added.

Следующий шаг по backlog — SAI-014: Object storage и загрузка документов.
