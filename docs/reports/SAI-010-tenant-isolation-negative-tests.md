# Отчёт по реализации SAI-010: Tenant isolation и негативные тесты

## Результат

Добавлен серверный tenant context dependency для organization-scoped routes. Organization identity берётся из URL и сопоставляется с active Organization и active Membership текущего authenticated user.

## Реализовано

- `TenantContext` содержит organization_id, user_id, membership и role_name.
- `get_tenant_context` проверяет существование и статус Organization.
- Отсутствующая или suspended Membership не создаёт tenant context.
- Organization routes получают tenant context через FastAPI dependency.
- Локальные ASGI/SQLite-тесты проверяют denial для:
  - отсутствующей membership в другой organization;
  - suspended organization;
  - operator attempting branch management;
  - manager branch filtering;
  - cross-organization branch assignment.

## Изменённые файлы

- `docs/prompts/01-project-initialization/SAI-010-tenant-isolation-negative-tests.md`
- `docs/reports/SAI-010-tenant-isolation-negative-tests.md`
- `src/staffai/api/dependencies/tenant.py`
- `src/staffai/api/routes/organizations.py`
- `tests/test_organizations.py`

## Проверки

- `uv run ruff check .` — успешно.
- `uv run pytest` — 34 теста пройдены.
- `git diff --check` — успешно.
- Docker daemon недоступен в текущей среде; live PostgreSQL migration и SMTP не запускались.
- Alembic upgrade/downgrade SQL должен быть отдельно повторён после финальной SAI-009 схемы.

## Ограничения

Это не подтверждает PostgreSQL RLS или live tenant isolation. Запросы с organization_id проверяются на application dependency level. Для production нужны live PostgreSQL negative tests, policy/RLS решение или иная доказанная DB-level tenant boundary.

Следующий backlog step — SAI-011: модели AI-агента, CRUD и конфигурации.
