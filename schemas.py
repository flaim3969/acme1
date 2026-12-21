"""Pydantic schemas for request validation and response serialisation."""
from datetime import datetime, timezone

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    computed_field,
    field_validator,
)


class ErrorResponse(BaseModel):
    """Body of every error response (matches FastAPI's default ``detail`` format)."""

    detail: str


class UserCreate(BaseModel):
    """Payload for creating an employee account."""

    model_config = ConfigDict(str_strip_whitespace=True)

    email: EmailStr
    full_name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=8, max_length=72)

    @field_validator("password")
    @classmethod
    def password_fits_bcrypt(cls, value: str) -> str:
        """bcrypt only uses the first 72 *bytes*, so reject longer (multi-byte) passwords."""
        if len(value.encode("utf-8")) > 72:
            raise ValueError("password must be at most 72 bytes long")
        return value


class UserOut(BaseModel):
    """Public view of a user (never includes the password hash)."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    email: EmailStr
    full_name: str


class Token(BaseModel):
    """Response of a successful login."""

    access_token: str
    token_type: str = "bearer"


def _to_future_utc(value: datetime) -> datetime:
    """Normalise a datetime to UTC and make sure it lies in the future.

    Naive datetimes (no timezone) are interpreted as UTC.
    """
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    value = value.astimezone(timezone.utc)
    if value <= datetime.now(timezone.utc):
        raise ValueError("event_date must be in the future")
    return value


class EventCreate(BaseModel):
    """Payload for creating an event. ``PUT /events/{id}`` reuses it (full replacement)."""

    model_config = ConfigDict(str_strip_whitespace=True)

    title: str = Field(min_length=1, max_length=200, examples=["Q1 Product Launch"])
    description: str | None = Field(default=None, max_length=2000)
    event_date: datetime = Field(examples=["2027-03-01T10:00:00Z"])
    location: str = Field(min_length=1, max_length=255, examples=["Main Auditorium"])
    max_capacity: int = Field(gt=0, le=100_000, examples=[50])

    @field_validator("event_date")
    @classmethod
    def event_date_in_future(cls, value: datetime) -> datetime:
        """Reject events that are scheduled in the past."""
        return _to_future_utc(value)


class EventUpdate(EventCreate):
    """Payload for ``PUT /events/{id}``: same fields and rules as creation."""


class EventOut(BaseModel):
    """An event together with how full it is."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    description: str | None
    event_date: datetime
    location: str
    max_capacity: int
    created_by: int
    registered_count: int = 0

    @computed_field
    @property
    def spots_left(self) -> int:
        """Remaining seats (never negative)."""
        return max(self.max_capacity - self.registered_count, 0)


class RegistrationOut(BaseModel):
    """A registration as returned after registering."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    event_id: int
    user_id: int
    registered_at: datetime


class RegistrationDetail(RegistrationOut):
    """A registration including the attendee, used when listing an event's attendees."""

    user: UserOut
