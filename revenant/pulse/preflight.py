"""Preflight: every check of Req 1.2, all failures listed at once (Req 1.3).

Reads files only: starts no process, opens no socket and writes no file. Does not import
`hypothesis`; its presence is checked with `importlib.util.find_spec`.
"""

from __future__ import annotations

import hashlib
import importlib.util
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import ValidationError

from revenant.autopsy.contract import Contract, load_contract
from revenant.exhume.models import Index, Tombstone, TombstoneError, load_tombstone
from revenant.pulse.errors import PulseError
from revenant.pulse.oracle import Oracle, OracleProblems, build_oracle
from revenant.reanimate.record import DonorIndex

DEFAULT_PORTS = {"http": 80, "https": 443}
INSTALL_HINT = 'pip install -e ".[pulse]"'


@dataclass(frozen=True)
class RemoteSpec:
    """A Remote_Target base: scheme, host, port (default filled) and path prefix.

    `path` has no trailing slash and is "" for the root, so a request goes to
    `base()` + the Contract endpoint path (`/table.csv`).
    """

    scheme: str
    host: str
    port: int
    path: str

    def display(self) -> str:
        """`scheme://host:port`, never the path: the Pulse_Record `target` (Req 7.3)."""
        host = f"[{self.host}]" if ":" in self.host else self.host
        return f"{self.scheme}://{host}:{self.port}"

    def base(self) -> str:
        """`scheme://host:port<path>`, the prefix of every request URL (Req 2.2)."""
        return self.display() + self.path


@dataclass(frozen=True)
class Inputs:
    """Everything the run needs, loaded and checked by `preflight`."""

    tombstone: Tombstone
    contract: Contract
    donor_index: DonorIndex
    donor_bytes: dict[str, bytes]
    error_page: bytes
    index: Index
    evidence_root: Path
    oracle: Oracle
    remote: RemoteSpec | None


def parse_url(text: str) -> RemoteSpec | None:
    """A Remote_Target base URL, or None unless scheme http/https, a host, no query, no fragment.

    The path is kept as a prefix with trailing slashes removed ("" for the root).
    """
    try:
        parts = urlsplit(text)
        port = parts.port
    except ValueError:
        return None
    scheme = parts.scheme.lower()
    host = parts.hostname
    if scheme not in DEFAULT_PORTS or not host or parts.query or parts.fragment:
        return None
    if "?" in text or "#" in text:  # an empty query or fragment is still one
        return None
    port = port if port is not None else DEFAULT_PORTS[scheme]
    return RemoteSpec(scheme, host, port, parts.path.rstrip("/"))


def _validation(exc: ValidationError) -> str:
    items = (f"{'.'.join(str(p) for p in e['loc']) or '<root>'}: {e['msg']}" for e in exc.errors())
    return "; ".join(items)


def _read(path: Path, what: str, problems: list[str]) -> bytes | None:
    try:
        return path.read_bytes()
    except FileNotFoundError:
        problems.append(f"{path.as_posix()}: {what} not found")
    except OSError as exc:
        problems.append(f"{path.as_posix()}: cannot read {what} ({exc})")
    return None


def _load_contract(path: Path, problems: list[str]) -> Contract | None:
    if not path.is_file():
        problems.append(f"{path.as_posix()}: Contract not found")
        return None
    try:
        return load_contract(path)
    except ValidationError as exc:
        problems.append(f"{path.as_posix()}: invalid Contract: {_validation(exc)}")
    except (OSError, ValueError) as exc:
        problems.append(f"{path.as_posix()}: cannot read Contract ({exc})")
    return None


