"""Constants for the Teltonika RUT SMS integration."""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "rut240_sms"

CONF_WEBHOOK_ID: Final = "webhook_id"
CONF_NOTIFY_NAME: Final = "notify_name"
CONF_DEFAULT_RECIPIENTS: Final = "default_recipients"
CONF_ALLOWED_SENDERS: Final = "allowed_senders"

DEFAULT_NOTIFY_NAME: Final = "sms"
DEFAULT_TIMEOUT: Final = 20

# Router side (RutOS: Services > Mobile Utilities > SMS Gateway)
SMS_SEND_PATH: Final = "/cgi-bin/sms_send"
INBOUND_TEXT_PARAM: Final = "text"
INBOUND_SENDER_PARAM: Final = "sender"

EVENT_SMS_RECEIVED: Final = f"{DOMAIN}_received"
SIGNAL_SMS_RECEIVED: Final = f"{DOMAIN}_received_{{entry_id}}"

ATTR_FROM: Final = "from"
ATTR_TEXT: Final = "text"
ATTR_COMMAND: Final = "command"
ATTR_ENTRY_ID: Final = "entry_id"
ATTR_CONFIG_ENTRY_ID: Final = "config_entry_id"

SERVICE_SEND_SMS: Final = "send_sms"

# Hard limit so a bad template can't spam half the phonebook.
MAX_RECIPIENTS: Final = 20

# --- RutOS REST API (optional, for status entities) ---
CONF_API_USERNAME: Final = "api_username"
CONF_API_PASSWORD: Final = "api_password"
SCAN_INTERVAL_SECONDS: Final = 30
