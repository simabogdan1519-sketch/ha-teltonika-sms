"""Config flow for Teltonika RUT SMS."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import voluptuous as vol

from homeassistant.components import webhook
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME, CONF_VERIFY_SSL
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.network import NoURLAvailableError, get_url
from homeassistant.helpers.selector import (
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)
from homeassistant.util import slugify

from .api import (
    Rut240AuthError,
    Rut240Client,
    Rut240ConnectionError,
    build_base_url,
    normalize_numbers,
)
from .rest import Rut240RestClient
from .const import (
    CONF_API_PASSWORD,
    CONF_API_USERNAME,
    CONF_ALLOWED_SENDERS,
    CONF_DEFAULT_RECIPIENTS,
    CONF_NOTIFY_NAME,
    CONF_WEBHOOK_ID,
    DEFAULT_NOTIFY_NAME,
    DOMAIN,
    INBOUND_SENDER_PARAM,
    INBOUND_TEXT_PARAM,
)

_PHONES = TextSelector(TextSelectorConfig(type=TextSelectorType.TEL, multiple=True))
_PASSWORD = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))


async def _validate(hass: HomeAssistant, data: Mapping[str, Any]) -> dict[str, str]:
    """Return errors dict (empty = OK). Never sends an SMS."""
    client = Rut240Client(
        async_get_clientsession(hass, verify_ssl=data.get(CONF_VERIFY_SSL, False)),
        data[CONF_HOST],
        data[CONF_USERNAME],
        data[CONF_PASSWORD],
    )
    try:
        await client.async_validate()
    except Rut240AuthError:
        return {"base": "invalid_auth"}
    except Rut240ConnectionError:
        return {"base": "cannot_connect"}
    return {}


async def _validate_api(
    hass: HomeAssistant, host: str, verify_ssl: bool, options: Mapping[str, Any]
) -> dict[str, str]:
    """Optional RutOS API user (status entities). Empty = disabled."""
    user = options.get(CONF_API_USERNAME)
    if not user:
        return {}
    if not options.get(CONF_API_PASSWORD):
        return {CONF_API_PASSWORD: "api_password_required"}
    client = Rut240RestClient(
        async_get_clientsession(hass, verify_ssl=verify_ssl),
        host,
        user,
        options[CONF_API_PASSWORD],
    )
    try:
        await client.async_login()
    except Rut240AuthError:
        return {"base": "invalid_api_auth"}
    except Rut240ConnectionError:
        return {"base": "cannot_connect"}
    return {}


def _webhook_url(hass: HomeAssistant, webhook_id: str) -> str:
    """URL the router must call. Router is on the LAN, so prefer an IP URL."""
    path = webhook.async_generate_path(webhook_id)
    try:
        base = get_url(hass, allow_external=False, allow_ip=True, prefer_external=False)
    except NoURLAvailableError:
        base = "http://<IP_HOME_ASSISTANT>:8123"
    return f"{base}{path}"


class Rut240ConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> Rut240OptionsFlow:
        return Rut240OptionsFlow()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            host = build_base_url(user_input[CONF_HOST])
            await self.async_set_unique_id(slugify(host))
            self._abort_if_unique_id_configured()
            errors = await _validate(self.hass, user_input)
            if not errors:
                self._webhook_id = webhook.async_generate_id()
                self._data = {
                    **user_input,
                    CONF_HOST: host,
                    CONF_WEBHOOK_ID: self._webhook_id,
                }
                return await self.async_step_recipients()

        schema = vol.Schema(
            {
                vol.Required(CONF_HOST): str,
                vol.Required(CONF_USERNAME): str,
                vol.Required(CONF_PASSWORD): _PASSWORD,
                vol.Optional(CONF_VERIFY_SSL, default=False): bool,
            }
        )
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(schema, user_input or {}),
            errors=errors,
        )

    async def async_step_recipients(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Second step: who gets SMS by default / who may send commands."""
        errors: dict[str, str] = {}
        if user_input is not None:
            options = _clean_options(user_input)
            errors = await _validate_api(
                self.hass,
                self._data[CONF_HOST],
                self._data.get(CONF_VERIFY_SSL, False),
                options,
            )
            if not errors:
                host = self._data[CONF_HOST].split("://", 1)[-1]
                return self.async_create_entry(
                    title=f"Teltonika SMS ({host})", data=self._data, options=options
                )
        return self.async_show_form(
            step_id="recipients",
            data_schema=self.add_suggested_values_to_schema(
                _options_schema({}), user_input or {}
            ),
            errors=errors,
            description_placeholders={
                "webhook_url": _webhook_url(self.hass, self._webhook_id),
                "text_param": INBOUND_TEXT_PARAM,
                "sender_param": INBOUND_SENDER_PARAM,
            },
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            data = {**entry.data, **user_input}
            errors = await _validate(self.hass, data)
            if not errors:
                return self.async_update_reload_and_abort(entry, data=data)
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_USERNAME, default=entry.data[CONF_USERNAME]
                    ): str,
                    vol.Required(CONF_PASSWORD): _PASSWORD,
                }
            ),
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change host / credentials / SSL without removing the entry."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            data = {
                **entry.data,
                **user_input,
                CONF_HOST: build_base_url(user_input[CONF_HOST]),
            }
            errors = await _validate(self.hass, data)
            if not errors:
                return self.async_update_reload_and_abort(entry, data=data)
        schema = vol.Schema(
            {
                vol.Required(CONF_HOST): str,
                vol.Required(CONF_USERNAME): str,
                vol.Required(CONF_PASSWORD): _PASSWORD,
                vol.Optional(CONF_VERIFY_SSL, default=False): bool,
            }
        )
        suggested = {k: v for k, v in entry.data.items() if k != CONF_PASSWORD}
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                schema, user_input or suggested
            ),
            errors=errors,
        )


