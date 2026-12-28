# SAI-009 — RBAC, Invitations, and Branches

## 1. Роль

Ты — Senior Python Backend Engineer с опытом FastAPI, SQLAlchemy 2.x, PostgreSQL, RBAC, invitation flows и Pytest.

Работай в StaffAI поверх реализованных SAI-007 и SAI-008. Сохраняй существующие пользовательские изменения и не редактируй ранее применённые миграции.

## 2. Подготовка

Изучи `git status`, README, identity-модели, auth routes, Alembic revision chain и тесты. Не предполагай наличие компонентов. Не создавай Git-коммит без отдельного запроса.

Выбранные решения:

- RBAC нормализован через `roles`, `permissions`, `role_permissions`; базовые роли seed: `owner`, `manager`, `operator`.
- Приглашения доставляются через существующий SMTP.
- Реализуются CRUD филиалов и ограничения доступа участника к филиалам через `member_branches`.

## 3. Цель

Добавить:

- нормализованные роли и permissions;
- проверку RBAC для операций организации и филиалов;
- приглашения пользователей в организацию;
- CRUD филиалов;
- ограничения доступа member к конкретным филиалам;
- миграцию и тесты.

Не реализовывать SAI-010 tenant middleware/object-level isolation как отдельную универсальную платформу.

## 4. Схема

Сохрани публичную семантику ролей SAI-007/008. Переведи `organization_members.role` со string на FK `role_id`, сохранив seeded UUID-нейтральные имена ролей. Миграция создаёт roles/permissions/role_permissions, сопоставляет существующие owner/manager/operator и удаляет старый string column только после заполнения FK.

Минимально необходимые permissions по домену:

- `organization.settings.manage`
- `organization.members.manage`
- `organization.members.invite`
- `branches.read`
- `branches.manage`
- `branches.assign_members`

Названия permission могут быть code вместо dotted string, если public API и миграция используются последовательно.

Таблицы:

- `roles`: UUID, name unique, description;
- `permissions`: UUID, code unique, description;
- `role_permissions`: composite role_id/permission_id;
- `branches`: organization FK cascade, UUID, name, address nullable, timezone, status active/suspended/archived, timestamps;
- `member_branches`: composite `(member_organization_id, member_user_id, branch_id)` либо эквивалентная FK-связь к membership composite key; branch FK cascade;
- `invitations`: UUID, organization FK cascade, invited email, role_id, invited_by FK, token_hash unique, status pending/accepted/expired/cancelled, expires_at, timestamps.

Все tenant-таблицы должны содержать organization_id или явно ссылаться на membership/branch с organization context. Ограничения FK должны предотвращать смешивание organizations.

## 5. RBAC

Реализуй разрешённый/запрещённый deny model для стандартных ролей:

- owner — все organization/branch/member permissions;
- manager — member read/invite/manage, branches read/manage/assign_members в разрешённых филиалах;
- operator — branches read для разрешённых филиалов; без управления организацией/участниками.

Сервис должен проверять effective permissions по роли и member status. Не доверять client-supplied role/organization IDs для authorization. Для owner bypass не должен обходить suspended/blocked organization/member status.

`Super Admin` не является обязательной DB-ролью этого этапа.

## 6. Invitations

Endpoints под `/api/v1/organizations/{organization_id}`:

- `POST /invitations` owner/manager с разрешением invite создаёт pending invitation, сохраняет только token hash и отправляет письмо через SMTP.
- `POST /invitations/{invitation_id}/cancel` отменяет pending invitation.
- `POST /auth/invitations/{token}/accept` принимает pending invitation и связывает существующего active-подтверждённого пользователя с организацией.

Если invited email отсутствует в системе, accept должен безопасно сообщить о регистрации или существующей модели account creation без раскрытия данных. Не реализовывать account creation за пределами SAI-008.

Не включать raw invitation token в БД, logs или API responses.

## 7. Branches

Endpoints:

- `POST /organizations/{organization_id}/branches`
- `GET /organizations/{organization_id}/branches`
- `PATCH /organizations/{organization_id}/branches/{branch_id}`
- `POST /organizations/{organization_id}/branches/{branch_id}/members`
- `DELETE /organizations/{organization_id}/branches/{branch_id}/members/{user_id}`

Создание/изменение требует branch manage. Назначение участников требует branches.assign_members. Чтение списка требует branches.read. Для manager/operator фильтровать branches по `member_branches`; owner видит все.

Не использовать member_branches как implicit allow-all. Для ролей с ограниченным доступом отсутствие строк means no access.

## 8. Тесты

Без PostgreSQL/Redis/реального SMTP:

- seeded roles/permissions и owner/manager/operator grants;
- запрещённые combinations и suspended membership;
- нельзя назначить permission/роль, которой нет в БД;
- invite создаёт только token hash и neutralizes expired/cancelled;
- SMTP test transport подменён;
- accept связывает active verified user с role;
- branch CRUD authorization;
- branch access filtering для manager/operator;
- нельзя назначить member branch из другой organization;
- migration upgrade/downgrade SQL формируется офлайн.

## 9. Документация

Обновить `.env.example`/README только для SAI-009. Отметить SAI-009 выполненной только после проверок. Создать отчёт `docs/reports/SAI-009-rbac-invitations-branches.md` с точными результатами и limitations.

## 10. Проверки

Запустить:

```bash
uv sync --locked
uv run ruff check .
uv run ruff format --check src/staffai/modules src/staffai/api/routes tests migrations
uv run pytest
uv run alembic upgrade --sql head
uv run alembic downgrade --sql head:base
git diff --check
```

Acceptance:

1. Нормализованные seeded RBAC tables и owner/manager/operator permissions соответствуют семантике.
2. Membership использует role FK; миграция безопасно переносит существующие строки.
3. Invitations отправляются через SMTP, raw token не сохраняется/не логируется.
4. Branches и member_branches работают с organization/branch constraints.
5. Authorization denies unauthorized/suspended и filters branch access.
6. Tests/lock/Ruff/offline migration pass.
7. README/backlog/report factual.
