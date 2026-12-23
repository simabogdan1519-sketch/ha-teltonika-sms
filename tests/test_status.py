"""Status entities via the RutOS REST API (data shapes taken from a real RUT240, FW 7.06)."""
from yarl import URL

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMockResponse

from custom_components.rut240_sms.const import DOMAIN
from custom_components.rut240_sms.coordinator import RouterStatus, parse_interfaces

BASE = "https://192.168.86.165"
DATA = {"host": BASE, "username": "ha-sms", "password": "x", "verify_ssl": False, "webhook_id": "wh"}
OPTS = {"default_recipients": ["+40751898113"], "allowed_senders": [],
        "api_username": "ha-api", "api_password": "secret"}

IFACES = [
    {"id": "lan", "up": True, "metric": 0, "route": [], "ipv4-address": [{"address": "192.168.1.1", "mask": 24}], "uptime": 8195},
    {"id": "mob1s1a1", "up": True, "metric": 3, "route": [], "uptime": 8143},
    {"id": "mob1s1a1_4", "up": True, "metric": 3, "uptime": 8138,
     "route": [{"target": "0.0.0.0", "mask": 0, "nexthop": "10.0.0.1"}],
     "ipv4-address": [{"address": "10.64.1.2", "mask": 32}]},
    {"id": "wan", "up": True, "metric": 1, "uptime": 8182,
     "route": [{"target": "0.0.0.0", "mask": 0, "nexthop": "192.168.86.1"}],
     "ipv4-address": [{"address": "192.168.86.165", "mask": 24}]},
    {"id": "wan6", "up": True, "metric": 2, "route": [], "uptime": 8179},
]


def payloads(state):
    return {
        "/api/system/device/status": {"static": {"fw_version": "RUT2_R_00.07.06.22", "device_name": "RUT240"}},
        "/api/modems/status_basic": [{"id": "1-1", "builtin": True, "state": "Connected", "state_id": 1,
                                       "conntype": "4G (LTE)", "oper": "DIGI RO", "simstate": "Inserted",
                                       "netstate": "Registered, home"}],
        "/api/sim_cards/status": [{"modem": "1-1", "sim": "1"}],
        "/api/modems/status": [{"id": "1-1", "signal": -67, "rsrp": "-95", "rsrq": -11, "sinr": 8}],
        "/api/system/device/usage/status": {"uptime_seconds": 8252, "memory": {"ram_percentage": 80.16,
                                            "flash_percentage": 10.32}, "loadavg": 0.39,
                                            "load": {"min1": 0.69}},
        "/api/interfaces/status": state["ifaces"],
        "/api/io/status": [{"id": "din1", "direction": "in", "value": "0", "io_name": "Input"},
                           {"id": "dout1", "direction": "out", "value": state["dout1"], "io_name": "Output"}],
        "/api/firmware/device/updates/status": {"device": {"version": state["fw"], "size": "0"}},
        "/api/data_usage/day/modem/1-1/sim/1/status": [[1797148800, 314, 328], [1797152400, 314, 328]],
        "/api/data_usage/month/modem/1-1/sim/1/status": [[1797033600, 548, 424], [1797120000, 628, 656]],
    }


@pytest.fixture
def router(aioclient_mock):
    state = {"ifaces": IFACES, "dout1": "0", "fw": "newest", "login_ok": True, "logins": 0, "io_calls": []}
    aioclient_mock.get(f"{BASE}/cgi-bin/sms_send", text="OK")

    async def login(method, url, data):
        state["logins"] += 1
        if not state["login_ok"]:
            return AiohttpClientMockResponse(method, url, status=401, json={"success": False})
        return AiohttpClientMockResponse(method, url, json={"success": True, "data": {"token": "t" * 32}})

    async def bulk(method, url, data):
        p = payloads(state)
        items = [{"success": True, "data": p[i["endpoint"]]} if i["endpoint"] in p
                 else {"success": False, "errors": [{"code": 122}]} for i in data["data"]]
        return AiohttpClientMockResponse(method, url, status=207, json={"success": True, "data": items})

    async def io(method, url, data):
        state["io_calls"].append(data)
        state["dout1"] = data["data"]["value"]
        return AiohttpClientMockResponse(method, url, json={"success": True, "data": {}})

    aioclient_mock.post(f"{BASE}/api/login", side_effect=login)
    aioclient_mock.post(f"{BASE}/api/bulk", side_effect=bulk)
    aioclient_mock.post(f"{BASE}/api/io/dout1/actions/change_state", side_effect=io)
    return state


