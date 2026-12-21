"""API endpoints and application entry point.

Routes stay thin on purpose: they declare the HTTP contract (paths, schemas, status
codes) and delegate all real work to ``services.py``.
"""
import datetime as dt
from contextlib import asynccontextmanager
from http import HTTPStatus
from typing import Annotated

from fastapi import Depends, FastAPI, Query, Request, status
from fastapi.responses import JSONResponse
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from sqlalchemy.ext.asyncio import AsyncSession

import auth
import models
import schemas
import services
from db import get_db, init_models


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Create the database tables when the application starts."""
    await init_models()
    yield


app = FastAPI(
    title="Acme Corp Event Management API",
    description=(
        "Internal API for creating company events, registering attendees and "
        "tracking registrations. Viewing events is public; everything else needs "
        "a JWT (log in via `POST /auth/login`, then use the **Authorize** button)."
    ),
    version="1.0.0",
    lifespan=lifespan,
)

# Shorthand for the per-request database session dependency.
DB = Annotated[AsyncSession, Depends(get_db)]

ERROR_DESCRIPTIONS = {
    HTTPStatus.UNAUTHORIZED: "Authentication required, or invalid/expired token",
    HTTPStatus.FORBIDDEN: "You are not allowed to do this",
    HTTPStatus.NOT_FOUND: "Event or registration does not exist",
    HTTPStatus.CONFLICT: "Duplicate registration, event full, or other conflict",
}


def error_responses(*codes: HTTPStatus) -> dict:
    """Build the ``responses=`` argument that documents error codes in Swagger UI."""
    return {
        int(code): {"model": schemas.ErrorResponse, "description": ERROR_DESCRIPTIONS[code]}
        for code in codes
    }


@app.exception_handler(services.ServiceError)
async def handle_service_error(request: Request, exc: services.ServiceError) -> JSONResponse:
    """Turn any business-rule error raised in ``services.py`` into a JSON error response."""
    headers = None
    if exc.status_code == HTTPStatus.UNAUTHORIZED:
        headers = {"WWW-Authenticate": "Bearer"}  # required by the HTTP spec for 401
    return JSONResponse(
        status_code=exc.status_code, content={"detail": str(exc)}, headers=headers
    )


# ---------------------------------------------------------------------------
# Authentication
# ---------------------------------------------------------------------------
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")


async def get_current_user(
    token: Annotated[str, Depends(oauth2_scheme)], db: DB
) -> models.User:
    """Dependency: resolve the ``Authorization: Bearer`` token to a user, or answer 401."""
    user_id = auth.decode_access_token(token)
    user = await services.get_user(db, user_id) if user_id is not None else None
    if user is None:
        raise services.AuthenticationError("Invalid or expired token")
    return user


# Add this to a route's parameters to make the route require a logged-in user.
CurrentUser = Annotated[models.User, Depends(get_current_user)]


@app.post(
    "/auth/register",
    response_model=schemas.UserOut,
    status_code=status.HTTP_201_CREATED,
    tags=["Auth"],
    summary="Create an employee account",
    responses=error_responses(HTTPStatus.CONFLICT),
)
async def register_user(data: schemas.UserCreate, db: DB):
    """Create a new employee account (the e-mail address must be unused)."""
    return await services.create_user(db, data)


@app.post(
    "/auth/login",
    response_model=schemas.Token,
    tags=["Auth"],
    summary="Log in and receive an access token",
    responses=error_responses(HTTPStatus.UNAUTHORIZED),
)
async def login(form: Annotated[OAuth2PasswordRequestForm, Depends()], db: DB):
    """Exchange e-mail (sent as ``username``) and password for a JWT access token."""
    user = await services.authenticate_user(db, form.username, form.password)
    return schemas.Token(access_token=auth.create_access_token(user.id))


# ---------------------------------------------------------------------------
# Events
# ---------------------------------------------------------------------------
SkipParam = Annotated[int, Query(ge=0, description="Number of events to skip")]
LimitParam = Annotated[int, Query(ge=1, le=500, description="Maximum events to return")]


@app.post(
    "/events",
    response_model=schemas.EventOut,
    status_code=status.HTTP_201_CREATED,
    tags=["Events"],
    summary="Create a new event",
    responses=error_responses(HTTPStatus.UNAUTHORIZED),
)
async def create_event(data: schemas.EventCreate, db: DB, user: CurrentUser):
    """Create an event. Requires authentication; the caller becomes its owner."""
    return await services.create_event(db, data, user.id)


@app.get(
    "/events",
    response_model=list[schemas.EventOut],
    tags=["Events"],
    summary="Retrieve all events (public)",
)
async def list_events(
    db: DB,
    skip: SkipParam = 0,
    limit: LimitParam = 100,
    title: Annotated[
        str | None, Query(description="Only events whose title contains this text")
    ] = None,
    date: Annotated[
        dt.date | None, Query(description="Only events on this day, e.g. 2026-11-20 (UTC)")
    ] = None,
):
    """List events, soonest first.

    Paginate with ``skip``/``limit`` and narrow the result with ``title`` and ``date``.
    """
    return await services.list_events(db, skip, limit, title=title, on_date=date)


@app.get(
    "/events/{event_id}",
    response_model=schemas.EventOut,
    tags=["Events"],
    summary="Retrieve a specific event (public)",
    responses=error_responses(HTTPStatus.NOT_FOUND),
)
async def get_event(event_id: int, db: DB):
    """Return one event, including how many seats are taken."""
    return await services.get_event(db, event_id)


@app.put(
    "/events/{event_id}",
    response_model=schemas.EventOut,
    tags=["Events"],
    summary="Update an existing event",
    responses=error_responses(
        HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN, HTTPStatus.NOT_FOUND, HTTPStatus.CONFLICT
    ),
)
async def update_event(event_id: int, data: schemas.EventUpdate, db: DB, user: CurrentUser):
    """Replace an event's details. Only the event's creator may do this."""
    return await services.update_event(db, event_id, data, user.id)


@app.delete(
    "/events/{event_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["Events"],
    summary="Delete an event",
    responses=error_responses(
        HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN, HTTPStatus.NOT_FOUND
    ),
)
async def delete_event(event_id: int, db: DB, user: CurrentUser) -> None:
    """Delete an event and its registrations. Only the event's creator may do this."""
    await services.delete_event(db, event_id, user.id)


