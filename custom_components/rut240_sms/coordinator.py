"""Polls router status through the RutOS REST API."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
import logging
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import Rut240AuthError, Rut240Error
from .const import DOMAIN, SCAN_INTERVAL_SECONDS
from .rest import Rut240RestClient

_LOGGER = logging.getLogger(__name__)

EP_USAGE = "/api/system/device/usage/status"
EP_IFACES = "/api/interfaces/status"
EP_MODEMS = "/api/modems/status_basic"
EP_MODEM_SIGNAL = "/api/modems/status"
EP_IO = "/api/io/status"
EP_FW_UPDATE = "/api/firmware/device/updates/status"
EP_DEVICE = "/api/system/device/status"
EP_SIMS = "/api/sim_cards/status"

CONN_WIRED = "wired"
CONN_MOBILE = "mobile"
CONN_WIFI = "wifi"
CONN_OTHER = "other"
CONN_NONE = "none"


@dataclass
class RouterStatus:
    """Parsed snapshot."""

    uptime_seconds: int | None = None
    last_boot: datetime | None = None
    ram_percent: float | None = None
    cpu_percent: float | None = None
    flash_percent: float | None = None
    load_1m: float | None = None
    active_connection: str | None = None
    active_interface: str | None = None
    wan_up: bool | None = None
    wan_ip: str | None = None
    wan_uptime: int | None = None
    mobile_connected: bool | None = None
    mobile_ip: str | None = None
    mobile_uptime: int | None = None
    mobile_state: str | None = None
    mobile_type: str | None = None
    operator: str | None = None
    sim_state: str | None = None
    network_state: str | None = None
    data_today: int | None = None
    data_month: int | None = None
    signal_rssi: int | None = None
    signal_rsrp: int | None = None
    signal_rsrq: float | None = None
    signal_sinr: float | None = None
    signal_bars: int | None = None
    io: dict[str, dict[str, Any]] = field(default_factory=dict)
    firmware: str | None = None
    firmware_latest: str | None = None
    model: str | None = None


def _classify(iface_id: str) -> str:
    if iface_id.startswith("mob"):
        return CONN_MOBILE
    if iface_id.startswith("wan"):
        return CONN_WIRED
    if iface_id.startswith(("wifi", "wwan")):
        return CONN_WIFI
    return CONN_OTHER


def _has_default_route(iface: dict[str, Any]) -> bool:
    return any(
        r.get("target") == "0.0.0.0" and r.get("mask") == 0
        for r in iface.get("route") or []
        if isinstance(r, dict)
    )


def _ipv4(iface: dict[str, Any] | None) -> str | None:
    for addr in (iface or {}).get("ipv4-address") or []:
        if isinstance(addr, dict) and addr.get("address"):
            return addr["address"]
    return None


def _sum_usage(points: Any) -> int | None:
    """[[ts, a, b], ...] -> a+b summed (bytes)."""
    if not isinstance(points, list):
        return None
    total = 0
    for p in points:
        if isinstance(p, list) and len(p) >= 3:
            total += int(p[1] or 0) + int(p[2] or 0)
    return total


def _num(value: Any) -> float | None:
    try:
        return float(str(value).split()[0])
    except (TypeError, ValueError, IndexError):
        return None


def signal_bars(rsrp: float | None, rssi: float | None) -> int | None:
    """0-4 bars like a phone. LTE uses RSRP, otherwise RSSI (Teltonika thresholds)."""
    if rsrp is not None and rsrp < 0:
        steps = (-80, -90, -100, -110)
        value = rsrp
    elif rssi is not None and rssi < 0:
        steps = (-65, -75, -85, -95)
        value = rssi
    else:
        return None
    return sum(value >= step for step in steps)


def parse_signal(status: "RouterStatus", modem: dict[str, Any]) -> None:
    """Fields of /api/modems/status (first modem); names differ a bit by firmware."""
    def pick(*keys: str, zero_ok: bool = False) -> float | None:
        for key in keys:
            value = _num(modem.get(key))
            if value is not None and (zero_ok or value != 0):  # 0 dBm = no reading
                return value
        return None

    rssi = pick("signal", "rssi")
    rsrp = pick("rsrp")
    status.signal_rssi = int(rssi) if rssi is not None else None
    status.signal_rsrp = int(rsrp) if rsrp is not None else None
    status.signal_rsrq = pick("rsrq", zero_ok=True)
    status.signal_sinr = pick("sinr", zero_ok=True)
    status.signal_bars = signal_bars(rsrp, rssi)


def parse_interfaces(status: RouterStatus, ifaces: list[dict[str, Any]]) -> None:
    """Active connection = up interface with a default route and lowest metric."""
    routed = [i for i in ifaces if i.get("up") and _has_default_route(i)]
    if routed:
        best = min(routed, key=lambda i: i.get("metric", 999))
        status.active_interface = best.get("id")
        status.active_connection = _classify(str(best.get("id", "")))
    else:
        status.active_interface = None
        status.active_connection = CONN_NONE

    wan = next((i for i in ifaces if i.get("id") == "wan"), None)
    if wan is not None:
        status.wan_up = bool(wan.get("up")) and _ipv4(wan) is not None
        status.wan_ip = _ipv4(wan)
        status.wan_uptime = wan.get("uptime") if wan.get("up") else None

    mobiles = [i for i in ifaces if str(i.get("id", "")).startswith("mob")]
    mob = next((i for i in mobiles if _ipv4(i)), None) or (mobiles[0] if mobiles else None)
    if mob is not None:
        status.mobile_ip = _ipv4(mob)
        status.mobile_uptime = mob.get("uptime") if mob.get("up") else None


class Rut240Coordinator(DataUpdateCoordinator[RouterStatus]):
    """One bulk request every SCAN_INTERVAL_SECONDS."""

    def __init__(self, hass: HomeAssistant, client: Rut240RestClient, name: str) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN} {name}",
            update_interval=timedelta(seconds=SCAN_INTERVAL_SECONDS),
        )
        self.client = client
        self._static: dict[str, Any] | None = None
        self._usage_paths: tuple[str, str] | None = None
        self._last_boot: datetime | None = None
        self.modem_keys: list[str] = []  # for diagnostics

    async def _async_load_static(self) -> None:
        data = await self.client.async_bulk([EP_DEVICE, EP_MODEMS, EP_SIMS])
        device = data.get(EP_DEVICE) or {}
        static = device.get("static") or {}
        self._static = {
            "firmware": static.get("fw_version"),
            "model": static.get("device_name") or static.get("model"),
        }
        modems = data.get(EP_MODEMS) or []
        modem_id = next(
            (m.get("id") for m in modems if m.get("builtin") or m.get("primary")),
            modems[0].get("id") if modems else None,
        )
        sim = "1"
        for s in data.get(EP_SIMS) or []:
            if s.get("modem") == modem_id and s.get("sim"):
                sim = str(s["sim"])
                break
        if modem_id:
            base = f"/api/data_usage/{{}}/modem/{modem_id}/sim/{sim}/status"
            self._usage_paths = (base.format("day"), base.format("month"))

    async def _async_update_data(self) -> RouterStatus:
        try:
            if self._static is None:
                await self._async_load_static()
            paths = [EP_USAGE, EP_IFACES, EP_MODEMS, EP_MODEM_SIGNAL, EP_IO, EP_FW_UPDATE]
            if self._usage_paths:
                paths.extend(self._usage_paths)
            data = await self.client.async_bulk(paths)
        except Rut240AuthError as err:
            # Only the optional status part is affected; SMS keeps working.
            raise UpdateFailed(
                "RutOS API login failed - check the API user in the integration options"
            ) from err
        except Rut240Error as err:
            raise UpdateFailed(str(err)) from err

        st = RouterStatus(**(self._static or {}))

        usage = data.get(EP_USAGE) or {}
        if (up := usage.get("uptime_seconds")) is not None:
            st.uptime_seconds = int(up)
            boot = (dt_util.utcnow() - timedelta(seconds=int(up))).replace(microsecond=0)
            # keep the timestamp stable between polls (clock jitter)
            if self._last_boot is None or abs((boot - self._last_boot).total_seconds()) > 90:
                self._last_boot = boot
            st.last_boot = self._last_boot
        st.ram_percent = (usage.get("memory") or {}).get("ram_percentage")
        st.flash_percent = (usage.get("memory") or {}).get("flash_percentage")
        st.load_1m = (usage.get("load") or {}).get("min1")
        # Same value the WebUI shows as "CPU load" (single core: loadavg * 100)
        cpu = usage.get("loadavg", st.load_1m)
        if cpu is not None:
            st.cpu_percent = round(float(cpu) * 100, 1)

        if isinstance(data.get(EP_IFACES), list):
            parse_interfaces(st, data[EP_IFACES])

        modems = data.get(EP_MODEMS) or []
        if modems:
            m = modems[0]
            st.mobile_state = m.get("state")
            st.mobile_connected = m.get("state_id") == 1 or m.get("state") == "Connected"
            st.mobile_type = m.get("conntype")
            st.operator = m.get("oper") or m.get("provider")
            st.sim_state = m.get("simstate") or m.get("pinstate")
            st.network_state = m.get("netstate")

        full = data.get(EP_MODEM_SIGNAL)
        if isinstance(full, list) and full and isinstance(full[0], dict):
            self.modem_keys = sorted(full[0])
            parse_signal(st, full[0])

        for item in data.get(EP_IO) or []:
            if isinstance(item, dict) and item.get("id"):
                st.io[item["id"]] = {
                    "on": str(item.get("value")) == "1",
                    "direction": item.get("direction"),
                    "name": item.get("io_name") or item["id"],
                }

        fw = (data.get(EP_FW_UPDATE) or {}).get("device") or {}
        latest = fw.get("version")
        st.firmware_latest = st.firmware if latest in (None, "", "newest") else latest

        if self._usage_paths:
            st.data_today = _sum_usage(data.get(self._usage_paths[0]))
            st.data_month = _sum_usage(data.get(self._usage_paths[1]))
        return st
