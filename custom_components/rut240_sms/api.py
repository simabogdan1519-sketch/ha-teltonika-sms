"""Minimal client for the Teltonika RutOS SMS Gateway (Post/Get)."""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Iterable
from typing import Any

import aiohttp

from .const import DEFAULT_TIMEOUT, MAX_RECIPIENTS, SMS_SEND_PATH

_LOGGER = logging.getLogger(__name__)

_NON_DIGIT = re.compile(r"[^\d]")


class Rut240Error(Exception):
    """Base error."""


class Rut240AuthError(Rut240Error):
    """Wrong Post/Get username or password."""


class Rut240ConnectionError(Rut240Error):
    """Router unreachable."""


class Rut240PermissionError(Rut240Error):
    """The API user may not use this endpoint."""


class Rut240SendError(Rut240Error):
    """Router refused to send the SMS."""


def build_base_url(host: str) -> str:
    """Accept '192.168.1.1', 'router.lan:8443' or a full URL."""
    host = host.strip().rstrip("/")
    if not host.startswith(("http://", "https://")):
        host = f"https://{host}"
    return host


def split_numbers(raw: Any) -> list[str]:
    """Flatten str / int / list / 'a, b; c' into a list of raw number strings."""
    if raw is None:
        return []
    if isinstance(raw, (str, int)):
        raw = [raw]
    out: list[str] = []
    for item in raw:
        for part in re.split(r"[,;\n]", str(item)):
            if part := part.strip():
                out.append(part)
    return out


def normalize_number(raw: Any) -> str:
    """Return a dialable number.

    Templates render '+40751...' as the integer 40751..., losing the '+'.
    Rules: keep leading '+'; '00' prefix -> '+'; national '0...' stays as is;
    anything else that is only digits gets a '+' back.
    """
    text = str(raw).strip()
    plus = text.startswith("+")
    digits = _NON_DIGIT.sub("", text)
    if not digits:
        return ""
    if plus:
        return f"+{digits}"
    if digits.startswith("00"):
        return f"+{digits[2:]}"
    if digits.startswith("0"):
        return digits
    return f"+{digits}"


def normalize_numbers(raw: Any) -> list[str]:
    """Normalize and de-duplicate, keeping order."""
    out: list[str] = []
    for part in split_numbers(raw):
        num = normalize_number(part)
        if num and num not in out:
            out.append(num)
    return out


_CONTACT = re.compile(r"^\s*(?P<name>[^:=]*[^\W\d_][^:=]*?)\s*[:=]\s*(?P<number>.*\d.*)$")


class UnknownRecipient(ValueError):
    """A target is neither a phone number nor a known contact name."""


def parse_contact(text: Any) -> tuple[str | None, str]:
    """'Mama: +40712…' -> ('Mama', '+40712…'); '0712…' -> (None, '0712…')."""
    raw = str(text).strip()
    if match := _CONTACT.match(raw):
        return match.group("name").strip(), normalize_number(match.group("number"))
    return None, normalize_number(raw)


def normalize_contacts(raw: Any) -> list[str]:
    """Clean up option entries, keeping optional names: ['Mama: +40712…', '+40722…']."""
    out: list[str] = []
    seen: list[str] = []
    for part in split_numbers(raw):
        name, number = parse_contact(part)
        if not number or number in seen:
            continue
        seen.append(number)
        out.append(f"{name}: {number}" if name else number)
    return out


class Contacts:
    """Numbers with optional names, as stored in the options."""

    def __init__(self, entries: Any) -> None:
        self.entries: list[tuple[str | None, str]] = [
            parse_contact(item) for item in normalize_contacts(entries)
        ]

    @property
    def numbers(self) -> list[str]:
        return [number for _, number in self.entries]

    def number_for(self, name: str) -> str | None:
        key = name.strip().casefold()
        for contact_name, number in self.entries:
            if contact_name and contact_name.casefold() == key:
                return number
        return None

    def name_for(self, number: str) -> str | None:
        for contact_name, contact_number in self.entries:
            if contact_name and numbers_match(number, contact_number):
                return contact_name
        return None


def resolve_targets(raw: Any, *books: Contacts) -> list[str]:
    """Targets may be numbers, contact names or 'Name: number'. Raises UnknownRecipient."""
    out: list[str] = []
    for part in split_numbers(raw):
        number = None
        if not any(ch.isdigit() for ch in part):
            number = next((n for b in books if (n := b.number_for(part))), None)
            if number is None:
                raise UnknownRecipient(part)
        else:
            number = parse_contact(part)[1]
        if number and number not in out:
            out.append(number)
    return out


def numbers_match(first: str, second: str) -> bool:
    """Compare numbers ignoring format ('+40751…' == '0751…' == '0040751…')."""
    a = _NON_DIGIT.sub("", str(first)).lstrip("0")
    b = _NON_DIGIT.sub("", str(second)).lstrip("0")
    if not a or not b:
        return False
    if a == b:
        return True
    short, long_ = sorted((a, b), key=len)
    # National vs international form: the national part is a suffix.
    return len(short) >= 7 and long_.endswith(short) and len(long_) - len(short) <= 3


def is_allowed(sender: str, allowed: Iterable[str]) -> bool:
    """Empty allow-list means everyone is allowed."""
    allowed = list(allowed)
    if not allowed:
        return True
    return any(numbers_match(sender, item) for item in allowed)


class Rut240Client:
    """Talks to /cgi-bin/sms_send on the router."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        host: str,
        username: str,
        password: str,
    ) -> None:
        self._session = session
        self._url = f"{build_base_url(host)}{SMS_SEND_PATH}"
        self._username = username
        self._password = password

    async def _get(self, params: dict[str, str]) -> tuple[int, str]:
        query = {"username": self._username, "password": self._password, **params}
        try:
            async with asyncio.timeout(DEFAULT_TIMEOUT):
                async with self._session.get(self._url, params=query) as resp:
                    return resp.status, (await resp.text()).strip()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise Rut240ConnectionError(str(err) or type(err).__name__) from err

    async def async_validate(self) -> None:
        """Check reachability and credentials WITHOUT sending an SMS.

        RutOS answers 401 'Bad username or password' before looking at the
        number, so a request without number/text is enough.
        """
        status, _ = await self._get({})
        if status == 401:
            raise Rut240AuthError
        if status in (404, 403):
            raise Rut240ConnectionError(
                f"HTTP {status}: SMS Gateway Post/Get seems disabled on the router"
            )

    async def async_send_sms(self, number: str, text: str) -> None:
        """Send one SMS."""
        status, body = await self._get({"number": number, "text": text})
        if status == 401:
            raise Rut240AuthError
        if status != 200 or not body.upper().startswith("OK"):
            raise Rut240SendError(f"HTTP {status}: {body[:200]}")
        _LOGGER.debug("SMS sent to %s", number)

    async def async_send_many(self, numbers: list[str], text: str) -> list[str]:
        """Send to several numbers sequentially (one modem). Return failures."""
        if len(numbers) > MAX_RECIPIENTS:
            raise Rut240SendError(
                f"Too many recipients ({len(numbers)} > {MAX_RECIPIENTS})"
            )
        failed: list[str] = []
        for number in numbers:
            try:
                await self.async_send_sms(number, text)
            except Rut240AuthError:
                raise
            except Rut240Error as err:
                _LOGGER.error("SMS to %s failed: %s", number, err)
                failed.append(number)
        return failed
