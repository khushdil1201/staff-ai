from typing import Literal

from pydantic import BaseModel, Field, field_validator


AgentStatus = Literal["draft", "active", "paused", "disabled"]


class ConfigurationPayload(BaseModel):
    communication_style: str = Field(min_length=1, max_length=255)
    instructions: str | None = None
    branch_ids: list[str] = Field(default_factory=list)
    knowledge_base_ids: list[str] = Field(default_factory=list)
    tool_names: list[str] = Field(default_factory=list)
    limits: dict[str, object] = Field(default_factory=dict)
    escalation: dict[str, object] = Field(default_factory=dict)


class AgentCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    role: str = Field(min_length=1, max_length=255)
    description: str | None = None
    avatar_url: str | None = Field(default=None, max_length=2048)
    greeting: str = Field(min_length=1)
    status: Literal["draft"] = "draft"
    configuration: ConfigurationPayload


class AgentUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    role: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = None
    avatar_url: str | None = None
    greeting: str | None = Field(default=None, min_length=1)
    configuration: ConfigurationPayload | None = None


KNOWN_AGENT_TOOLS = {
    "search_knowledge",
    "get_branches",
    "get_services",
    "get_service_price",
    "get_available_slots",
    "create_lead",
    "create_booking",
    "get_booking_status",
    "reschedule_booking",
    "cancel_booking",
    "schedule_reminder",
    "request_operator",
}


class PermissionsPayload(BaseModel):
    tool_names: list[str]

    @field_validator("tool_names")
    @classmethod
    def validate_tools(cls, tool_names: list[str]) -> list[str]:
        unknown = sorted(set(tool_names) - KNOWN_AGENT_TOOLS)
        if unknown:
            raise ValueError(f"Unknown tools: {', '.join(unknown)}")
        return list(dict.fromkeys(tool_names))


class ActivatePayload(BaseModel):
    version_id: str


class SandboxPayload(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    version_id: str | None = None
