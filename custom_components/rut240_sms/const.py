"""Constants for the Teltonika RUT SMS integration."""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "rut240_sms"

CONF_WEBHOOK_ID: Final = "webhook_id"
CONF_DEFAULT_RECIPIENTS: Final = "default_recipients"
CONF_ALLOWED_SENDERS: Final = "allowed_senders"

DEFAULT_TIMEOUT: Final = 20

# Router side (RutOS: Services > Mobile Utilities > SMS Gateway)
SMS_SEND_PATH: Final = "/cgi-bin/sms_send"
INBOUND_TEXT_PARAM: Final = "text"
INBOUND_SENDER_PARAM: Final = "sender"

EVENT_SMS_RECEIVED: Final = f"{DOMAIN}_received"
SIGNAL_SMS_RECEIVED: Final = f"{DOMAIN}_received_{{entry_id}}"

ATTR_FROM: Final = "from"
ATTR_FROM_NAME: Final = "from_name"
ATTR_TEXT: Final = "text"
ATTR_COMMAND: Final = "command"
ATTR_ENTRY_ID: Final = "entry_id"
ATTR_CONFIG_ENTRY_ID: Final = "config_entry_id"

SERVICE_SEND_SMS: Final = "send_sms"
SERVICE_CALL: Final = "call"

# Hard limit so a bad template can't spam half the phonebook.
MAX_RECIPIENTS: Final = 20
MAX_CALL_RECIPIENTS: Final = 10
CALL_MAX_MESSAGE: Final = 200
CALL_DEFAULT_RING_SECONDS: Final = 35  # includes ~10 s until the phone rings
CALL_DEFAULT_REPEAT: Final = 2

# --- RutOS REST API (optional, for status entities) ---
CONF_API_USERNAME: Final = "api_username"
CONF_API_PASSWORD: Final = "api_password"
SCAN_INTERVAL_SECONDS: Final = 30
