"""Teltonika RUT SMS: send SMS from Home Assistant and react to received SMS."""

from __future__ import annotations

from dataclasses import dataclass, field
import logging
from typing import Any

from aiohttp import web
import voluptuous as vol

from homeassistant.components import webhook
from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import (
    CONF_HOST,
    CONF_NAME,
    CONF_PASSWORD,
    CONF_USERNAME,
    CONF_VERIFY_SSL,
    Platform,
)
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import (
    ConfigEntryAuthFailed,
    ConfigEntryNotReady,
    HomeAssistantError,
    ServiceValidationError,
)
from homeassistant.helpers import config_validation as cv, discovery
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.typing import ConfigType

from .api import (
    Rut240AuthError,
    Rut240Client,
    Rut240ConnectionError,
    Rut240Error,
    is_allowed,
    normalize_number,
    normalize_numbers,
)
from .coordinator import Rut240Coordinator
from .rest import Rut240RestClient
from .const import (
    CONF_API_PASSWORD,
    CONF_API_USERNAME,
    ATTR_COMMAND,
    ATTR_CONFIG_ENTRY_ID,
    ATTR_ENTRY_ID,
    ATTR_FROM,
    ATTR_TEXT,
    CONF_ALLOWED_SENDERS,
    CONF_DEFAULT_RECIPIENTS,
    CONF_NOTIFY_NAME,
    CONF_WEBHOOK_ID,
    DEFAULT_NOTIFY_NAME,
    DOMAIN,
    EVENT_SMS_RECEIVED,
    INBOUND_SENDER_PARAM,
    INBOUND_TEXT_PARAM,
    SERVICE_SEND_SMS,
    SIGNAL_SMS_RECEIVED,
)

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.EVENT,
    Platform.NOTIFY,
    Platform.SENSOR,
    Platform.SWITCH,
    Platform.UPDATE,
]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

DATA_HASS_CONFIG = f"{DOMAIN}_hass_config"
DATA_LEGACY_SERVICES = f"{DOMAIN}_legacy_services"

SEND_SMS_SCHEMA = vol.Schema(
    {
        vol.Required("message"): cv.string,
        vol.Optional("target"): vol.Any(cv.string, int, [vol.Any(cv.string, int)]),
        vol.Optional("title"): cv.string,
        vol.Optional(ATTR_CONFIG_ENTRY_ID): cv.string,
    }
)


@dataclass
class Rut240RuntimeData:
    """Runtime objects for one router."""

    client: Rut240Client
    coordinator: Rut240Coordinator | None = None
    default_recipients: list[str] = field(default_factory=list)
    allowed_senders: list[str] = field(default_factory=list)

    async def async_send(
        self, message: str, targets: Any = None, title: str | None = None
    ) -> None:
        """Send to targets (or defaults). Raises HomeAssistantError on failure."""
        numbers = normalize_numbers(targets) or list(self.default_recipients)
        if not numbers:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="no_recipients"
            )
        text = f"{title}\n{message}" if title else message
        try:
            failed = await self.client.async_send_many(numbers, text)
        except Rut240AuthError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="auth_failed"
            ) from err
        except Rut240Error as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="send_failed",
                translation_placeholders={"numbers": ", ".join(numbers), "error": str(err)},
            ) from err
        if failed:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="send_failed",
                translation_placeholders={
                    "numbers": ", ".join(failed),
                    "error": "see log",
                },
            )


