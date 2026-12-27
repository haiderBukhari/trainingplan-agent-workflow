from datetime import date
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, field_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Profile(StrictModel):
    athlete_id: str = Field(default="synthetic-athlete", pattern=r"^[a-z0-9-]{1,50}$")
    sport: Literal["running", "cycling", "gym"] = "running"
    goal: str = Field(default="Keep a consistent routine within my available time.", min_length=3, max_length=500)
    week_start: date = date(2027, 1, 4)
    timezone: str = "Asia/Karachi"
    available_days: list[int] = Field(default_factory=lambda: [0, 2, 4, 6], min_length=1, max_length=7)
    weekly_minutes_cap: int = Field(default=180, ge=20, le=900)
    session_minutes_cap: int = Field(default=60, ge=10, le=240)
    max_hard_sessions: int = Field(default=1, ge=0, le=3)
    previous_completed_minutes: int = Field(default=150, ge=0, le=10000)
    recent_completion_percent: int = Field(default=80, ge=0, le=100)
    needs_professional_review: bool = False

    @field_validator("week_start")
    @classmethod
    def monday(cls, value):
        if value.weekday() != 0:
            raise ValueError("week_start must be a Monday in the athlete's local calendar")
        return value

    @field_validator("timezone")
    @classmethod
    def timezone_exists(cls, value):
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError:
            raise ValueError("Use a valid IANA time zone")
        return value

    @field_validator("available_days")
    @classmethod
    def distinct_days(cls, value):
        if len(set(value)) != len(value) or any(day < 0 or day > 6 for day in value):
            raise ValueError("available_days must be unique weekdays from 0 (Monday) to 6")
        return sorted(value)


class Session(StrictModel):
    day: date
    title: str = Field(min_length=1, max_length=100)
    minutes: int = Field(ge=5, le=240, strict=True)
    intensity: Literal["easy", "moderate", "hard"]
    instructions: str = Field(min_length=1, max_length=1200)


class Plan(StrictModel):
    sport: Literal["running", "cycling", "gym"]
    # This is intentionally untrusted; the gate recalculates it from sessions.
    reported_total_minutes: int = Field(ge=0, strict=True)
    rationale: str = Field(min_length=1, max_length=1200)
    sessions: list[Session] = Field(min_length=1, max_length=7)


class Review(StrictModel):
    accepted: bool = Field(strict=True)
    reasons: list[str] = Field(default_factory=list, max_length=10)


class RunRequest(StrictModel):
    profile: Profile = Field(default_factory=Profile)
    mode: Literal["fixture", "live"] = "fixture"
    scenario: Literal["clean", "overload", "unavailable_day", "duplicate_day", "repair_exhausted", "malformed", "timeout", "review_rejects"] = "overload"
