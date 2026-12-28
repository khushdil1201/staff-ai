# SAI-012 — Agent Versioning and Permission Registry

## Goal

Add immutable agent configuration snapshots and an agent permission registry, without publication or lifecycle activation.

## Scope

- `agent_versions`
- `agent_permissions`
- Create/list/get agent versions
- Replace/list permissions for a version
- Tenant and role checks
- Reversible migration and tests

Do not implement active-version publication, pause/activate, runs, LangGraph, LLM calls or tool execution.

## Agent versions

- UUID id
- organization_id and agent_id tenant FKs
- monotonic positive integer version within agent
- immutable JSON snapshot containing the current agent and configuration fields
- created_at
- unique (agent_id, version)

Creating a version snapshots the current mutable Agent and AgentConfiguration. It must not change the mutable agent/configuration.

## Agent permissions

Store allowed tool names for a specific agent version:

- agent_version_id FK cascade
- tool_name
- unique (agent_version_id, tool_name)
- no permission for unknown tool names

SAI-012 recognizes the README tool registry: search_knowledge, get_branches, get_services, get_service_price, get_available_slots, create_lead, create_booking, get_booking_status, reschedule_booking, cancel_booking, schedule_reminder, request_operator.

## API

Under `/api/v1/organizations/{organization_id}/agents/{agent_id}`:

- `POST /versions` create next snapshot
- `GET /versions` list
- `GET /versions/{version_id}`
- `PUT /versions/{version_id}/permissions` replace allowed tools
- `GET /versions/{version_id}/permissions`

Only owner/manager manage versions/permissions; operator denied.

## Tests

- version numbers increment; snapshot immutable
- cross-tenant agent/version denied
- unknown tool names rejected
- permission replacement removes old tools
- deleting/patching mutable agent/config does not mutate existing snapshots
- offline Alembic upgrade/downgrade

Live PostgreSQL, hosted CI and Docker are limitations unless available.