type Rut240ConfigEntry = ConfigEntry[Rut240RuntimeData]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the integration-wide action."""
    hass.data[DATA_HASS_CONFIG] = config

    async def _async_send_sms(call: ServiceCall) -> None:
        entries: list[Rut240ConfigEntry] = [
            e
            for e in hass.config_entries.async_entries(DOMAIN)
            if e.state is ConfigEntryState.LOADED
        ]
        if entry_id := call.data.get(ATTR_CONFIG_ENTRY_ID):
            entries = [e for e in entries if e.entry_id == entry_id]
        if not entries:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="no_router"
            )
        if len(entries) > 1 and not entry_id:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="multiple_routers"
            )
        await entries[0].runtime_data.async_send(
            call.data["message"], call.data.get("target"), call.data.get("title")
        )

    hass.services.async_register(
        DOMAIN, SERVICE_SEND_SMS, _async_send_sms, schema=SEND_SMS_SCHEMA
    )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: Rut240ConfigEntry) -> bool:
    """Set up one router."""
    client = Rut240Client(
        async_get_clientsession(hass, verify_ssl=entry.data.get(CONF_VERIFY_SSL, False)),
        entry.data[CONF_HOST],
        entry.data[CONF_USERNAME],
        entry.data[CONF_PASSWORD],
    )
    try:
        await client.async_validate()
    except Rut240AuthError as err:
        raise ConfigEntryAuthFailed from err
    except Rut240ConnectionError as err:
        raise ConfigEntryNotReady(str(err)) from err

    coordinator: Rut240Coordinator | None = None
    if entry.options.get(CONF_API_USERNAME) and entry.options.get(CONF_API_PASSWORD):
        coordinator = Rut240Coordinator(
            hass,
            Rut240RestClient(
                async_get_clientsession(
                    hass, verify_ssl=entry.data.get(CONF_VERIFY_SSL, False)
                ),
                entry.data[CONF_HOST],
                entry.options[CONF_API_USERNAME],
                entry.options[CONF_API_PASSWORD],
            ),
            entry.title,
        )
        # Status is optional: never block SMS if the API is down / misconfigured.
        await coordinator.async_refresh()
        if not coordinator.last_update_success:
            _LOGGER.warning(
                "RutOS API not reachable yet (%s); status entities will retry",
                coordinator.last_exception,
            )

    entry.runtime_data = Rut240RuntimeData(
        client=client,
        coordinator=coordinator,
        default_recipients=normalize_numbers(entry.options.get(CONF_DEFAULT_RECIPIENTS)),
        allowed_senders=normalize_numbers(entry.options.get(CONF_ALLOWED_SENDERS)),
    )

    _async_register_webhook(hass, entry)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    # Legacy notify service (notify.<name>) — the only notify flavour that
    # supports `target:`. Loaded via discovery so it lives with the entry.
    hass.async_create_task(
        discovery.async_load_platform(
            hass,
            Platform.NOTIFY,
            DOMAIN,
            {
                CONF_NAME: entry.options.get(CONF_NOTIFY_NAME, DEFAULT_NOTIFY_NAME),
                ATTR_ENTRY_ID: entry.entry_id,
            },
            hass.data[DATA_HASS_CONFIG],
        )
    )

    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: Rut240ConfigEntry) -> bool:
    """Unload one router."""
    webhook.async_unregister(hass, entry.data[CONF_WEBHOOK_ID])
    await _async_remove_legacy_notify(hass, entry.entry_id)
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def _async_remove_legacy_notify(hass: HomeAssistant, entry_id: str) -> None:
    """Remove only OUR notify.<name> service.

    notify.async_reset_platform() would also kill the global notify discovery
    listener (breaking reloads and other integrations), so it is not used.
    """
    service = hass.data.get(DATA_LEGACY_SERVICES, {}).pop(entry_id, None)
    if service is None:
        return
    await service.async_unregister_services()
    try:  # keep notify's internal registry tidy (private API, best effort)
        from homeassistant.components.notify.legacy import NOTIFY_SERVICES

        services = hass.data.get(NOTIFY_SERVICES, {}).get(DOMAIN, [])
        if service in services:
            services.remove(service)
    except ImportError:  # pragma: no cover
        pass


async def _async_update_listener(hass: HomeAssistant, entry: Rut240ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


@callback
def _async_register_webhook(hass: HomeAssistant, entry: Rut240ConfigEntry) -> None:
    """Receive SMS forwarded by the router (SMS Forwarding To HTTP)."""

    async def _handle(
        hass: HomeAssistant, webhook_id: str, request: web.Request
    ) -> web.Response:
        params: dict[str, Any] = dict(request.query)
        if request.method == "POST" and request.body_exists:
            if request.content_type == "application/json":
                try:
                    body = await request.json()
                    if isinstance(body, dict):
                        params.update(body)
                except ValueError:
                    pass
            else:
                params.update(await request.post())

        text = str(params.get(INBOUND_TEXT_PARAM, "")).strip()
        raw_sender = str(params.get(INBOUND_SENDER_PARAM, "")).strip()
        sender = normalize_number(raw_sender) if raw_sender else ""

        if not text:
            _LOGGER.debug("Webhook call without '%s', ignored", INBOUND_TEXT_PARAM)
            return web.Response(status=200)

        runtime = entry.runtime_data
        if runtime.allowed_senders and not (
            sender and is_allowed(sender, runtime.allowed_senders)
        ):
            _LOGGER.info("SMS from %s ignored (not in allowed senders)", sender or "?")
            return web.Response(status=200)

        data = {
            ATTR_FROM: sender,
            ATTR_TEXT: text,
            ATTR_COMMAND: " ".join(text.lower().split()),
            ATTR_ENTRY_ID: entry.entry_id,
        }
        hass.bus.async_fire(EVENT_SMS_RECEIVED, data)
        async_dispatcher_send(
            hass, SIGNAL_SMS_RECEIVED.format(entry_id=entry.entry_id), data
        )
        return web.Response(status=200)

    webhook.async_register(
        hass,
        DOMAIN,
        entry.title,
        entry.data[CONF_WEBHOOK_ID],
        _handle,
        local_only=True,
        allowed_methods=["GET", "POST"],
    )
