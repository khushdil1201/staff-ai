# SAI-013 — Agent Publication, Pause, and Sandbox Mode

## Goal

Complete the lifecycle layer for AI employees:

- publish an immutable AgentVersion
- track one active version per Agent
- pause/activate/disable Agent
- test an Agent in sandbox mode without real tool writes
- record lifecycle actions
- reversible migration and tests

Do not implement LLM calls, LangGraph, channels, knowledge retrieval or real integrations. Sandbox tool execution must be deterministic and read-only.

## Schema

Update Agent with nullable `active_version_id` FK to `agent_versions.id` using `SET NULL`. Active version must belong to the same agent and organization.

Add `agent_lifecycle_events`:

- id UUID
- organization_id FK cascade
- agent_id FK cascade
- version_id nullable FK set null
- action published/activated/paused/disabled
- actor_user_id
- created_at
- check constraint for action

## Lifecycle rules

- New Agent defaults to draft and active_version_id NULL.
- Publish requires owner/manager, an existing immutable version and no active version? Publishing may replace active version.
- Publishing sets status active and active_version_id to selected version atomically.
- Activate only draft/paused/disabled agent with an active version, and sets status active.
- Pause only active agent and sets status paused.
- Disable owner/manager sets status disabled and removes active version or keeps it for audit? Choose keep active_version_id for rollback/audit, status disabled. Reactivation should remain possible.
- Paused/disabled prevents new sandbox side-effect operations; sandbox is always read-only.

## API

Under `/api/v1/organizations/{organization_id}/agents/{agent_id}`:

- `POST /activate` body `{version_id}`
- `POST /pause`
- `POST /disable`
- `POST /test` body `{message, version_id?}`
- `GET /lifecycle-events`

For existing `POST /activate`, publication and activation are the same operation. `GET` and existing CRUD stay tenant-scoped.

## Sandbox

No external provider, network or state-changing tool.

Return:

```json
{
  "mode": "sandbox",
  "message": "sandbox response",
  "tool_calls": [],
  "side_effects": false
}
```

Tool calls may be simulated only for known permissions. Unknown/disallowed tool names are denied.

## Tests

- draft cannot publish unknown/missing version
- cross-tenant version rejected
- publish atomically sets active version/status
- pause/activate/disable transitions
- invalid transitions rejected
- disabled/paused agent sandbox denied
- sandbox has no side-effect
- lifecycle events and actor are persisted
- migration upgrade/downgrade SQL compiles

## Validation

```bash
uv sync --locked
uv run ruff check .
uv run ruff format --check src/staffai/modules/agents src/staffai/api/routes/agents.py tests migrations
uv run pytest
uv run alembic upgrade --sql head
uv run alembic downgrade --sql head:base
git diff --check
```
