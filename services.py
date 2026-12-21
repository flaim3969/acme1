"""Business logic and database operations.

Everything here is framework-agnostic: functions receive an ``AsyncSession`` and plain
data, and report problems by raising a :class:`ServiceError` subclass. ``main.py``
translates those exceptions into HTTP responses.
"""
import asyncio
from datetime import date, datetime, time, timedelta, timezone
from http import HTTPStatus

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

import auth
import models
import schemas


# ---------------------------------------------------------------------------
# Domain exceptions. Each carries the HTTP status code it should be reported with.
# ---------------------------------------------------------------------------
class ServiceError(Exception):
    """Base class for expected, user-facing errors."""

    status_code: int = HTTPStatus.INTERNAL_SERVER_ERROR


class NotFoundError(ServiceError):
    """The requested resource does not exist."""

    status_code = HTTPStatus.NOT_FOUND


class ConflictError(ServiceError):
    """The request conflicts with the current state (duplicate, event full...)."""

    status_code = HTTPStatus.CONFLICT


class ForbiddenError(ServiceError):
    """The user is logged in but not allowed to do this."""

    status_code = HTTPStatus.FORBIDDEN


class AuthenticationError(ServiceError):
    """Missing, invalid or expired credentials."""

    status_code = HTTPStatus.UNAUTHORIZED


# ---------------------------------------------------------------------------
# Users and authentication
# ---------------------------------------------------------------------------
async def create_user(db: AsyncSession, data: schemas.UserCreate) -> models.User:
    """Create an account; the e-mail address must not be registered yet."""
    email = data.email.lower()
    if await db.scalar(select(models.User.id).where(models.User.email == email)):
        raise ConflictError("Email already registered")

    # bcrypt is deliberately slow, so run it in a thread instead of blocking the event loop.
    hashed_password = await asyncio.to_thread(auth.hash_password, data.password)
    user = models.User(email=email, full_name=data.full_name, hashed_password=hashed_password)
    db.add(user)
    try:
        await db.commit()
    except IntegrityError:
        # Another request registered the same e-mail between our check and the insert.
        await db.rollback()
        raise ConflictError("Email already registered")
    return user


async def authenticate_user(db: AsyncSession, email: str, password: str) -> models.User:
    """Return the user matching the credentials, or raise ``AuthenticationError``."""
    user = await db.scalar(select(models.User).where(models.User.email == email.lower()))
    # Same message for "unknown e-mail" and "wrong password" so attackers learn nothing.
    if user is None or not await asyncio.to_thread(
        auth.verify_password, password, user.hashed_password
    ):
        raise AuthenticationError("Incorrect email or password")
    return user


async def get_user(db: AsyncSession, user_id: int) -> models.User | None:
    """Fetch a user by primary key (``None`` if it does not exist)."""
    return await db.get(models.User, user_id)


# ---------------------------------------------------------------------------
# Events
# ---------------------------------------------------------------------------
def _events_with_counts():
    """Build a SELECT returning ``(Event, number_of_registrations)`` rows.

    Counting in SQL avoids running one extra query per event when listing.
    """
    return (
        select(models.Event, func.count(models.Registration.id))
        .outerjoin(models.Registration, models.Registration.event_id == models.Event.id)
        .group_by(models.Event.id)
    )


def _to_event_out(event: models.Event, registered_count: int) -> schemas.EventOut:
    """Convert an ORM event plus its registration count into the response schema."""
    result = schemas.EventOut.model_validate(event)
    result.registered_count = registered_count
    return result


async def _count_registrations(db: AsyncSession, event_id: int) -> int:
    """Return how many people are registered for an event."""
    return await db.scalar(
        select(func.count(models.Registration.id)).where(
            models.Registration.event_id == event_id
        )
    ) or 0


async def _get_event_owned_by(db: AsyncSession, event_id: int, user_id: int) -> models.Event:
    """Load an event and make sure ``user_id`` created it (for update/delete)."""
    event = await db.get(models.Event, event_id)
    if event is None:
        raise NotFoundError("Event not found")
    if event.created_by != user_id:
        raise ForbiddenError("Only the creator of an event can change or delete it")
    return event


async def create_event(
    db: AsyncSession, data: schemas.EventCreate, user_id: int
) -> schemas.EventOut:
    """Create an event owned by ``user_id``."""
    event = models.Event(**data.model_dump(), created_by=user_id)
    db.add(event)
    await db.commit()
    return _to_event_out(event, registered_count=0)