@pytest.fixture
def all_enabled():
    """I/O entities are disabled by default; enable everything for these tests."""
    from unittest.mock import PropertyMock, patch

    with patch(
        "homeassistant.helpers.entity.Entity.entity_registry_enabled_default",
        new_callable=PropertyMock,
        return_value=True,
    ):
        yield


async def setup(hass, options=OPTS):
    assert await async_setup_component(hass, "http", {})
    entry = MockConfigEntry(domain=DOMAIN, data=DATA, options=options, unique_id="r", minor_version=2)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def ent(hass, key):
    reg = er.async_get(hass)
    for e in reg.entities.values():
        if e.platform == DOMAIN and e.unique_id.endswith("_" + key):
            return e.entity_id
    raise AssertionError(f"no entity {key}")


def test_parse_interfaces_active_connection():
    st = RouterStatus()
    parse_interfaces(st, IFACES)
    assert st.active_connection == "wired" and st.active_interface == "wan"
    assert st.wan_up and st.wan_ip == "192.168.86.165"
    assert st.mobile_ip == "10.64.1.2"
    # fibre down -> only the mobile default route is left
    st2 = RouterStatus()
    parse_interfaces(st2, [i for i in IFACES if i["id"] not in ("wan", "wan6")] +
                     [{"id": "wan", "up": False, "metric": 1, "route": []}])
    assert st2.active_connection == "mobile" and st2.wan_up is False


async def test_status_entities(hass: HomeAssistant, router, all_enabled):
    await setup(hass)
    assert hass.states.get(ent(hass, "active_connection")).state == "wired"
    assert hass.states.get(ent(hass, "on_backup")).state == "off"
    assert hass.states.get(ent(hass, "wan_connected")).state == "on"
    assert hass.states.get(ent(hass, "mobile_connected")).state == "on"
    assert hass.states.get(ent(hass, "sim_state")).state == "Inserted"
    assert hass.states.get(ent(hass, "mobile_data_today")).state not in ("unknown", "unavailable")
    assert float(hass.states.get(ent(hass, "ram_usage")).state) == pytest.approx(80.16)
    assert float(hass.states.get(ent(hass, "cpu_load")).state) == pytest.approx(39.0)
    assert hass.states.get(ent(hass, "signal_bars")).state == "2"
    assert hass.states.get(ent(hass, "signal_rssi")).state == "-67"
    assert hass.states.get(ent(hass, "signal_rsrp")).state == "-95"
    assert float(hass.states.get(ent(hass, "signal_sinr")).state) == 8
    assert float(hass.states.get(ent(hass, "flash_usage")).state) == pytest.approx(10.32)
    assert hass.states.get(ent(hass, "last_boot")).state not in ("unknown", "unavailable")
    assert hass.states.get(ent(hass, "io_din1")).state == "off"
    fw = hass.states.get(ent(hass, "firmware"))
    assert fw.state == "off" and fw.attributes["installed_version"] == "RUT2_R_00.07.06.22"
    # SMS still works next to it
    assert hass.services.has_service(DOMAIN, "send_sms")


async def test_failover_to_mobile_and_firmware_update(hass, router):
    entry = await setup(hass)
    router["ifaces"] = [i for i in IFACES if i["id"] not in ("wan", "wan6")] + [
        {"id": "wan", "up": False, "metric": 1, "route": []}]
    router["fw"] = "RUT2_R_00.07.07.1"
    await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(ent(hass, "active_connection")).state == "mobile"
    assert hass.states.get(ent(hass, "on_backup")).state == "on"
    assert hass.states.get(ent(hass, "wan_connected")).state == "off"
    assert hass.states.get(ent(hass, "firmware")).state == "on"


