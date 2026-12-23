"""End-to-end tests against a real HA core with the router HTTP mocked."""
from urllib.parse import parse_qs, urlsplit

import pytest
from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_capture_events

from custom_components.rut240_sms.api import normalize_number, numbers_match
from custom_components.rut240_sms.const import DOMAIN

URL = "https://192.168.86.165/cgi-bin/sms_send"
DATA = {
    "host": "https://192.168.86.165",
    "username": "ha-sms",
    "password": "secret",
    "verify_ssl": False,
    "webhook_id": "test-webhook-id",
}
OPTIONS = {
    "default_recipients": ["+40751898113"],
    "allowed_senders": ["+40751898113"],
}


def sent(aioclient_mock):
    """(number, text) of every real send call."""
    out = []
    for _method, url, _data, _headers in aioclient_mock.mock_calls:
        q = {k: v[0] for k, v in parse_qs(urlsplit(str(url)).query).items()}
        if "number" in q:
            out.append((q["number"], q.get("text")))
    return out


async def setup(hass, aioclient_mock, body="OK", status=200, options=OPTIONS):
    aioclient_mock.get(URL, text=body, status=status)
    assert await async_setup_component(hass, "http", {})
    entry = MockConfigEntry(
        domain=DOMAIN, data=DATA, options=options, unique_id="x", minor_version=2
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def test_number_helpers():
    assert normalize_number(40751898113) == "+40751898113"
    assert normalize_number("0040 751 898 113") == "+40751898113"
    assert normalize_number("0751898113") == "0751898113"
    assert numbers_match("+40751898113", "0751898113")
    assert numbers_match("40751898113", "+40751898113")
    assert not numbers_match("+40751898113", "+40722000000")
    assert not numbers_match("113", "+40751898113")


async def test_flow_invalid_auth_then_ok(hass: HomeAssistant, aioclient_mock):
    aioclient_mock.get(URL, text="Bad username or password", status=401)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    user = {"host": "192.168.86.165", "username": "ha-sms", "password": "bad"}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], user)
    assert result["errors"] == {"base": "invalid_auth"}
    assert sent(aioclient_mock) == []  # validation never sends an SMS

    aioclient_mock.clear_requests()
    aioclient_mock.get(URL, text="Error", status=400)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**user, "password": "good"}
    )
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "recipients"
    assert "/api/webhook/" in result["description_placeholders"]["webhook_url"]
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {"default_recipients": ["40751898113"],
         "allowed_senders": ["0751 898 113"]},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"]["host"] == "https://192.168.86.165"
    assert result["data"]["webhook_id"]
    assert result["options"] == {
        "default_recipients": ["+40751898113"],
        "allowed_senders": ["0751898113"],
        "api_username": "",
        "api_password": "",
    }


async def test_flow_cannot_connect(hass, aioclient_mock):
    aioclient_mock.get(URL, exc=TimeoutError)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"host": "192.168.86.165", "username": "a", "password": "b"}
    )
    assert result["errors"] == {"base": "cannot_connect"}


async def test_send_sms_targets_and_defaults(hass, aioclient_mock):
    await setup(hass, aioclient_mock)
    # the legacy notify.<name> service is gone
    assert not hass.services.has_service("notify", "sms")

    await hass.services.async_call(
        DOMAIN, "send_sms",
        {"message": "Ușa \"față\" & co", "target": [40751898113, "0722 111 222", "+40751898113"]},
        blocking=True,
    )
    assert sent(aioclient_mock) == [
        ("+40751898113", 'Ușa "față" & co'),
        ("0722111222", 'Ușa "față" & co'),
    ]

    aioclient_mock.clear_requests()
    aioclient_mock.get(URL, text="OK")
    await hass.services.async_call(DOMAIN, "send_sms", {"message": "def", "title": "T"}, blocking=True)
    assert sent(aioclient_mock) == [("+40751898113", "T\ndef")]

    # comma separated string target
    aioclient_mock.clear_requests()
    aioclient_mock.get(URL, text="OK")
    await hass.services.async_call(DOMAIN, "send_sms", {"message": "x", "target": "+40711111111, +40722222222"}, blocking=True)
    assert [n for n, _ in sent(aioclient_mock)] == ["+40711111111", "+40722222222"]


async def test_notify_entity_and_action(hass, aioclient_mock):
    await setup(hass, aioclient_mock)
    ent = [s.entity_id for s in hass.states.async_all("notify")]
    assert len(ent) == 1
    await hass.services.async_call("notify", "send_message", {"entity_id": ent[0], "message": "e"}, blocking=True)
    await hass.services.async_call(DOMAIN, "send_sms", {"message": "a", "target": ["+40733333333"]}, blocking=True)
    assert sent(aioclient_mock) == [("+40751898113", "e"), ("+40733333333", "a")]


