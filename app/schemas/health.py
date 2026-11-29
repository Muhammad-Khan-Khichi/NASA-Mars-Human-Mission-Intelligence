"""Health-check response models."""

from pydantic import BaseModel, ConfigDict, Field


class HealthResponse(BaseModel):
    """Public health status returned by the API."""

    model_config = ConfigDict(extra="forbid")

    status: str = Field(examples=["ok"])
    environment: str = Field(examples=["development"])
    version: str = Field(examples=["0.1.0"])
