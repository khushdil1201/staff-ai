# SAI-010 — Tenant Isolation and Negative Access Tests

## 1. Цель

Реализовать серверную tenant isolation для organization-scoped API поверх SAI-007–009 и добавить негативные тесты доступа.

## 2. Контекст

Не считать организацию из client state или переданного header source of truth. Organization context определяется серверной проверкой URL organization_id и активной Membership текущего authenticated user.

Не реализовывать RLS на этом этапе, если миграция и интеграционные проверки не могут подтвердить его поведение в реальном PostgreSQL.

## 3. Требования

- Добавить typed tenant context dependency с organization_id, user_id, membership_id и role_name.
- Organization-scoped routes должны получать тот же context через FastAPI dependency, а не повторно доверять organization_id из payload.
- Неактивная/отсутствующая membership → 403.
- Неактивная organization → 403.
- Cross-organization branch/member/resource lookup → 404 или нейтральный 403 без раскрытия чужого ресурса.
- Нет tenant context → 403/401 в зависимости от authentication status.
- Сохранить RBAC checks поверх tenant context.
- Не использовать global/implicit tenant ID.

## 4. Тесты

- User in organization A cannot access organization B URL.
- User in A cannot list or modify branches of B.
- Cross-organization branch/member assignment denied.
- Suspended membership denied.
- Suspended organization denied.
- Missing membership denied.
- Owner in A cannot become owner context in B.

Предпочесть SQLite/ASGI tests для локальной реализации и отдельно запустить live PostgreSQL negative tests, если Docker/DB доступны.

## 5. Проверки

```bash
uv run ruff check .
uv run ruff format --check src/staffai/api src/staffai/modules tests
uv run pytest
uv run alembic upgrade --sql head
uv run alembic downgrade --sql head:base
git diff --check
```

Не утверждать live isolation или hosted CI, пока не выполнены live PostgreSQL/CI проверки.
