"""Tests for account creation, login and JWT handling."""
from datetime import datetime, timedelta, timezone

import jwt

import auth


async def test_register_returns_user_without_password(client):
    response = await client.post(
        "/auth/register",
        json={"email": "ann@acme.com", "full_name": "Ann", "password": "password123"},
    )
    assert response.status_code == 201
    body = response.json()
    assert body["email"] == "ann@acme.com"
    assert "password" not in body and "hashed_password" not in body


async def test_register_duplicate_email_conflicts(client):
    payload = {"email": "ann@acme.com", "full_name": "Ann", "password": "password123"}
    assert (await client.post("/auth/register", json=payload)).status_code == 201
    duplicate = {**payload, "email": "ANN@acme.com"}  # e-mail comparison is case-insensitive
    assert (await client.post("/auth/register", json=duplicate)).status_code == 409


async def test_register_rejects_invalid_data(client):
    bad_payloads = [
        {"email": "not-an-email", "full_name": "Ann", "password": "password123"},
        {"email": "ann@acme.com", "full_name": "Ann", "password": "short"},
        {"email": "ann@acme.com", "full_name": " ", "password": "password123"},
        {"email": "ann@acme.com", "full_name": "Ann", "password": "x" * 80},
        {"email": "ann@acme.com", "password": "password123"},
    ]
    for payload in bad_payloads:
        assert (await client.post("/auth/register", json=payload)).status_code == 422, payload


async def test_login_returns_bearer_token(client):
    await client.post(
        "/auth/register",
        json={"email": "ann@acme.com", "full_name": "Ann", "password": "password123"},
    )
    response = await client.post(
        "/auth/login", data={"username": "ann@acme.com", "password": "password123"}
    )
    assert response.status_code == 200
    assert response.json()["token_type"] == "bearer"
    assert auth.decode_access_token(response.json()["access_token"]) is not None


async def test_login_with_wrong_credentials_is_401(client):
    await client.post(
        "/auth/register",
        json={"email": "ann@acme.com", "full_name": "Ann", "password": "password123"},
    )
    wrong_password = await client.post(
        "/auth/login", data={"username": "ann@acme.com", "password": "wrong-password"}
    )
    unknown_user = await client.post(
        "/auth/login", data={"username": "nobody@acme.com", "password": "password123"}
    )
    assert wrong_password.status_code == unknown_user.status_code == 401
    assert wrong_password.headers["www-authenticate"] == "Bearer"


def test_token_roundtrip_and_tampering():
    token = auth.create_access_token(42)
    assert auth.decode_access_token(token) == 42
    assert auth.decode_access_token(token + "x") is None
    assert auth.decode_access_token("garbage") is None


def test_expired_token_is_rejected():
    expired = jwt.encode(
        {"sub": "1", "exp": datetime.now(timezone.utc) - timedelta(minutes=1)},
        auth.SECRET_KEY,
        algorithm=auth.ALGORITHM,
    )
    assert auth.decode_access_token(expired) is None


def test_password_hashing():
    hashed = auth.hash_password("password123")
    assert hashed != "password123"
    assert auth.verify_password("password123", hashed)
    assert not auth.verify_password("other-password", hashed)
