"""Routing_Table and Route_Function (Req 2.1). Pure: imports nothing from mitmproxy."""

from __future__ import annotations

import re
from dataclasses import dataclass

from revenant.exhume.models import Tombstone

_PORT_SUFFIX = re.compile(r":[0-9]+\Z")


@dataclass(frozen=True)
class RoutingTable:
    """Every host of one Tombstone, lowercased, mapped to its slug."""

    slug: str
    hosts: frozenset[str]

    def __post_init__(self) -> None:
        object.__setattr__(self, "hosts", frozenset(h.lower() for h in self.hosts))

    @classmethod
    def from_tombstone(cls, tombstone: Tombstone) -> RoutingTable:
        return cls(slug=tombstone.slug, hosts=frozenset(tombstone.hosts))


def _strip_port(host: str) -> str:
    """Remove one `:<digits>` suffix, but only when the rest holds no `:` (so IPv6 stays intact)."""
    match = _PORT_SUFFIX.search(host)
    if match is None:
        return host
    rest = host[: match.start()]
    return host if ":" in rest else rest


def route(table: RoutingTable, host: str) -> str | None:
    """The slug when the lowercased, port-stripped host equals a table host; otherwise None."""
    return table.slug if _strip_port(host.lower()) in table.hosts else None


def parse_hosts(csv: str) -> frozenset[str]:
    """Parse the addon's comma-separated `haunt_hosts` option; blanks are dropped."""
    return frozenset(part.strip().lower() for part in csv.split(",") if part.strip())
