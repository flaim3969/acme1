"""Tests for event registration, cancellation and the business rules around them."""


def registrations_url(event: dict) -> str:
    """URL of an event's registrations collection."""
    return f"/events/{event['id']}/registrations"


async def test_register_for_event(client, bob, event):
    response = await client.post(registrations_url(event), headers=bob)
    assert response.status_code == 201
    body = response.json()
    assert body["event_id"] == event["id"] and body["id"]
    stored = (await client.get(f"/events/{event['id']}")).json()
    assert stored["registered_count"] == 1 and stored["spots_left"] == 1


async def test_list_registrations_shows_attendees(client, alice, bob, event):
    await client.post(registrations_url(event), headers=bob)
    response = await client.get(registrations_url(event), headers=alice)
    assert response.status_code == 200
    assert [r["user"]["email"] for r in response.json()] == ["bob@acme.com"]


async def test_duplicate_registration_is_409(client, bob, event):
    assert (await client.post(registrations_url(event), headers=bob)).status_code == 201
    second = await client.post(registrations_url(event), headers=bob)
    assert second.status_code == 409
    assert "already registered" in second.json()["detail"]


async def test_event_capacity_is_enforced_with_409(client, alice, bob, carol, event):
    assert (await client.post(registrations_url(event), headers=alice)).status_code == 201
    assert (await client.post(registrations_url(event), headers=bob)).status_code == 201
    full = await client.post(registrations_url(event), headers=carol)  # capacity is 2
    assert full.status_code == 409
    assert "capacity" in full.json()["detail"]
    assert (await client.get(f"/events/{event['id']}")).json()["registered_count"] == 2


async def test_registering_for_missing_event_is_404(client, bob):
    assert (await client.post("/events/999/registrations", headers=bob)).status_code == 404
    assert (await client.get("/events/999/registrations", headers=bob)).status_code == 404


async def test_registration_endpoints_require_authentication(client, bob, event):
    assert (await client.post(registrations_url(event))).status_code == 401
    assert (await client.get(registrations_url(event))).status_code == 401
    registration = (await client.post(registrations_url(event), headers=bob)).json()
    assert (await client.delete(f"/registrations/{registration['id']}")).status_code == 401


async def test_cancel_registration_frees_the_seat(client, alice, bob, carol, event):
    await client.post(registrations_url(event), headers=alice)
    registration = (await client.post(registrations_url(event), headers=bob)).json()
    assert (await client.post(registrations_url(event), headers=carol)).status_code == 409

    cancelled = await client.delete(f"/registrations/{registration['id']}", headers=bob)
    assert cancelled.status_code == 204
    assert (await client.post(registrations_url(event), headers=carol)).status_code == 201


async def test_user_can_register_again_after_cancelling(client, bob, event):
    registration = (await client.post(registrations_url(event), headers=bob)).json()
    await client.delete(f"/registrations/{registration['id']}", headers=bob)
    assert (await client.post(registrations_url(event), headers=bob)).status_code == 201


async def test_cancel_missing_registration_is_404(client, bob):
    assert (await client.delete("/registrations/999", headers=bob)).status_code == 404


async def test_cannot_cancel_someone_elses_registration(client, bob, carol, event):
    registration = (await client.post(registrations_url(event), headers=bob)).json()
    assert (await client.delete(f"/registrations/{registration['id']}", headers=carol)).status_code == 403


async def test_event_creator_can_cancel_an_attendee(client, alice, bob, event):
    registration = (await client.post(registrations_url(event), headers=bob)).json()
    assert (await client.delete(f"/registrations/{registration['id']}", headers=alice)).status_code == 204


async def test_capacity_cannot_drop_below_current_registrations(client, alice, bob, event):
    await client.post(registrations_url(event), headers=alice)
    await client.post(registrations_url(event), headers=bob)
    payload = {
        "title": event["title"],
        "event_date": event["event_date"],
        "location": event["location"],
        "max_capacity": 1,
    }
    response = await client.put(f"/events/{event['id']}", json=payload, headers=alice)
    assert response.status_code == 409


async def test_deleting_an_event_removes_its_registrations(client, alice, bob, event):
    registration = (await client.post(registrations_url(event), headers=bob)).json()
    assert (await client.delete(f"/events/{event['id']}", headers=alice)).status_code == 204
    assert (await client.delete(f"/registrations/{registration['id']}", headers=bob)).status_code == 404
