"""Note history (SPEC 5.8): when versions are recorded, how many are kept, and restoring them."""

from collections.abc import Callable
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.main import run_maintenance
from app.services.clock import DAY_MS
from tests.conftest import FakeClock
from tests.sync_helpers import Device, doc, new_id, note_fields

MINUTE = 60_000


def _create(device: Device, **fields: Any) -> str:
    note_id = new_id()
    assert device.sync(device.op("note", note_id, note_fields(**fields), base_seq=0)) == ["applied"]
    return note_id


def _edit(device: Device, note_id: str, **fields: Any) -> None:
    assert device.sync(device.op("note", note_id, fields)) == ["applied"]


def _versions(client: TestClient, note_id: str) -> list[dict[str, Any]]:
    response = client.get(f"/api/v1/history/{note_id}")
    assert response.status_code == 200, response.text
    return response.json()


def _titles(client: TestClient, note_id: str) -> list[str]:
    return [v["title"] for v in _versions(client, note_id)]


def _settings(admin: TestClient, **changes: Any) -> dict[str, Any]:
    response = admin.patch("/api/v1/admin/settings", json=changes)
    assert response.status_code == 200, response.text
    return response.json()


def test_typing_on_one_device_keeps_a_version_per_ten_minutes(
    device: Device, admin: TestClient, fake_clock: FakeClock
) -> None:
    note_id = _create(device, title="One")
    _edit(device, note_id, title="Two")
    fake_clock.advance(5 * MINUTE)
    _edit(device, note_id, title="Three")
    assert _versions(admin, note_id) == []

    fake_clock.advance(11 * MINUTE)
    _edit(device, note_id, title="Four")
    fake_clock.advance(MINUTE)
    _edit(device, note_id, title="Five")
    assert _titles(admin, note_id) == ["Three"]

    fake_clock.advance(10 * MINUTE)
    _edit(device, note_id, title="Six")
    assert _titles(admin, note_id) == ["Five", "Three"]


def test_another_device_writing_keeps_the_text_it_replaces(
    device: Device, second_device: Device, admin: TestClient
) -> None:
    note_id = _create(device, title="Diary", content=doc("Written on A"))
    second_device.pull()
    _edit(second_device, note_id, content=doc("Written on B"))
    [version] = _versions(admin, note_id)
    assert (version["title"], version["preview"], version["type"]) == ("Diary", "Written on A", "text")

    full = admin.get(f"/api/v1/history/{note_id}/{version['id']}").json()
    assert full["content"] == doc("Written on A")
    assert full["items"] == []

    device.pull()
    _edit(device, note_id, title="Diary, A again")
    assert [v["preview"] for v in _versions(admin, note_id)] == ["Written on B", "Written on A"]


def test_changes_outside_the_text_keep_no_version(
    device: Device, second_device: Device, admin: TestClient
) -> None:
    note_id = _create(device, title="Colours")
    second_device.pull()
    _edit(second_device, note_id, color="mint", pinned=True)
    assert _versions(admin, note_id) == []


def test_a_checklist_version_holds_its_items_in_order(
    device: Device, second_device: Device, admin: TestClient
) -> None:
    note_id = _create(device, type="checklist", title="Shopping")
    milk, bread = new_id(), new_id()
    device.sync(
        device.op("checklist_item", milk, {"note_id": note_id, "text": "Milk", "position": "a1"}, base_seq=0),
        device.op(
            "checklist_item", bread, {"note_id": note_id, "text": "Bread", "position": "a0"}, base_seq=0
        ),
    )
    second_device.pull()
    assert second_device.sync(second_device.op("checklist_item", milk, {"checked": True})) == ["applied"]

    [version] = _versions(admin, note_id)
    assert version["preview"] == "Bread\nMilk"
    full = admin.get(f"/api/v1/history/{note_id}/{version['id']}").json()
    assert full["items"] == [{"text": "Bread", "checked": False}, {"text": "Milk", "checked": False}]


def test_restoring_brings_back_the_text_and_keeps_the_current_one(
    device: Device, second_device: Device, admin: TestClient
) -> None:
    note_id = _create(device, title="Plan", content=doc("Good text"))
    second_device.pull()
    _edit(second_device, note_id, title="Oops", content=doc("Overwritten"))
    [version] = _versions(admin, note_id)

    response = admin.post(f"/api/v1/history/{note_id}/{version['id']}/restore", json={"device_id": device.id})
    assert response.status_code == 200, response.text
    device.pull()
    assert (device.note(note_id)["title"], device.note(note_id)["content"]) == ("Plan", doc("Good text"))
    assert response.json()["seq"] == device.cursor
    assert _titles(admin, note_id) == ["Oops", "Plan"]

    # The restoring device goes on typing without conflicting with its own restore.
    _edit(device, note_id, title="Plan, continued")
    assert [n for n in device.live("notes").values() if n["conflict_of"]] == []


def test_restoring_a_checklist_replaces_its_items(
    device: Device, second_device: Device, admin: TestClient
) -> None:
    note_id = _create(device, type="checklist", title="Packing")
    item = new_id()
    device.sync(
        device.op("checklist_item", item, {"note_id": note_id, "text": "Tent", "position": "a0"}, base_seq=0)
    )
    second_device.pull()
    assert second_device.sync(second_device.op("checklist_item", item, kind="purge")) == ["applied"]
    [version] = _versions(admin, note_id)

    admin.post(f"/api/v1/history/{note_id}/{version['id']}/restore", json={"device_id": device.id})
    second_device.pull()
    [restored] = second_device.live("checklist_items").values()
    assert (restored["text"], restored["note_id"]) == ("Tent", note_id)
    assert restored["id"] != item


