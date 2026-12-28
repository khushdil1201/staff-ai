from typing import Literal

from pydantic import BaseModel, Field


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
