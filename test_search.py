"""Tests for searching events by title and filtering them by date."""
from conftest import create_event


async def _seed(client, alice):
    """Create three events on two different days."""
    await create_event(client, alice, title="Python Workshop", event_date="2099-11-20T09:00:00Z")
    await create_event(client, alice, title="Advanced PYTHON Training", event_date="2099-11-20T15:00:00Z")
    await create_event(client, alice, title="Team Lunch", event_date="2099-11-21T12:00:00Z")


async def test_filter_by_title_is_case_insensitive_and_partial(client, alice):
    await _seed(client, alice)
    response = await client.get("/events", params={"title": "python"})
    assert response.status_code == 200
    assert {e["title"] for e in response.json()} == {
        "Python Workshop",
        "Advanced PYTHON Training",
    }


async def test_filter_by_date(client, alice):
    await _seed(client, alice)
    on_20th = (await client.get("/events", params={"date": "2099-11-20"})).json()
    on_21st = (await client.get("/events", params={"date": "2099-11-21"})).json()
    on_22nd = (await client.get("/events", params={"date": "2099-11-22"})).json()
    assert len(on_20th) == 2
    assert [e["title"] for e in on_21st] == ["Team Lunch"]
    assert on_22nd == []


async def test_filters_can_be_combined_with_each_other_and_pagination(client, alice):
    await _seed(client, alice)
    combined = (
        await client.get("/events", params={"title": "python", "date": "2099-11-20"})
    ).json()
    assert len(combined) == 2
    page = (
        await client.get("/events", params={"title": "python", "limit": 1, "skip": 1})
    ).json()
    assert [e["title"] for e in page] == ["Advanced PYTHON Training"]


async def test_percent_sign_in_title_is_matched_literally(client, alice):
    await _seed(client, alice)
    assert (await client.get("/events", params={"title": "%"})).json() == []


async def test_no_match_returns_empty_list(client, alice):
    await _seed(client, alice)
    assert (await client.get("/events", params={"title": "nonexistent"})).json() == []


async def test_invalid_date_filter_is_422(client):
    assert (await client.get("/events", params={"date": "20-11-2099"})).status_code == 422
    assert (await client.get("/events", params={"date": "tomorrow"})).status_code == 422
