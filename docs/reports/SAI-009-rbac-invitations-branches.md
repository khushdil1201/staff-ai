# Отчёт по реализации SAI-009: RBAC, приглашения и филиалы

> Статус: частичная реализация. Модели, миграция, RBAC matrix и локальный HTTP/SQLite integration-suite готовы; live PostgreSQL/SMTP-проверка и hosted CI ещё не выполнены.

## Результат

Добавлены основа нормализованного RBAC, модели филиалов и приглашений, а также API-маршруты для branch CRUD/назначений и invitations.

Membership переведён с строковой роли на `role_id` к seeded roles `owner`, `manager`, `operator`. SAI-008 адаптирован к lookup owner-role при регистрации.

## Реализовано

- Модели `Role`, `Permission`, `RolePermission`.
- Модели `Branch`, `MemberBranch`, `Invitation`.
- Alembic revision `c7f1a2b3d4e5`:
  - создаёт roles/permissions/role_permissions и seed;
  - переносит organization_members.role в role_id;
  - создаёт branches/member_branches/invitations;
  - содержит downgrade в прежнюю строковую роль.
- RBAC permission matrix для owner/manager/operator.
- Protected organization routes для branch create/list/update и назначения/удаления member branch.
- Invitation create/cancel и accept routes; invitation accept связывает active verified user.
- SMTP adapter для invitation письма переиспользует email infrastructure.

## Изменённые файлы

- `docs/prompts/01-project-initialization/SAI-009-rbac-invitations-branches.md`
- `docs/reports/SAI-009-rbac-invitations-branches.md`
- `src/staffai/modules/identity/models.py`
- `src/staffai/modules/identity/__init__.py`
- `src/staffai/modules/organizations/`
- `src/staffai/api/dependencies/auth.py`
- `src/staffai/api/routes/organizations.py`
- `src/staffai/api/routes/auth.py`
- `src/staffai/main.py`
- `migrations/env.py`
- `migrations/versions/c7f1a2b3d4e5_add_rbac_invitations_branches.py`
- `tests/test_rbac.py`
- `tests/test_organizations.py`

## Проверки

- `uv run ruff check .` — успешно.
- `uv run pytest` — 33 теста, успешно.
- `uv run alembic upgrade --sql head` — SQL цепочки сгенерирован офлайн.
- `uv run alembic downgrade --sql head:base` — rollback SQL сгенерирован офлайн.
- `git diff --check` — успешно.

Локальные request-тесты проверяют owner branch CRUD, denial для operator, manager filtering по `member_branches`, отсутствие raw invitation token в ответе и отказ cross-organization назначения.

## Ограничения

- Acceptance не считается полностью закрытым из-за отсутствующих live PostgreSQL/SMTP-проверок и hosted CI.
- Не применялись live migrations к PostgreSQL и не запускался hosted CI.
- Локальный HTTP/SQLite integration-suite не заменяет live PostgreSQL и реальные SMTP-проверки.
- RBAC matrix currently mirrors seeded database grants in application code; production should derive effective permissions from role_permissions rather than relying only on hard-coded matrix.
- MemberBranch cross-organization integrity is enforced by application routes and composite membership FK, but should receive database-level branch organization verification and expanded negative tests.
- Invitation accept route does not create accounts; only active confirmed users can accept.
- Branches, invitations and RBAC require rate limiting and durable invitation email delivery before production.

Следующий шаг по backlog — SAI-010: tenant isolation и негативные тесты доступа.
