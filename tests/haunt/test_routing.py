"""Property H1 and examples for the Route_Function (Req 2.1)."""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from revenant.haunt.routing import RoutingTable, parse_hosts, route

SLUG = "yahoo-finance-ichart"
YAHOO_HOSTS = ("ichart.yahoo.com", "ichart.finance.yahoo.com", "real-chart.finance.yahoo.com")


def expected_route(table_hosts: frozenset[str], slug: str, host: str) -> str | None:
    """Oracle written from Req 2.1: lowercase, strip one `:<digits>` suffix only when the rest
    has no `:`, then compare for equality with the lowercased table hosts."""
    lowered = host.lower()
    head, sep, tail = lowered.rpartition(":")
    if sep and tail and tail.isascii() and tail.isdigit() and ":" not in head:
        lowered = head
    return slug if lowered in {h.lower() for h in table_hosts} else None


_label = st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789-", min_size=1, max_size=8)
_domain = st.lists(_label, min_size=2, max_size=4).map(".".join)


@st.composite
def mixed_case(draw: st.DrawFn, text: str) -> str:
    flips = draw(st.lists(st.booleans(), min_size=len(text), max_size=len(text)))
    return "".join(c.upper() if f else c for c, f in zip(text, flips, strict=True))


@st.composite
def tables(draw: st.DrawFn) -> RoutingTable:
    base = draw(st.lists(st.sampled_from(YAHOO_HOSTS), min_size=1, unique=True))
    extra = draw(st.lists(_domain, max_size=2))
    hosts = [draw(mixed_case(h)) for h in [*base, *extra]]
    return RoutingTable(slug=SLUG, hosts=frozenset(hosts))


@st.composite
def host_near(draw: st.DrawFn, table: RoutingTable) -> str:
    """A table host (or another name) in mixed case, decorated with port, dot or colon variants."""
    name = draw(st.one_of(st.sampled_from(sorted(table.hosts)), _domain))
    name = draw(mixed_case(name))
    port = str(draw(st.integers(min_value=0, max_value=99999)))
    return draw(
        st.sampled_from(
            [
                name,
                f"{name}:{port}",
                f"{name}.",
                f"{name}.:{port}",
                f"{name}:",
                f"{name}:{port}:{port}",
                f"{name}:{port}x",
                f" {name}",
            ]
        )
    )


def hosts_for(table: RoutingTable) -> st.SearchStrategy[str]:
    return st.one_of(
        host_near(table),
        st.sampled_from(["[::1]", "[::1]:80", "::1", "127.0.0.1", "127.0.0.1:8080", "localhost", ""]),
        st.text(max_size=40),
    )


# Feature: haunt, Property 1 (H1): Routing is exact after case and port normalisation
@settings(max_examples=100)
@given(data=st.data())
def test_route_is_exact_after_case_and_port_normalisation(data: st.DataObject) -> None:
    table = data.draw(tables())
    host = data.draw(hosts_for(table))
    assert route(table, host) == expected_route(table.hosts, table.slug, host)


def test_examples() -> None:
    table = RoutingTable(slug=SLUG, hosts=frozenset(YAHOO_HOSTS))
    assert route(table, "ICHART.yahoo.com:80") == SLUG
    assert route(table, "Real-Chart.Finance.Yahoo.COM") == SLUG
    assert route(table, "ichart.yahoo.com.") is None
    assert route(table, "[::1]") is None
    assert route(table, "ichart.yahoo.com:80:80") is None
    assert route(table, "nohost.invalid") is None


def test_table_and_parse_hosts_lowercase() -> None:
    table = RoutingTable(slug=SLUG, hosts=frozenset({"ICHART.Yahoo.com"}))
    assert table.hosts == frozenset({"ichart.yahoo.com"})
    assert parse_hosts(" ICHART.yahoo.com, ,real-chart.finance.yahoo.com ") == frozenset(
        {"ichart.yahoo.com", "real-chart.finance.yahoo.com"}
    )
