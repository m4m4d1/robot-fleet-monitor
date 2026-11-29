"""Data model for robot telemetry."""
from datetime import datetime

from pydantic import BaseModel, Field, field_validator, model_validator

from .config import ERROR_CODES, FLOOR, ROBOT_IDS, STATES


class TelemetryIn(BaseModel):
    """One status report from a robot (or from the fleet manager on its behalf)."""

    robot_id: str
    timestamp: datetime | None = Field(None, description="Report time; defaults to now (UTC)")
    state: str = Field(..., description="idle, moving, picking, charging or error")
    x: float = Field(..., ge=0, le=FLOOR["width"], description="Position east of the west wall, metres")
    y: float = Field(..., ge=0, le=FLOOR["height"], description="Position south of the north wall, metres")
    battery: float = Field(..., ge=0, le=100, description="State of charge, %")
    task_id: str | None = Field(None, max_length=24)
    error_code: str | None = None

    @field_validator("robot_id")
    @classmethod
    def known_robot(cls, v: str) -> str:
        if v not in ROBOT_IDS:
            raise ValueError(f"unknown robot '{v}'")
        return v

    @field_validator("state")
    @classmethod
    def known_state(cls, v: str) -> str:
        if v not in STATES:
            raise ValueError(f"unknown state '{v}'")
        return v

    @model_validator(mode="after")
    def error_code_matches_state(self) -> "TelemetryIn":
        if self.error_code is not None and self.error_code not in ERROR_CODES:
            raise ValueError(f"unknown error code '{self.error_code}'")
        if self.state == "error" and self.error_code is None:
            raise ValueError("state 'error' needs an error_code")
        if self.state != "error":
            self.error_code = None
        return self


class Telemetry(TelemetryIn):
    timestamp: datetime
