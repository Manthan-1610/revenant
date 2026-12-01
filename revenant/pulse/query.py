"""Request queries and the in-memory request/response records Pulse shares."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol
from urllib.parse import unquote


class HasEndpointPath(Protocol):
    """Anything with the Contract's `endpoints[0].path` (the Oracle)."""

    @property
    def endpoint_path(self) -> str: ...


@dataclass(frozen=True)
class Query:
    """An ordered query; each value is stored in its wire spelling (raw `^` or `%5E`)."""

    pairs: tuple[tuple[str, str], ...]

    def encode(self) -> str:
        """Join `name=value` with `&` exactly as stored, with no re-encoding."""
        return "&".join(f"{name}={value}" for name, value in self.pairs)

    def get(self, name: str) -> str | None:
        """Return the percent-decoded value of the first pair named `name`, or None if absent."""
        for key, value in self.pairs:
            if key == name:
                return unquote(value)
        return None


def path_query(oracle: HasEndpointPath, q: Query) -> str:
    """Return the request target: the endpoint path, `?`, and the encoded query."""
    return oracle.endpoint_path + "?" + q.encode()


@dataclass(frozen=True)
class Observed:
    """One response as received from the Target."""

    status: int
    headers: list[tuple[str, str]]
    body: bytes


@dataclass(frozen=True)
class Failure:
    """A failed example: the request (path and query), what was expected, what was seen."""

    request: str
    expected: str
    observed: str
