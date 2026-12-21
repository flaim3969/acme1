"""Tests for event CRUD, access control, validation and pagination."""
from conftest import EVENT, create_event


async def test_create_event_returns_201_with_capacity_info(client, alice):
    response = await client.post("/events", json=EVENT, headers=alice)
    assert response.status_code == 201
    body = response.json()
    assert body["id"] and body["title"] == EVENT["title"]
    assert body["registered_count"] == 0
    assert body["spots_left"] == EVENT["max_capacity"]


async def test_get_event(client, event):
    response = await client.get(f"/events/{event['id']}")
    assert response.status_code == 200
    assert response.json()["id"] == event["id"]


async def test_get_missing_event_is_404(client):
    response = await client.get("/events/999")
    assert response.status_code == 404
    assert response.json() == {"detail": "Event not found"}


async def test_viewing_events_is_public(client, event):
    assert (await client.get("/events")).status_code == 200
    assert (await client.get(f"/events/{event['id']}")).status_code == 200


async def test_list_events_is_ordered_by_date(client, alice):
    await create_event(client, alice, title="Later", event_date="2099-06-01T10:00:00Z")
    await create_event(client, alice, title="Sooner", event_date="2099-03-01T10:00:00Z")
    titles = [e["title"] for e in (await client.get("/events")).json()]
    assert titles == ["Sooner", "Later"]


async def test_write_operations_require_authentication(client, event):
    assert (await client.post("/events", json=EVENT)).status_code == 401
    assert (await client.put(f"/events/{event['id']}", json=EVENT)).status_code == 401
    assert (await client.delete(f"/events/{event['id']}")).status_code == 401
    bad_token = {"Authorization": "Bearer not-a-real-token"}
    assert (await client.post("/events", json=EVENT, headers=bad_token)).status_code == 401


async def test_update_event(client, alice, event):
    changes = {**EVENT, "title": "Renamed Launch", "max_capacity": 10}
    response = await client.put(f"/events/{event['id']}", json=changes, headers=alice)
    assert response.status_code == 200
    assert response.json()["title"] == "Renamed Launch"
    assert response.json()["max_capacity"] == 10
    stored = (await client.get(f"/events/{event['id']}")).json()
    assert stored["title"] == "Renamed Launch"


async def test_update_missing_event_is_404(client, alice):
    assert (await client.put("/events/999", json=EVENT, headers=alice)).status_code == 404


async def test_only_creator_can_update_or_delete(client, bob, event):
    assert (await client.put(f"/events/{event['id']}", json=EVENT, headers=bob)).status_code == 403
    assert (await client.delete(f"/events/{event['id']}", headers=bob)).status_code == 403
    assert (await client.get(f"/events/{event['id']}")).status_code == 200


async def test_delete_event(client, alice, event):
    response = await client.delete(f"/events/{event['id']}", headers=alice)
    assert response.status_code == 204
    assert response.content == b""
    assert (await client.get(f"/events/{event['id']}")).status_code == 404


async def test_delete_missing_event_is_404(client, alice):
    assert (await client.delete("/events/999", headers=alice)).status_code == 404


async def test_invalid_event_data_is_rejected_with_422(client, alice):
    invalid_overrides = [
        {"title": ""},
        {"title": "   "},
        {"max_capacity": 0},
        {"max_capacity": -5},
        {"event_date": "2001-01-01T10:00:00Z"},  # in the past
        {"event_date": "not-a-date"},
        {"location": ""},
    ]
    for overrides in invalid_overrides:
        response = await client.post("/events", json={**EVENT, **overrides}, headers=alice)
        assert response.status_code == 422, overrides


async def test_missing_required_fields_is_422(client, alice):
    for field in ("title", "event_date", "location", "max_capacity"):
        payload = {key: value for key, value in EVENT.items() if key != field}
        assert (await client.post("/events", json=payload, headers=alice)).status_code == 422


async def test_pagination_with_skip_and_limit(client, alice):
    for month in range(1, 6):
        await create_event(
            client, alice, title=f"Event {month}", event_date=f"2099-0{month}-01T10:00:00Z"
        )
    first_page = (await client.get("/events", params={"skip": 0, "limit": 2})).json()
    second_page = (await client.get("/events", params={"skip": 2, "limit": 2})).json()
    last_page = (await client.get("/events", params={"skip": 4, "limit": 2})).json()
    assert [e["title"] for e in first_page] == ["Event 1", "Event 2"]
    assert [e["title"] for e in second_page] == ["Event 3", "Event 4"]
    assert [e["title"] for e in last_page] == ["Event 5"]


async def test_invalid_pagination_parameters_are_422(client):
    assert (await client.get("/events", params={"skip": -1})).status_code == 422
    assert (await client.get("/events", params={"limit": 0})).status_code == 422