async def test_send_failure_raises(hass, aioclient_mock):
    await setup(hass, aioclient_mock, body="Error")
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(DOMAIN, "send_sms", {"message": "x", "target": "+40711111111"}, blocking=True)


async def test_no_recipients(hass, aioclient_mock):
    await setup(hass, aioclient_mock, options={**OPTIONS, "default_recipients": []})
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, "send_sms", {"message": "x"}, blocking=True)


async def test_webhook_inbound(hass, aioclient_mock, hass_client_no_auth):
    await setup(hass, aioclient_mock)
    events = async_capture_events(hass, "rut240_sms_received")
    client = await hass_client_no_auth()

    r = await client.get("/api/webhook/test-webhook-id", params={"text": "  Aprinde   Lumini Craciun ", "sender": "+40751898113"})
    assert r.status == 200
    r = await client.get("/api/webhook/test-webhook-id", params={"text": "status", "sender": "+40722000000"})
    r = await client.post("/api/webhook/test-webhook-id", data={"text": "post ok", "sender": "0751898113"})
    await hass.async_block_till_done()

    assert [e.data["command"] for e in events] == ["aprinde lumini craciun", "post ok"]
    assert events[0].data["from"] == "+40751898113"
    assert events[0].data["text"] == "Aprinde   Lumini Craciun"

    ev = [s for s in hass.states.async_all("event")]
    assert len(ev) == 1
    assert ev[0].attributes["command"] == "post ok"
    assert ev[0].attributes["event_type"] == "received"


async def test_options_reload_and_unload(hass, aioclient_mock):
    entry = await setup(hass, aioclient_mock)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"default_recipients": ["+40711111111"], "allowed_senders": []}
    )
    await hass.async_block_till_done()
    await hass.services.async_call(DOMAIN, "send_sms", {"message": "r"}, blocking=True)
    assert sent(aioclient_mock)[-1] == ("+40711111111", "r")

    for _ in range(2):
        assert await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()
        assert entry.state is config_entries.ConfigEntryState.LOADED
    assert len(hass.states.async_all("notify")) == 1

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, "send_sms", {"message": "x"}, blocking=True)


async def test_migration_removes_legacy_notify_and_raises_issue(hass, aioclient_mock):
    from homeassistant.helpers import issue_registry as ir

    aioclient_mock.get(URL, text="OK")
    assert await async_setup_component(hass, "http", {})
    entry = MockConfigEntry(
        domain=DOMAIN, data=DATA, unique_id="x", minor_version=1,
        options={**OPTIONS, "notify_name": "sms"},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.minor_version == 2
    assert "notify_name" not in entry.options
    assert entry.options["default_recipients"] == ["+40751898113"]
    issue = ir.async_get(hass).async_get_issue(DOMAIN, f"legacy_notify_removed_{entry.entry_id}")
    assert issue is not None and issue.translation_placeholders == {"service": "notify.sms"}


async def test_auth_failure_on_setup_starts_reauth(hass, aioclient_mock):
    aioclient_mock.get(URL, text="Bad username or password", status=401)
    entry = MockConfigEntry(domain=DOMAIN, data=DATA, options=OPTIONS, unique_id="x")
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is config_entries.ConfigEntryState.SETUP_ERROR
    flows = hass.config_entries.flow.async_progress()
    assert any(f["context"]["source"] == "reauth" for f in flows)


async def test_contact_names(hass, aioclient_mock, hass_client_no_auth):
    """Recipients/senders can carry a name; names work as target and in events."""
    opts = {
        "default_recipients": ["Bogdan: +40751898113", "Mama: 0712 345 678"],
        "allowed_senders": ["Bogdan = 0040751898113"],
    }
    entry = await setup(hass, aioclient_mock, options=opts)

    await hass.services.async_call(
        DOMAIN, "send_sms", {"message": "hi", "target": ["mama", "BOGDAN", "+40722000000"]}, blocking=True
    )
    assert [n for n, _ in sent(aioclient_mock)] == ["0712345678", "+40751898113", "+40722000000"]

    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, "send_sms", {"message": "x", "target": "Tata"}, blocking=True)

    events = async_capture_events(hass, "rut240_sms_received")
    client = await hass_client_no_auth()
    await client.get("/api/webhook/test-webhook-id", params={"text": "status", "sender": "0751898113"})
    await hass.async_block_till_done()
    assert events[0].data["from_name"] == "Bogdan"
    ev = hass.states.async_all("event")[0]
    assert ev.attributes["from_name"] == "Bogdan"

    # options flow keeps the names, normalised
    r = await hass.config_entries.options.async_init(entry.entry_id)
    r = await hass.config_entries.options.async_configure(
        r["flow_id"], {"default_recipients": ["tata:0733 000 000", "+40711111111"], "allowed_senders": []}
    )
    assert r["data"]["default_recipients"] == ["tata: 0733000000", "+40711111111"]