def _load_donors(
    slug_dir: Path, problems: list[str]
) -> tuple[DonorIndex | None, dict[str, bytes], set[str]]:
    """The Donor_Index, the verified donor bytes by symbol, and the symbols that failed."""
    path = slug_dir / "donor" / "index.json"
    raw = _read(path, "Donor_Index", problems)
    if raw is None:
        return None, {}, set()
    try:
        index = DonorIndex.model_validate_json(raw)
    except ValidationError as exc:
        problems.append(f"{path.as_posix()}: invalid Donor_Index: {_validation(exc)}")
        return None, {}, set()
    good: dict[str, bytes] = {}
    bad: set[str] = set()
    for symbol in sorted(index.entries):
        entry = index.entries[symbol]
        file = slug_dir / "donor" / entry.file
        data = _read(file, f"Donor_File for {symbol!r}", problems)
        if data is None:
            bad.add(symbol)
            continue
        actual = hashlib.sha256(data).hexdigest()
        if actual != entry.sha256:
            problems.append(
                f"{file.as_posix()}: SHA-256 {actual} does not match Donor_Index {entry.sha256}"
            )
            bad.add(symbol)
            continue
        good[symbol] = data
    return index, good, bad


def _load_index(path: Path, problems: list[str]) -> Index | None:
    raw = _read(path, "Evidence_Index", problems)
    if raw is None:
        return None
    try:
        return Index.model_validate_json(raw)
    except ValidationError as exc:
        problems.append(f"{path.as_posix()}: invalid Evidence_Index: {_validation(exc)}")
    return None


def _oracle(
    slug: str,
    contract: Contract,
    tombstone: Tombstone | None,
    donor_index: DonorIndex | None,
    donor_bytes: dict[str, bytes],
    bad: set[str],
    error_page: bytes,
    problems: list[str],
) -> Oracle | None:
    """Build the Oracle on the verified donors only, so Contract problems are listed even when
    a donor check failed; a Demo_Request problem caused by an already reported donor failure
    is not repeated. When the Tombstone failed to load, a stand-in Tombstone lets the Contract
    checks run, and the Demo_Request problems it causes are dropped (Req 1.3)."""
    stand_in = tombstone is None
    if tombstone is None:
        tombstone = Tombstone(
            slug=slug, name=slug, died="", hosts=["-"], paths=["-"], mimetypes=["-"]
        )
    base = donor_index or DonorIndex(slug=slug)
    usable = base.model_copy(
        update={"entries": {s: e for s, e in base.entries.items() if s not in bad}}
    )
    try:
        return build_oracle(contract, tombstone, usable, donor_bytes, error_page)
    except OracleProblems as exc:
        required = tombstone.donor_required[0] if tombstone.donor_required else None
        caused = stand_in or donor_index is None or required in bad
        problems.extend(
            p for p in exc.problems if not (caused and p.startswith("tombstone: donor_required"))
        )
    return None


def preflight(slug: str, url: str | None, root: Path) -> Inputs:
    """Run every check of Req 1.2; raise PulseError("preflight", ..., 2) listing every failure."""
    problems: list[str] = []
    try:
        tombstone: Tombstone | None = load_tombstone(slug, root / "tombstones")
    except TombstoneError as exc:
        problems.append(str(exc))
        tombstone = None
    slug_dir = root / "crypt" / slug
    contract = _load_contract(slug_dir / "contract.json", problems)
    donor_index, donor_bytes, bad = _load_donors(slug_dir, problems)
    error_page = _read(slug_dir / "error-404.html", "Error_Page", problems)
    evidence_root = root / "evidence" / slug
    index = _load_index(evidence_root / "index.json", problems)
    oracle = None
    if contract is not None:
        oracle = _oracle(
            slug, contract, tombstone, donor_index, donor_bytes, bad, error_page or b"", problems
        )
    remote = None
    if url is not None:
        remote = parse_url(url)
        if remote is None:
            problems.append(
                f"--url {url!r}: needs scheme http or https, a host, and no query or fragment"
            )
    elif not (server := slug_dir / "server.py").is_file():
        problems.append(f"{server.as_posix()}: server not found (needed without --url)")
    if importlib.util.find_spec("hypothesis") is None:
        problems.append(f"hypothesis: package not importable; install it with {INSTALL_HINT}")
    if problems:
        raise PulseError("preflight", "\n".join(problems), 2)
    assert tombstone and contract and donor_index and error_page is not None and index and oracle
    return Inputs(
        tombstone=tombstone,
        contract=contract,
        donor_index=donor_index,
        donor_bytes=donor_bytes,
        error_page=error_page,
        index=index,
        evidence_root=evidence_root,
        oracle=oracle,
        remote=remote,
    )