async def get_event(db: AsyncSession, event_id: int) -> schemas.EventOut:
    """Return one event or raise ``NotFoundError``."""
    row = (
        await db.execute(_events_with_counts().where(models.Event.id == event_id))
    ).first()
    if row is None:
        raise NotFoundError("Event not found")
    return _to_event_out(*row)


async def list_events(
    db: AsyncSession,
    skip: int,
    limit: int,
    title: str | None = None,
    on_date: date | None = None,
) -> list[schemas.EventOut]:
    """Return a page of events ordered by date, optionally filtered.

    Args:
        title: case-insensitive "contains" match on the event title.
        on_date: only events happening on this calendar day (UTC).
    """
    query = _events_with_counts()
    if title:
        # autoescape makes "%" and "_" in the search text match literally.
        query = query.where(models.Event.title.icontains(title.strip(), autoescape=True))
    if on_date:
        day_start = datetime.combine(on_date, time.min, tzinfo=timezone.utc)
        query = query.where(
            models.Event.event_date >= day_start,
            models.Event.event_date < day_start + timedelta(days=1),
        )
    # Filters are applied first, then ordering and pagination.
    query = query.order_by(models.Event.event_date, models.Event.id).offset(skip).limit(limit)
    return [_to_event_out(*row) for row in (await db.execute(query)).all()]


async def update_event(
    db: AsyncSession, event_id: int, data: schemas.EventUpdate, user_id: int
) -> schemas.EventOut:
    """Replace an event's details (creator only)."""
    event = await _get_event_owned_by(db, event_id, user_id)
    registered_count = await _count_registrations(db, event_id)
    if data.max_capacity < registered_count:
        raise ConflictError(
            f"max_capacity cannot be lower than the {registered_count} current registrations"
        )
    for field, value in data.model_dump().items():
        setattr(event, field, value)
    await db.commit()
    return _to_event_out(event, registered_count)


async def delete_event(db: AsyncSession, event_id: int, user_id: int) -> None:
    """Delete an event and all of its registrations (creator only)."""
    event = await _get_event_owned_by(db, event_id, user_id)
    # Remove the registrations explicitly so this also works on databases that do not
    # enforce ON DELETE CASCADE, then remove the event itself.
    await db.execute(delete(models.Registration).where(models.Registration.event_id == event_id))
    await db.delete(event)
    await db.commit()


# ---------------------------------------------------------------------------
# Registrations
# ---------------------------------------------------------------------------
async def register_for_event(
    db: AsyncSession, event_id: int, user_id: int
) -> models.Registration:
    """Register ``user_id`` for an event, enforcing the business rules.

    Rules: the event must exist, the user must not be registered already, and the
    event must still have free seats.
    """
    # FOR UPDATE locks the event row until we commit. Concurrent registrations for the
    # same event therefore queue up, so two people cannot both take the last seat.
    event = (
        await db.execute(
            select(models.Event).where(models.Event.id == event_id).with_for_update()
        )
    ).scalar_one_or_none()
    if event is None:
        raise NotFoundError("Event not found")

    already_registered = await db.scalar(
        select(models.Registration.id).where(
            models.Registration.event_id == event_id,
            models.Registration.user_id == user_id,
        )
    )
    if already_registered:
        await db.rollback()  # releases the row lock straight away
        raise ConflictError("You are already registered for this event")

    if await _count_registrations(db, event_id) >= event.max_capacity:
        await db.rollback()
        raise ConflictError("This event has reached its maximum capacity")

    registration = models.Registration(event_id=event_id, user_id=user_id)
    db.add(registration)
    try:
        await db.commit()
    except IntegrityError:
        # The unique constraint is the last line of defence against double registration.
        await db.rollback()
        raise ConflictError("You are already registered for this event")
    return registration


async def list_registrations(db: AsyncSession, event_id: int) -> list[models.Registration]:
    """Return everyone registered for an event, oldest registration first."""
    if await db.get(models.Event, event_id) is None:
        raise NotFoundError("Event not found")
    query = (
        select(models.Registration)
        .where(models.Registration.event_id == event_id)
        .order_by(models.Registration.registered_at, models.Registration.id)
    )
    return list((await db.scalars(query)).all())


async def cancel_registration(db: AsyncSession, registration_id: int, user_id: int) -> None:
    """Cancel a registration. Allowed for the attendee and for the event's creator."""
    registration = await db.get(models.Registration, registration_id)
    if registration is None:
        raise NotFoundError("Registration not found")
    event = await db.get(models.Event, registration.event_id)
    if user_id not in (registration.user_id, event.created_by):
        raise ForbiddenError("You can only cancel your own registration")
    await db.delete(registration)
    await db.commit()
