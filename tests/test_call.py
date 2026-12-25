"""rut240_sms.call: AT commands over /api/modems/<id>/actions/exec_at."""
import asyncio

import pytest
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMockResponse

from custom_components.rut240_sms import call as call_mod
from custom_components.rut240_sms.const import DOMAIN

from .test_status import BASE, OPTS, router, setup  # noqa: F401

DATA_CALL = '+CLCC: 1,1,0,1,0,"",128\r\n'  # the modem's data session, always listed


@pytest.fixture(autouse=True)
def fast(monkeypatch):
    monkeypatch.setattr(call_mod, "POLL_SECONDS", 0)
    monkeypatch.setattr(call_mod, "ANSWER_PAUSE_SECONDS", 0)
    monkeypatch.setattr(call_mod, "SETUP_GRACE_SECONDS", 0.05)
    monkeypatch.setattr(call_mod, "speech_seconds", lambda text: 0.02)


@pytest.fixture
def modem(router, aioclient_mock):  # noqa: F811
    m = {"states": ["2", "3", "3", "0"], "cmds": [], "fail": {}, "status": 200}
    aioclient_mock.get(f"{BASE}/api/modems/status_basic",
                       json={"success": True, "data": [{"id": "1-1", "builtin": True}]})

    async def exec_at(method, url, data):
        cmd = data["data"]["command"]
        m["cmds"].append(cmd)
        if m["status"] != 200:
            return AiohttpClientMockResponse(method, url, status=m["status"], json={"success": False})
        for prefix, answer in m["fail"].items():
            if cmd.startswith(prefix):
                return AiohttpClientMockResponse(method, url, json={"success": True, "data": {"response": answer}})
        resp = "OK"
        if cmd == "AT+CLCC":
            st = m["states"].pop(0) if len(m["states"]) > 1 else m["states"][0]
            resp = DATA_CALL + (f'+CLCC: 2,0,{st},0,0,"+40751898113",145\r\n' if st else "") + "OK"
        return AiohttpClientMockResponse(method, url, json={"success": True, "data": {"response": resp}})

    aioclient_mock.post(f"{BASE}/api/modems/1-1/actions/exec_at", side_effect=exec_at)
    return m


async def do_call(hass, **data):
    res = await hass.services.async_call(DOMAIN, "call", data, blocking=True, return_response=True)
    return [c["result"] for c in res["calls"]]


def important(m):
    return [c for c in m["cmds"] if c != "AT+CLCC"]


async def test_answered_speaks_and_hangs_up(hass, modem):
    await setup(hass)
    assert await do_call(hass, target=40751898113, message='Ușa "față"\r\nATD123; 45°', repeat=2) == ["answered"]
    say = 'AT+QWTTS=1,0,2,"Usa fata ATD123; 45 degrees"'
    assert important(modem) == ["ATD+40751898113;", say, say, "ATH"]


async def test_ring_only_and_defaults(hass, modem):
    await setup(hass)
    assert await do_call(hass) == ["answered"]
    assert important(modem) == ["ATD+40751898113;", "ATH"]


async def test_rejected_then_next_number(hass, modem):
    await setup(hass)
    modem["states"] = ["3", None, "3", "0"]
    assert await do_call(hass, target=["+40711111111", "+40722222222"]) == ["ended", "answered"]
    assert important(modem) == ["ATD+40711111111;", "ATH", "ATD+40722222222;", "ATH"]


async def test_no_answer(hass, modem):
    entry = await setup(hass)
    modem["states"] = ["3"]
    r = await entry.runtime_data.caller.async_call("+40711111111", "x", 0.05, 1)
    assert r.result == "no_answer" and important(modem) == ["ATD+40711111111;", "ATH"]


async def test_hang_up_by_other_side_stops_speaking(hass, modem):
    await setup(hass)
    modem["states"] = ["0", None]
    assert await do_call(hass, message="hello", repeat=1) == ["answered"]
    assert important(modem)[-1] == "ATH"


@pytest.mark.parametrize("fail", [{"ATD": "ERROR"}, {"ATD": "NO CARRIER"}, {"AT+QWTTS": "+CME ERROR: 3"}])
async def test_modem_error_raises_and_hangs_up(hass, modem, fail):
    await setup(hass)
    modem["fail"] = fail
    with pytest.raises(HomeAssistantError):
        await do_call(hass, message="hello")
    assert modem["cmds"][-1] == "ATH"


async def test_no_permission(hass, modem):
    await setup(hass)
    modem["status"] = 403
    with pytest.raises(HomeAssistantError) as exc:
        await do_call(hass)
    assert "permission" in exc.value.translation_placeholders["error"]
    assert modem["cmds"] == ["ATD+40751898113;"]  # nothing to hang up


async def test_cancel_still_hangs_up(hass, modem):
    entry = await setup(hass)
    modem["states"] = ["3"]
    task = asyncio.create_task(entry.runtime_data.caller.async_call("+40711111111", None, 30, 1))
    while "AT+CLCC" not in modem["cmds"]:
        await asyncio.sleep(0)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert modem["cmds"][-1] == "ATH"


async def test_validation(hass, modem):
    await setup(hass, {**OPTS, "api_username": "", "api_password": ""})
    with pytest.raises(ServiceValidationError):
        await do_call(hass)


async def test_too_many(hass, modem):
    await setup(hass)
    with pytest.raises(ServiceValidationError):
        await do_call(hass, target=[f"+4071111111{i}" for i in range(10)] + ["+40722222222"])
    assert modem["cmds"] == []