def test_a_note_in_the_trash_is_not_restored(
    device: Device, second_device: Device, admin: TestClient
) -> None:
    note_id = _create(device, title="Old")
    second_device.pull()
    _edit(second_device, note_id, title="New", trashed_at=1)
    [version] = _versions(admin, note_id)
    response = admin.post(f"/api/v1/history/{note_id}/{version['id']}/restore", json={"device_id": "d"})
    assert (response.status_code, response.json()["code"]) == (409, "note_trashed")


def _versions_after_edits(
    device: Device, second_device: Device, note_id: str, count: int, start: int = 0
) -> None:
    """Edits that alternate between the devices, starting with the second, so each keeps a version."""
    for n in range(start, start + count):
        editor = second_device if n % 2 == 0 else device
        editor.pull()
        _edit(editor, note_id, title=f"Edit {n}")


def test_only_the_set_number_of_versions_is_kept(
    device: Device, second_device: Device, admin: TestClient
) -> None:
    assert _settings(admin)["history_mode"] == "versions"
    assert _settings(admin)["history_limit"] == 30
    note_id = _create(device, title="Start")
    _versions_after_edits(device, second_device, note_id, 5)
    assert len(_versions(admin, note_id)) == 5

    _settings(admin, history_limit=2)
    assert _titles(admin, note_id) == ["Edit 3", "Edit 2"]
    _versions_after_edits(device, second_device, note_id, 1, start=5)
    assert _titles(admin, note_id) == ["Edit 4", "Edit 3"]


def test_versions_older_than_the_set_days_are_deleted(
    app: FastAPI, device: Device, second_device: Device, admin: TestClient, fake_clock: FakeClock
) -> None:
    _settings(admin, history_mode="days", history_limit=3)
    note_id = _create(device, title="Start")
    _versions_after_edits(device, second_device, note_id, 2)
    fake_clock.advance(2 * DAY_MS)
    _versions_after_edits(device, second_device, note_id, 1, start=2)
    assert len(_versions(admin, note_id)) == 3

    fake_clock.advance(2 * DAY_MS)
    run_maintenance(app, clean_up=False)
    assert _titles(admin, note_id) == ["Edit 1"]


def test_unlimited_history_keeps_everything(device: Device, second_device: Device, admin: TestClient) -> None:
    _settings(admin, history_mode="unlimited")
    note_id = _create(device, title="Start")
    _versions_after_edits(device, second_device, note_id, 35)
    assert len(_versions(admin, note_id)) == 35


def test_turning_history_off_deletes_the_versions_and_records_none(
    device: Device, second_device: Device, admin: TestClient
) -> None:
    note_id = _create(device, title="Start")
    _versions_after_edits(device, second_device, note_id, 2)
    [version, _] = _versions(admin, note_id)
    _settings(admin, history_mode="off")
    assert admin.get("/api/v1/config").json()["history_enabled"] is False
    for response in (
        admin.get(f"/api/v1/history/{note_id}"),
        admin.post(f"/api/v1/history/{note_id}/{version['id']}/restore", json={"device_id": "d"}),
    ):
        assert (response.status_code, response.json()["code"]) == (404, "history_off")
    _versions_after_edits(device, second_device, note_id, 2, start=2)

    _settings(admin, history_mode="versions")
    assert admin.get("/api/v1/config").json()["history_enabled"] is True
    assert _versions(admin, note_id) == []


@pytest.mark.parametrize(
    "changes",
    [
        {"history_mode": "versions", "history_limit": 1001},
        {"history_limit": 0},
        {"history_limit": 3651},
        {"history_mode": "weeks"},
    ],
)
def test_history_settings_are_validated(admin: TestClient, changes: dict[str, Any]) -> None:
    assert admin.patch("/api/v1/admin/settings", json=changes).status_code == 422
    assert _settings(admin)["history_limit"] == 30
    _settings(admin, history_mode="days", history_limit=1001)


def test_purging_a_note_deletes_its_versions(
    device: Device, second_device: Device, admin: TestClient
) -> None:
    note_id = _create(device, title="Start")
    _versions_after_edits(device, second_device, note_id, 2)
    [version, _] = _versions(admin, note_id)
    device.pull()
    assert device.sync(device.op("note", note_id, kind="purge")) == ["applied"]
    assert admin.get(f"/api/v1/history/{note_id}").status_code == 404
    assert admin.get(f"/api/v1/history/{note_id}/{version['id']}").status_code == 404


def test_another_user_cannot_reach_the_history(
    device: Device, second_device: Device, admin: TestClient, make_user: Callable[..., TestClient]
) -> None:
    note_id = _create(device, title="Private")
    _versions_after_edits(device, second_device, note_id, 2)
    [version, _] = _versions(admin, note_id)
    other_note = _create(device, title="Another note")
    stranger = make_user()
    for response in (
        stranger.get(f"/api/v1/history/{note_id}"),
        stranger.get(f"/api/v1/history/{note_id}/{version['id']}"),
        stranger.post(f"/api/v1/history/{note_id}/{version['id']}/restore", json={"device_id": "d"}),
        admin.get(f"/api/v1/history/{other_note}/{version['id']}"),
    ):
        assert (response.status_code, response.json()["code"]) == (404, "not_found")
    assert _titles(admin, note_id) == ["Edit 0", "Private"]
