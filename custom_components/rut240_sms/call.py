"""Voice calls through the router's modem (AT commands over the RutOS API)."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import logging
import re
import time
import unicodedata

from .api import Rut240Error, Rut240PermissionError
from .const import CALL_MAX_MESSAGE
from .rest import Rut240RestClient

_LOGGER = logging.getLogger(__name__)

RESULT_ANSWERED = "answered"
RESULT_NO_ANSWER = "no_answer"
RESULT_ENDED = "ended"  # busy, rejected or unreachable
RESULT_FAILED = "failed"

POLL_SECONDS = 1.0
SETUP_GRACE_SECONDS = 6.0  # the call may not be listed yet right after dialling
ANSWER_PAUSE_SECONDS = 1.5  # time to bring the phone to the ear
HANGUP_ATTEMPTS = 3

# +CLCC: <id>,<dir>,<stat>,<mode>,... - dir 0 = outgoing, mode 0 = voice
_CLCC = re.compile(r"\+CLCC:\s*\d+,0,(\d),0,")
_STAT_ACTIVE = "0"
_AT_FAILED = re.compile(r"\bERROR\b|NO CARRIER|NO DIALTONE")
_DIALABLE = re.compile(r"\+?\d{3,15}")
_EXTRA_LETTERS = str.maketrans(
    {"ß": "ss", "ł": "l", "Ł": "L", "ø": "o", "Ø": "O", "đ": "d", "Đ": "D",
     "æ": "ae", "Æ": "AE", "œ": "oe", "Œ": "OE", "’": "'", "–": "-", "—": "-"}
)


@dataclass(frozen=True)
class CallResult:
    """Outcome of one call."""

    number: str
    result: str
    error: str | None = None

    def as_dict(self) -> dict[str, str]:
        out = {"number": self.number, "result": self.result}
        if self.error:
            out["error"] = self.error
        return out


def speech_text(message: str) -> str:
    """Plain ASCII that is safe inside a quoted AT parameter.

    The modem voice only knows ASCII. Quotes and control characters are removed
    so that a message can never end the parameter and start another AT command.
    """
    text = unicodedata.normalize("NFKD", message.translate(_EXTRA_LETTERS))
    text = text.replace("°", " degrees ").encode("ascii", "ignore").decode()
    text = re.sub(r'["\\\x00-\x1f\x7f]', " ", text)
    return " ".join(text.split())[:CALL_MAX_MESSAGE].strip()


def speech_seconds(text: str) -> float:
    """Rough speaking time; digits are read out as words."""
    return 2.5 + 0.09 * len(text) + 0.35 * sum(ch.isdigit() for ch in text)


class Rut240Caller:
    """One modem, so one call at a time."""

    def __init__(self, client: Rut240RestClient) -> None:
        self._client = client
        self._lock = asyncio.Lock()
        self._modem_id: str | None = None

    async def _at(self, command: str) -> str:
        if self._modem_id is None:
            self._modem_id = await self._client.async_modem_id()
        response = await self._client.async_exec_at(self._modem_id, command)
        if _AT_FAILED.search(response):
            raise Rut240Error(f"modem answered: {' '.join(response.split())[:100]}")
        return response

    async def _state(self) -> str | None:
        """<stat> of our outgoing voice call, None when there is none."""
        match = _CLCC.search(await self._at("AT+CLCC"))
        return match.group(1) if match else None

    async def _hang_up(self) -> None:
        for attempt in range(1, HANGUP_ATTEMPTS + 1):
            try:
                await self._at("ATH")
                return
            except Rut240Error as err:
                _LOGGER.warning(
                    "Hang up failed (%s/%s): %s", attempt, HANGUP_ATTEMPTS, err
                )
                await asyncio.sleep(POLL_SECONDS)

    async def _wait_for_answer(self, ring_seconds: float) -> str:
        started = time.monotonic()
        seen = False
        while (elapsed := time.monotonic() - started) < ring_seconds:
            await asyncio.sleep(POLL_SECONDS)
            state = await self._state()
            if state == _STAT_ACTIVE:
                return RESULT_ANSWERED
            if state is not None:
                seen = True
            elif seen or elapsed > SETUP_GRACE_SECONDS:
                return RESULT_ENDED
        return RESULT_NO_ANSWER

    async def _speak(self, text: str, repeat: int) -> None:
        await asyncio.sleep(ANSWER_PAUSE_SECONDS)
        for _ in range(repeat):
            await self._at(f'AT+QWTTS=1,0,2,"{text}"')
            ends = time.monotonic() + speech_seconds(text)
            while time.monotonic() < ends:
                await asyncio.sleep(POLL_SECONDS)
                if await self._state() is None:
                    return  # the other side hung up

    async def async_call(
        self, number: str, message: str | None, ring_seconds: int, repeat: int
    ) -> CallResult:
        """Ring a number; when answered, optionally speak a message. Always hangs up."""
        if not _DIALABLE.fullmatch(number):
            return CallResult(number, RESULT_FAILED, "invalid phone number")
        text = speech_text(message) if message else ""
        async with self._lock:
            result = RESULT_FAILED
            dialled = False
            try:
                if self._modem_id is None:
                    self._modem_id = await self._client.async_modem_id()
                dialled = True  # from here on a call may exist, even after a timeout
                await self._at(f"ATD{number};")
                result = await self._wait_for_answer(ring_seconds)
                if result == RESULT_ANSWERED and text:
                    await self._speak(text, repeat)
            except Rut240PermissionError as err:
                dialled = False  # refused by the API, nothing reached the modem
                return CallResult(number, RESULT_FAILED, str(err))
            except Rut240Error as err:
                # answered + error = the message was possibly not heard
                _LOGGER.debug("Call to %s: %s", number, err)
                return CallResult(number, RESULT_FAILED, str(err) or type(err).__name__)
            finally:
                if dialled:
                    # shield: hang up even if the script calling us is stopped
                    await asyncio.shield(self._hang_up())
            return CallResult(number, result)
