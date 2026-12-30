# Отчёт по реализации SAI-012: Versioning and Permissions

## Результат

Добавлены immutable agent versions и permission registry для конкретной версии. API создаёт snapshots текущего Agent/AgentConfiguration и заменяет разрешённые tool names.

## Реализовано

- `agent_versions` с organization/agent FK, monotonic version number, JSON snapshot и unique `(agent_id, version_number)`.
- `agent_permissions` с version FK и unique `(agent_version_id, tool_name)`.
- POST/LIST agent versions.
- PUT/GET permissions for a version.
- Known README tool allowlist; unknown tools rejected.
- Existing mutable agent/configuration changes do not alter saved snapshots.
- Publication and lifecycle activation are not implemented.

## Проверки

- Ruff: успешно.
- Agent focused tests: 4 passed.
- Full suite: 38 passed.
- Alembic upgrade/downgrade SQL compiled offline.

## Ограничения

Live PostgreSQL, Docker, hosted CI and SMTP are not available. No real LLM or tool execution is introduced.

Следующий шаг — SAI-014: Object storage и загрузка документов.
