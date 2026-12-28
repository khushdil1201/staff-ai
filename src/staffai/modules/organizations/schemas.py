from pydantic import BaseModel, EmailStr, Field


class BranchCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    address: str | None = Field(default=None, max_length=512)
    timezone: str = Field(default="UTC", min_length=1, max_length=64)


class BranchUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    address: str | None = Field(default=None, max_length=512)
    timezone: str | None = Field(default=None, min_length=1, max_length=64)
    status: str | None = None


class InvitationCreate(BaseModel):
    email: EmailStr
    role: str = Field(pattern="^(owner|manager|operator)$")
