"""Event admission and UTC schedule execution without hosted services."""

from datetime import datetime, timezone
import hashlib
import hmac

import pytest

from test_ofs_runtime import factory, store, write
from superqode.ofs.intake import dispatch, matches, tick
from superqode.ofs.planning import prepare
from superqode.ofs.schedules import slot


def automation(root, triggers):
    write(root, "automations/incoming/automation.md", {"triggers": triggers}, "Handle the event")
    return prepare(root, automation="incoming")


def test_filters_are_and_combined_and_preserve_json_types():
    trigger = {
        "provider": "custom",
        "event": "ready",
        "filter": {"scope": "team", "issue.active": True},
    }
    assert matches(trigger, "custom", "ready", {"scope": "team", "issue": {"active": True}})
    assert not matches(trigger, "custom", "ready", {"scope": "team", "issue": {"active": 1}})
    assert not matches(trigger, "wrong", "ready", {"scope": "team", "issue": {"active": True}})
    assert not matches({"provider": "a", "event": "b", "filter": {"missing": None}}, "a", "b", {})


def test_event_admission_is_deduplicated_and_never_executes(factory, store):
    plan = automation(
        factory, [{"provider": "custom", "event": "ready", "filter": {"scope": "team"}}]
    )
    arguments = dict(
        expected=plan["digest"],
        automation="incoming",
        provider="custom",
        event="ready",
        raw=b'{"scope":"team","title":"Fix issue"}',
    )
    first = dispatch(factory, store, plan, delivery="event-1", **arguments)
    repeated = dispatch(factory, store, plan, delivery="changed-delivery", **arguments)
    assert first["run"] == repeated["run"] and repeated["deduplicated"]
    _, state = store.get(first["run"])
    assert state["status"] == "ready" and state["effects_used"] == 0
    arguments["raw"] = b'{"scope":"team","title":"Different issue"}'
    with pytest.raises(ValueError, match="reused"):
        dispatch(factory, store, plan, delivery="event-1", **arguments)


@pytest.mark.parametrize("raw", [b'{"a":1,"a":2}', b'{"value":NaN}', b"[]", b"broken"])
def test_event_json_is_strict(factory, store, raw):
    plan = automation(factory, [{"provider": "custom", "event": "ready"}])
    with pytest.raises(ValueError, match="JSON object"):
        dispatch(
            factory,
            store,
            plan,
            expected=plan["digest"],
            automation="incoming",
            provider="custom",
            event="ready",
            raw=raw,
        )


@pytest.mark.parametrize("mode", ["token", "url-token", "signature"])
def test_webhook_authentication_precedes_admission(factory, store, monkeypatch, mode):
    secret = "test-only-webhook-secret"
    monkeypatch.setenv("OFS_TEST_HOOK", secret)
    settings = {"secretName": "OFS_TEST_HOOK", "authMode": mode}
    if mode == "signature":
        settings["signatureScheme"] = "github"
    write(factory, "webhooks/source.yaml", settings)
    plan = automation(
        factory, [{"provider": "webhook", "event": "received", "filter": {"webhook": "source"}}]
    )
    raw = b'{"title":"Fix issue"}'
    arguments = dict(
        expected=plan["digest"],
        automation="incoming",
        provider="webhook",
        event="received",
        raw=raw,
        webhook="source",
    )
    with pytest.raises(ValueError):
        dispatch(factory, store, plan, **arguments)
    headers = (
        {"Authorization": "Bearer " + secret}
        if mode == "token"
        else {
            "X-Hub-Signature-256": "sha256="
            + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
        }
        if mode == "signature"
        else {}
    )
    result = dispatch(
        factory,
        store,
        plan,
        headers=headers,
        url="https://example.invalid/hook?token=" + secret if mode == "url-token" else None,
        **arguments,
    )
    assert not result["execution_started"]
    _, state = store.get(result["run"])
    assert secret not in state["task"]


def utc(year, month, day, hour=0, minute=0):
    return datetime(year, month, day, hour, minute, tzinfo=timezone.utc).timestamp()


@pytest.mark.parametrize(
    "expression,timestamp,due",
    [
        ("@daily", utc(2026, 12, 10), True),
        ("@daily", utc(2026, 12, 10, 1), False),
        ("*/15 9-17 * * MON-FRI", utc(2026, 12, 10, 10, 30), True),
        ("*/15 9-17 * * MON-FRI", utc(2026, 12, 12, 10, 30), False),
        ("0 0 1 * MON", utc(2026, 12, 7), True),
        ("0 0 1 * MON", utc(2026, 12, 1), True),
        ("0 0 1 * MON", utc(2026, 12, 10), False),
        ("0 0 * DEC SUN", utc(2026, 12, 6), True),
        ("0 0 * * 7", utc(2026, 12, 6), True),
    ],
)
def test_cron_uses_utc_and_standard_calendar_semantics(expression, timestamp, due):
    assert (slot(expression, timestamp) is not None) == due


@pytest.mark.parametrize(
    "expression",
    [
        "99 * * * *",
        "*/0 * * * *",
        "*/x * * * *",
        "*/² * * * *",
        "0 0 * * BAD",
        "@every junk",
        "@every 0s",
        "* * * *",
        "5-1 * * * *",
    ],
)
def test_invalid_schedules_are_rejected(expression):
    with pytest.raises(ValueError):
        slot(expression, utc(2026, 12, 10))


def test_every_duration_slots_are_stable():
    assert slot("@every 1h30m", 5401) == slot("@every 1h30m", 5500)
    assert slot("@every 1h30m", 5401) != slot("@every 1h30m", 10801)


def test_schedule_tick_queues_once_per_slot_without_starting_workers(factory, store):
    plan = automation(
        factory, [{"provider": "schedule", "event": "cron_fired", "schedule": {"cron": "@daily"}}]
    )
    arguments = dict(expected=plan["digest"], automation="incoming")
    first = tick(factory, store, plan, timestamp=utc(2026, 12, 10), **arguments)
    repeated = tick(factory, store, plan, timestamp=utc(2026, 12, 10, 0, 0) + 10, **arguments)
    assert first["schedules"][0]["run"] == repeated["schedules"][0]["run"]
    assert repeated["schedules"][0]["deduplicated"]
    assert not tick(factory, store, plan, timestamp=utc(2026, 12, 10, 1), **arguments)["schedules"]


def test_runtime_schedule_validation_blocks_invalid_ranges(factory):
    plan = automation(
        factory,
        [{"provider": "schedule", "event": "cron_fired", "schedule": {"cron": "99 * * * *"}}],
    )
    assert "schedule_expression_unsupported" in plan["blockers"]
