"""The `HAUNT-EVENT {json}` channel from the addon to the runner, and the Haunt_Line (Req 2.7).

`HauntEvent` holds only what the addon knows and the Haunt_Record stores. The monotonic receive
time used for the Alive_Verdict window is attached by the runner's reader thread as a
`TimedEvent`, because a monotonic clock value means nothing outside the runner process.
"""

from __future__ import annotations

from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict, ValidationError

PREFIX = "HAUNT-EVENT "
UNROUTED = "unrouted"


class HauntEvent(BaseModel):
    """One request the Haunt_Proxy answered."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    host: str  # Target_Host as the client sent it, without its port
    slug: str  # the slug, or "unrouted"
    status: int  # status code the client received
    bytes: int  # body length the client received


@dataclass(frozen=True)
class TimedEvent:
    """A HauntEvent plus the runner's `time.monotonic()` at the moment it was read."""

    event: HauntEvent
    received: float


def encode(event: HauntEvent) -> str:
    """One stdout line for the addon to print (no trailing newline)."""
    return PREFIX + event.model_dump_json()


def parse(line: str) -> HauntEvent | None:
    """The event on a `HAUNT-EVENT` line; None for any other line or malformed JSON."""
    line = line.rstrip("\r\n")
    if not line.startswith(PREFIX):
        return None
    try:
        return HauntEvent.model_validate_json(line[len(PREFIX) :])
    except ValidationError:
        return None


def format_haunt_line(event: HauntEvent) -> str:
    """`HAUNT <host> -> <slug|unrouted>  <status>  <n> B`."""
    return f"HAUNT {event.host} -> {event.slug}  {event.status}  {event.bytes} B"
