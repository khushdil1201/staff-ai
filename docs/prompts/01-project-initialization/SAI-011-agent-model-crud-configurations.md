# SAI-011 — AI Agent Models, CRUD, and Configurations

## 1. Goal

Add the first tenant-scoped AI employee persistence and CRUD slice:

- `agents`
- `agent_configurations`
- organization-scoped create/list/get/update/delete API
- typed, validated configuration JSON
- tenant/RBAC checks
- Alembic migration and tests

Do not implement versioning, publication, pause/activate workflow, agent runs, LLM calls, LangGraph, knowledge/RAG, channels, or sandbox execution. These belong to SAI-012, SAI-013 and later tasks.

## 2. Scope

Use the existing shared `Base`, organization tenant context and `Membership` authorization. SAI-011 is CRUD/configuration only.

Agent:

- UUID id
- organization_id FK cascade
- name, role, description, avatar_url nullable
- greeting
- status draft/active/paused/disabled
- created_at/updated_at

Configuration:

- UUID id
- agent_id FK cascade
- unique agent_id (single current configuration in SAI-011)
- communication_style
- instructions
- JSON arrays: branch_ids, knowledge_base_ids, tool_names
- JSON object: limits
- JSON object: escalation
- created_at/updated_at

No LLM provider or secret values in configuration.

## 3. API

Mount organization-scoped routes under `/api/v1/organizations/{organization_id}/agents`.

- POST `/` create draft Agent and initial configuration
- GET `/` list agents in the organization
- GET `/{agent_id}` get only if organization matches
- PATCH `/{agent_id}` update agent/configuration fields
- DELETE `/{agent_id}` delete in tenant

Owner/manager access as determined by existing RBAC; operator is denied management. Responses must not expose agents from another organization.

## 4. Migration

Create a reversible migration after SAI-009/SAI-010. Use JSON/JSONB compatible SQLAlchemy JSON. Create FK and constraints. Do not edit prior migrations.

## 5. Tests

Use SQLite/ASGI and focused metadata tests:

- tenant CRUD cannot cross organizations
- denied role cannot manage agents
- create persists draft and configuration
- update cannot move agent to another organization
- delete cascades current configuration
- invalid status/config rejected
- migration SQL upgrade/downgrade compiles

No live LLM/provider calls or external services.

## 6. Documentation and report

Update README backlog and relevant data model/API section. Create `docs/reports/SAI-011-agent-model-crud-configurations.md`. Mark SAI-011 complete only after checks pass and clearly state live DB/CI limitations.