async def test_digital_output_switch(hass, router, all_enabled):
    await setup(hass)
    sw = ent(hass, "io_dout1")
    assert hass.states.get(sw).state == "off"
    await hass.services.async_call("switch", "turn_on", {"entity_id": sw}, blocking=True)
    await hass.async_block_till_done()
    assert router["io_calls"][-1] == {"data": {"value": "1"}}
    assert hass.states.get(sw).state == "on"


async def test_token_expiry_relogin(hass, router, aioclient_mock):
    entry = await setup(hass)
    before = router["logins"]
    # make bulk answer 401 once -> client must log in again and retry
    calls = {"n": 0}
    orig = [m for m in aioclient_mock._mocks if str(m._url).endswith("/api/bulk")][0]
    orig_effect = orig.side_effect

    async def flaky(method, url, data):
        calls["n"] += 1
        if calls["n"] == 1:
            return AiohttpClientMockResponse(method, url, status=401, json={"success": False})
        return await orig_effect(method, url, data)

    orig.side_effect = flaky
    await entry.runtime_data.coordinator.async_refresh()
    assert entry.runtime_data.coordinator.last_update_success
    assert router["logins"] == before + 1


async def test_api_login_failure_keeps_sms(hass, router):
    router["login_ok"] = False
    entry = await setup(hass)
    assert entry.state.value == "loaded"
    assert hass.services.has_service(DOMAIN, "send_sms")
    assert not entry.runtime_data.coordinator.last_update_success


async def test_no_api_user_no_status_entities(hass, router):
    await setup(hass, {**OPTS, "api_username": "", "api_password": ""})
    reg = er.async_get(hass)
    plats = {e.domain for e in reg.entities.values() if e.platform == DOMAIN}
    assert plats == {"event", "notify"}


async def test_options_api_validation_and_keep_password(hass, router):
    entry = await setup(hass)
    r = await hass.config_entries.options.async_init(entry.entry_id)
    # same user, empty password -> stored password kept
    r = await hass.config_entries.options.async_configure(
        r["flow_id"], {"default_recipients": ["+40751898113"],
                       "allowed_senders": [], "api_username": "ha-api"})
    assert r["type"] == "create_entry" and r["data"]["api_password"] == "secret"
    await hass.async_block_till_done()
    # wrong API password -> error shown
    router["login_ok"] = False
    r = await hass.config_entries.options.async_init(entry.entry_id)
    r = await hass.config_entries.options.async_configure(
        r["flow_id"], {"api_username": "ha-api", "api_password": "bad"})
    assert r["errors"] == {"base": "invalid_api_auth"}


async def test_io_disabled_by_default_and_diagnostics(hass, router):
    from custom_components.rut240_sms.diagnostics import async_get_config_entry_diagnostics

    entry = await setup(hass)
    reg = er.async_get(hass)
    for key in ("io_din1", "io_dout1"):
        assert reg.async_get(ent(hass, key)).disabled_by is er.RegistryEntryDisabler.INTEGRATION
    diag = await async_get_config_entry_diagnostics(hass, entry)
    flat = str(diag)
    assert "secret" not in flat and "ha-api" not in flat and "+40751898113" not in flat
    assert diag["status"]["active_connection"] == "wired"
    assert diag["status"]["wan_ip"] == "**REDACTED**"


def test_signal_bars_thresholds():
    from custom_components.rut240_sms.coordinator import signal_bars

    assert signal_bars(-75, None) == 4
    assert signal_bars(-85, None) == 3
    assert signal_bars(-112, None) == 0
    assert signal_bars(None, -70) == 3   # no RSRP (2G/3G): RSSI
    assert signal_bars(None, None) is None