def _options_schema(current: Mapping[str, Any]) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(
                CONF_NOTIFY_NAME,
                default=current.get(CONF_NOTIFY_NAME, DEFAULT_NOTIFY_NAME),
            ): str,
            vol.Optional(
                CONF_DEFAULT_RECIPIENTS,
                default=current.get(CONF_DEFAULT_RECIPIENTS, []),
            ): _PHONES,
            vol.Optional(
                CONF_ALLOWED_SENDERS,
                default=current.get(CONF_ALLOWED_SENDERS, []),
            ): _PHONES,
            vol.Optional(
                CONF_API_USERNAME,
                description={"suggested_value": current.get(CONF_API_USERNAME, "")},
            ): str,
            vol.Optional(CONF_API_PASSWORD): _PASSWORD,
        }
    )


def _clean_options(
    user_input: Mapping[str, Any], previous: Mapping[str, Any] | None = None
) -> dict[str, Any]:
    previous = previous or {}
    api_user = (user_input.get(CONF_API_USERNAME) or "").strip()
    api_pass = user_input.get(CONF_API_PASSWORD) or ""
    if api_user and not api_pass and api_user == previous.get(CONF_API_USERNAME):
        api_pass = previous.get(CONF_API_PASSWORD, "")  # keep stored password
    return {
        CONF_API_USERNAME: api_user,
        CONF_API_PASSWORD: api_pass if api_user else "",
        CONF_NOTIFY_NAME: slugify(user_input.get(CONF_NOTIFY_NAME) or DEFAULT_NOTIFY_NAME),
        CONF_DEFAULT_RECIPIENTS: normalize_numbers(
            user_input.get(CONF_DEFAULT_RECIPIENTS)
        ),
        CONF_ALLOWED_SENDERS: normalize_numbers(user_input.get(CONF_ALLOWED_SENDERS)),
    }


class Rut240OptionsFlow(OptionsFlow):
    """Recipients, allowed senders, service name."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            options = _clean_options(user_input, self.config_entry.options)
            errors = await _validate_api(
                self.hass,
                self.config_entry.data[CONF_HOST],
                self.config_entry.data.get(CONF_VERIFY_SSL, False),
                options,
            )
            if not errors:
                return self.async_create_entry(data=options)
        return self.async_show_form(
            step_id="init",
            data_schema=_options_schema(self.config_entry.options),
            errors=errors,
            description_placeholders={
                "webhook_url": _webhook_url(
                    self.hass, self.config_entry.data[CONF_WEBHOOK_ID]
                ),
                "text_param": INBOUND_TEXT_PARAM,
                "sender_param": INBOUND_SENDER_PARAM,
            },
        )