# ---------------------------------------------------------------------------
# Registrations
# ---------------------------------------------------------------------------
@app.post(
    "/events/{event_id}/registrations",
    response_model=schemas.RegistrationOut,
    status_code=status.HTTP_201_CREATED,
    tags=["Registrations"],
    summary="Register for an event",
    responses=error_responses(HTTPStatus.UNAUTHORIZED, HTTPStatus.NOT_FOUND, HTTPStatus.CONFLICT),
)
async def register_for_event(event_id: int, db: DB, user: CurrentUser):
    """Register the logged-in employee. Fails with 409 if already registered or full."""
    return await services.register_for_event(db, event_id, user.id)


@app.get(
    "/events/{event_id}/registrations",
    response_model=list[schemas.RegistrationDetail],
    tags=["Registrations"],
    summary="View all registrations for an event",
    responses=error_responses(HTTPStatus.UNAUTHORIZED, HTTPStatus.NOT_FOUND),
)
async def list_event_registrations(event_id: int, db: DB, user: CurrentUser):
    """List the attendees of an event (requires login because it shows e-mail addresses)."""
    return await services.list_registrations(db, event_id)


@app.delete(
    "/registrations/{registration_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["Registrations"],
    summary="Cancel a registration",
    responses=error_responses(
        HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN, HTTPStatus.NOT_FOUND
    ),
)
async def cancel_registration(registration_id: int, db: DB, user: CurrentUser) -> None:
    """Cancel a registration. Allowed for the attendee and for the event's creator."""
    await services.cancel_registration(db, registration_id, user.id)
