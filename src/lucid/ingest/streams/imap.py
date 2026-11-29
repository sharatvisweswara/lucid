"""IMAP email acquire adapter."""

import asyncio
import base64
import email
import html
import logging
import re
import socket
import uuid
from dataclasses import dataclass
from email.header import decode_header
from email.message import Message
from ipaddress import IPv4Network, IPv6Network, ip_address, ip_network
from typing import TypedDict

from lucid.ingest.acquire import AcquiredContent
from lucid.ingest.streams.email_capture import canonicalize_mailbox
from lucid.understanding.evidence import TextPart

log = logging.getLogger(__name__)

_BLOCKED_NETWORKS = [
    "10.0.0.0/8",
    "172.16.0.0/12",
    "192.168.0.0/16",
    "127.0.0.0/8",
    "::1/128",
    "169.254.0.0/16",
    "fc00::/7",
    "fe80::/10",
]

_INGESTABLE_ATTACHMENT_TYPES = {
    "application/pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/msword",
}


def decode_mail_header(value: str) -> str:
    """Decode RFC 2047 encoded headers into normal Unicode text."""
    if not value:
        return ""

    decoded_parts: list[str] = []
    for part, charset in decode_header(value):
        if isinstance(part, bytes):
            if charset:
                decoded_parts.append(part.decode(charset, errors="replace"))
            else:
                decoded_parts.append(part.decode("utf-8", errors="replace"))
        else:
            decoded_parts.append(part)

    return "".join(decoded_parts).strip()


def _is_private_host(host: str) -> bool:
    """Return True if any resolved address for host is non-public."""
    try:
        addrs = socket.getaddrinfo(host, None)
    except OSError:
        return True

    for *_, sockaddr in addrs:
        addr_str = sockaddr[0]
        try:
            ip = ip_address(addr_str)
        except ValueError:
            return True
        for net_str in _BLOCKED_NETWORKS:
            try:
                net: IPv4Network | IPv6Network = ip_network(net_str, strict=False)
            except ValueError:
                continue
            if ip in net:
                return True

    return False


def _assert_public_host(host: str) -> None:
    """Raise ValueError if host resolves to a private/loopback address (SSRF guard)."""
    if not host:
        raise ValueError("Empty IMAP hostname")
    if _is_private_host(host):
        raise ValueError(
            f"IMAP host {host!r} resolves to a non-public address — blocked (SSRF guard)"
        )


async def connect_imap(config: dict, password: str):
    """Connect and authenticate to an IMAP server.

    SSRF guard: resolves and validates the host before connecting (DNS rebinding safe).
    Raises PermissionError on authentication failure; callers should call
    disable_stream_immediately on PermissionError and NOT record_stream_failure.
    """
    import aioimaplib

    host = config["host"]
    port = config.get("port", 993)
    username = config["username"]

    await asyncio.to_thread(_assert_public_host, host)

    conn = aioimaplib.IMAP4_SSL(host=host, port=port)
    try:
        await conn.wait_hello_from_server()
        resp = await conn.login(username, password)
        if resp.result != "OK":
            raise PermissionError("IMAP authentication failed")
        return conn
    except BaseException:
        await close_imap(conn)
        raise


async def close_imap(conn) -> None:
    """Close transport and connection task even after failed auth or cancellation.

    IMAP CLOSE can expunge mail, so never use it for validation cleanup.
    """
    protocol = getattr(conn, "protocol", None)
    transport = getattr(protocol, "transport", None)
    if transport is not None:
        transport.close()
    tasks = set(getattr(conn, "tasks", ())) | set(getattr(protocol, "tasks", ()))
    client_task = getattr(conn, "_client_task", None)
    if client_task is not None:
        tasks.add(client_task)
    tasks.discard(asyncio.current_task())
    for task in tasks:
        task.cancel()
    if tasks:
        await asyncio.gather(*tasks, return_exceptions=True)


_UID_RE = re.compile(rb"UID\s+(\d+)", re.IGNORECASE)
_FETCH_RECORD_RE = re.compile(rb"^\s*(?:\*\s+)?\d+\s+FETCH\s+\(", re.IGNORECASE)
_SEQUENCE_UID_RE = re.compile(
    rb"^\s*(?:\*\s+)?(?P<sequence>\d+)\s+FETCH\s+\(.*\bUID\s+(?P<uid>\d+)\b",
    re.IGNORECASE,
)
_EXISTS_RE = re.compile(r"^(?:\*\s+)?(\d+)\s+EXISTS", re.IGNORECASE)
_FLAGS_RE = re.compile(rb"FLAGS\s*\(([^)]*)\)", re.IGNORECASE)
_MESSAGE_ID_HEADER_RE = re.compile(
    rb"^Message-ID[ \t]*:[ \t]*(.*(?:\r?\n[ \t]+.*)*)",
    re.IGNORECASE | re.MULTILINE,
)

# aioimaplib's _handle_responses is recursive (one frame per response line).
# Python's default recursion limit is 1000, so cap each FETCH call to well
# below that to avoid a RecursionError on large mailboxes or burst arrivals.
_FETCH_CHUNK = 200
_METADATA_BATCH_HARD_CAP = 1000
_INITIAL_BACKFILL_HARD_CAP = 500
_IMAP_IDENTIFIER_MAX = 2**32 - 1


class ImapResyncCursor(TypedDict):
    """Resumable newest-to-oldest sequence walk after UIDVALIDITY changes."""

    uidvalidity: int
    next_sequence: int


class ImapMetadataCursor(TypedDict):
    """JSON-safe mailbox cursor consumed later by Phase 3 persistence."""

    uidvalidity: int
    highest_uid: int
    pending_metadata_uids: list[int]
    resync: ImapResyncCursor | None


@dataclass(frozen=True)
class ImapMessageMetadata:
    """The minimal IMAP state needed to decide later selective capture work."""

    mailbox: str
    uidvalidity: int
    uid: int
    message_id: str | None
    flags: tuple[str, ...]

    @property
    def external_id(self) -> str:
        """Return the later-ledger identity without ever reading the MIME body."""
        return metadata_external_id(
            self.message_id,
            mailbox=self.mailbox,
            uidvalidity=self.uidvalidity,
            uid=self.uid,
        )


@dataclass(frozen=True)
class ImapMetadataPoll:
    """Metadata fetched during one bounded mailbox poll plus resumable state."""

    records: tuple[ImapMessageMetadata, ...]
    cursor: ImapMetadataCursor


def _validated_imap_identifier(value: int, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} must be an integer")
    if not 1 <= value <= _IMAP_IDENTIFIER_MAX:
        raise ValueError(f"{name} must be between 1 and {_IMAP_IDENTIFIER_MAX}")
    return value


def _validated_budget(value: int, name: str, maximum: int, *, minimum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} must be an integer")
    if not minimum <= value <= maximum:
        raise ValueError(f"{name} must be between {minimum} and {maximum}")
    return value


def _modified_utf7(value: str) -> str:
    """Encode a canonical mailbox using IMAP4rev1 modified UTF-7."""
    encoded: list[str] = []
    non_ascii: list[str] = []

    def flush_non_ascii() -> None:
        if not non_ascii:
            return
        raw = "".join(non_ascii).encode("utf-16be")
        token = base64.b64encode(raw).decode("ascii").rstrip("=").replace("/", ",")
        encoded.append(f"&{token}-")
        non_ascii.clear()

    for character in value:
        if " " <= character <= "~":
            flush_non_ascii()
            encoded.append("&-" if character == "&" else character)
        else:
            non_ascii.append(character)
    flush_non_ascii()
    return "".join(encoded)


def imap_mailbox_wire_name(mailbox: str) -> str:
    """Return a quoted wire spelling while retaining canonical identity separately."""
    canonical = canonicalize_mailbox(mailbox)
    encoded = _modified_utf7(canonical)
    escaped = encoded.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def metadata_external_id(
    message_id: str | None,
    *,
    mailbox: str,
    uidvalidity: int,
    uid: int,
) -> str:
    """Return the stable identity for a metadata record without fetching its body."""
    uidvalidity = _validated_imap_identifier(uidvalidity, "uidvalidity")
    uid = _validated_imap_identifier(uid, "uid")
    normalized_message_id = (message_id or "").strip()
    if normalized_message_id:
        return normalized_message_id[:512]

    canonical_mailbox = canonicalize_mailbox(mailbox)
    encoded_mailbox = (
        base64.urlsafe_b64encode(canonical_mailbox.encode("utf-8")).decode("ascii").rstrip("=")
    )
    return f"imap-fallback:v1:{encoded_mailbox}:{uidvalidity}:{uid}"


def parse_metadata_fetch_lines(
    lines: list,
    *,
    mailbox: str,
    uidvalidity: int,
) -> list[ImapMessageMetadata]:
    """Parse batched UID/FLAGS/Message-ID FETCH responses without MIME bodies."""
    canonical_mailbox = canonicalize_mailbox(mailbox)
    uidvalidity = _validated_imap_identifier(uidvalidity, "uidvalidity")
    records: list[ImapMessageMetadata] = []
    current: dict[str, object] | None = None

    def finish_current() -> None:
        nonlocal current
        if current is None:
            current = None
            return
        header_bytes = b"".join(current["header_fragments"])
        message_match = _MESSAGE_ID_HEADER_RE.search(header_bytes)
        message_id: str | None = None
        if message_match:
            unfolded = re.sub(rb"\r?\n[ \t]+", b" ", message_match.group(1)).strip()
            try:
                message_id = unfolded.decode("utf-8").strip() or None
            except UnicodeDecodeError:
                # Invalid octets are not safe as a cross-mailbox identity: replacement
                # decoding could collapse distinct raw values onto the same string.
                message_id = None
        records.append(
            ImapMessageMetadata(
                mailbox=canonical_mailbox,
                uidvalidity=uidvalidity,
                uid=int(current["uid"]),
                message_id=message_id or None,
                flags=tuple(current["flags"]),
            )
        )
        current = None

    for raw_line in lines:
        if isinstance(raw_line, str):
            line = raw_line.encode("utf-8")
        elif isinstance(raw_line, (bytes, bytearray)):
            line = bytes(raw_line)
        else:
            continue

        if _FETCH_RECORD_RE.match(line):
            finish_current()
            uid_match = _UID_RE.search(line)
            if uid_match is None:
                continue
            uid = int(uid_match.group(1))
            if not 1 <= uid <= _IMAP_IDENTIFIER_MAX:
                continue
            flags_match = _FLAGS_RE.search(line)
            flags = (
                tuple(flags_match.group(1).decode("utf-8", errors="replace").split())
                if flags_match
                else ()
            )
            current = {"uid": uid, "flags": flags, "header_fragments": []}
            continue
        if current is not None:
            if line.strip() == b")":
                finish_current()
            else:
                current["header_fragments"].append(line)

    finish_current()
    return records


def _uid_set(uids: list[int]) -> str:
    """Format a small UID collection without interpolating mailbox input."""
    ordered = sorted(set(uids))
    ranges: list[str] = []
    start = end = ordered[0]
    for uid in ordered[1:]:
        if uid == end + 1:
            end = uid
            continue
        ranges.append(str(start) if start == end else f"{start}:{end}")
        start = end = uid
    ranges.append(str(start) if start == end else f"{start}:{end}")
    return ",".join(ranges)


async def _fetch_metadata_records(
    conn,
    *,
    mailbox: str,
    uidvalidity: int,
    uids: list[int],
) -> list[ImapMessageMetadata]:
    if not uids:
        return []
    records: list[ImapMessageMetadata] = []
    for offset in range(0, len(uids), _FETCH_CHUNK):
        chunk = uids[offset : offset + _FETCH_CHUNK]
        response = await conn.uid(
            "FETCH",
            _uid_set(chunk),
            "(UID FLAGS BODY.PEEK[HEADER.FIELDS (MESSAGE-ID)])",
        )
        if response.result != "OK":
            continue
        requested = set(chunk)
        records.extend(
            record
            for record in parse_metadata_fetch_lines(
                response.lines,
                mailbox=mailbox,
                uidvalidity=uidvalidity,
            )
            if record.uid in requested
        )
    return records


async def refresh_imap_flags(
    conn,
    mailbox: str,
    uidvalidity: int,
    uids: list[int],
) -> dict[int, tuple[str, ...]]:
    """Refresh selected UIDs with a flags-only fetch, never touching ``\\Seen``."""
    if not uids:
        return {}
    canonical_mailbox = canonicalize_mailbox(mailbox)
    selected = await conn.select(imap_mailbox_wire_name(canonical_mailbox))
    if selected.result != "OK":
        raise RuntimeError(f"IMAP SELECT {canonical_mailbox!r} failed: {selected.result}")
    selected_uidvalidity, _exists_count = _selected_uidvalidity_and_exists(
        selected, canonical_mailbox
    )
    if selected_uidvalidity != uidvalidity:
        raise RuntimeError(
            f"IMAP UIDVALIDITY changed for mailbox {canonical_mailbox!r} "
            f"({uidvalidity} -> {selected_uidvalidity})"
        )

    found: dict[int, tuple[str, ...]] = {}
    for offset in range(0, len(uids), _FETCH_CHUNK):
        chunk = uids[offset : offset + _FETCH_CHUNK]
        response = await conn.uid("FETCH", _uid_set(chunk), "(UID FLAGS)")
        if response.result != "OK":
            raise RuntimeError("IMAP flags refresh failed")
        for raw_line in response.lines:
            if isinstance(raw_line, str):
                line = raw_line.encode("utf-8")
            elif isinstance(raw_line, (bytes, bytearray)):
                line = bytes(raw_line)
            else:
                continue
            if not _FETCH_RECORD_RE.match(line):
                continue
            uid_match = _UID_RE.search(line)
            flags_match = _FLAGS_RE.search(line)
            if uid_match is None or flags_match is None:
                continue
            uid = int(uid_match.group(1))
            if uid in chunk:
                found[uid] = tuple(flags_match.group(1).decode("utf-8", "replace").split())
    return found


async def _fetch_uids_by_seq_chunked(conn, seq_start: int, seq_end: int) -> list[int]:
    """Fetch every requested sequence UID or fail without advancing its cursor."""
    uids: list[int] = []
    for chunk_start in range(seq_start, seq_end + 1, _FETCH_CHUNK):
        chunk_end = min(chunk_start + _FETCH_CHUNK - 1, seq_end)
        response = await conn.fetch(
            str(chunk_start) if chunk_start == chunk_end else f"{chunk_start}:{chunk_end}",
            "(UID)",
        )
        if response.result != "OK":
            raise RuntimeError("IMAP sequence UID discovery failed")
        sequence_uids = _parse_sequence_uids(response.lines)
        expected_sequences = set(range(chunk_start, chunk_end + 1))
        if set(sequence_uids) != expected_sequences:
            raise RuntimeError("IMAP sequence UID discovery returned an incomplete response")
        uids.extend(sequence_uids[sequence] for sequence in range(chunk_start, chunk_end + 1))
    return uids


async def _search_uids_after(conn, highest_uid: int) -> list[int]:
    """Return extant UIDs above a high-water mark without assuming UID density."""
    response = await conn.uid_search("UID", f"{highest_uid + 1}:*")
    if response.result != "OK":
        raise RuntimeError("IMAP UID discovery search failed")

    discovered: list[int] = []
    for raw_line in response.lines:
        if isinstance(raw_line, str):
            decoded = raw_line
        elif isinstance(raw_line, (bytes, bytearray)):
            decoded = bytes(raw_line).decode("ascii", errors="ignore")
        else:
            continue
        tokens = decoded.split()
        if tokens and tokens[0].casefold() == "search":
            tokens = tokens[1:]
        if not all(token.isdecimal() for token in tokens):
            continue
        for token in tokens:
            uid = int(token)
            if highest_uid < uid <= _IMAP_IDENTIFIER_MAX:
                discovered.append(uid)
    return sorted(set(discovered))


def _selected_uidvalidity_and_exists(response, mailbox: str) -> tuple[int, int]:
    server_uidvalidity: int | None = None
    exists_count = 0
    for line in response.lines:
        decoded = (
            line.decode(errors="replace") if isinstance(line, (bytes, bytearray)) else str(line)
        )
        if server_uidvalidity is None:
            uidvalidity_match = re.search(r"\[UIDVALIDITY\s+(\d+)\]", decoded, re.IGNORECASE)
            if uidvalidity_match:
                server_uidvalidity = int(uidvalidity_match.group(1))
        if not exists_count:
            exists_match = _EXISTS_RE.search(decoded)
            if exists_match:
                exists_count = int(exists_match.group(1))
    if server_uidvalidity is None:
        raise RuntimeError(f"Could not determine UIDVALIDITY for mailbox {mailbox!r}")
    _validated_imap_identifier(server_uidvalidity, "uidvalidity")
    if not 0 <= exists_count <= _IMAP_IDENTIFIER_MAX:
        raise RuntimeError(f"Invalid EXISTS count for mailbox {mailbox!r}")
    return server_uidvalidity, exists_count


def receipt_metadata(lines, uid: int) -> dict:
    """Read INTERNALDATE only from the server's FETCH envelope, never the MIME literal."""
    from datetime import UTC, datetime

    if not lines or not isinstance(lines[0], (bytes, bytearray)):
        return {}
    envelope = bytes(lines[0])
    match = re.search(
        rb'(?i)\bINTERNALDATE "([ 0-9]{2}-[A-Za-z]{3}-[0-9]{4} [0-9:]{8} [+-][0-9]{4})"', envelope
    )
    returned_uid = re.search(rb"(?i)\bUID ([0-9]+)\b", envelope)
    if not match or (returned_uid and int(returned_uid[1]) != uid):
        return {}
    try:
        instant = datetime.strptime(match[1].decode("ascii").strip(), "%d-%b-%Y %H:%M:%S %z")
    except ValueError:
        return {}
    return {
        "received_at": instant.astimezone(UTC).isoformat(timespec="seconds"),
        "received_at_source": "imap_internaldate",
    }


async def fetch_imap_message_body(
    conn,
    mailbox: str,
    uidvalidity: int,
    uid: int,
    *,
    metadata: dict | None = None,
) -> bytes:
    """Fetch one claimed RFC822 message without changing its ``\\Seen`` flag.

    The recorded UID is meaningful only inside its original UIDVALIDITY epoch.
    Verify that namespace immediately before the body fetch so a mailbox reset
    can never cause Lucid to ingest an unrelated message that reused the UID.
    """
    canonical_mailbox = canonicalize_mailbox(mailbox)
    uidvalidity = _validated_imap_identifier(uidvalidity, "uidvalidity")
    uid = _validated_imap_identifier(uid, "uid")
    selected = await conn.select(imap_mailbox_wire_name(canonical_mailbox))
    if selected.result != "OK":
        raise RuntimeError(f"IMAP SELECT {canonical_mailbox!r} failed: {selected.result}")
    selected_uidvalidity, _exists_count = _selected_uidvalidity_and_exists(
        selected, canonical_mailbox
    )
    if selected_uidvalidity != uidvalidity:
        raise RuntimeError(
            f"IMAP UIDVALIDITY changed for mailbox {canonical_mailbox!r} "
            f"({uidvalidity} -> {selected_uidvalidity})"
        )

    fetched = await conn.uid("FETCH", str(uid), "(INTERNALDATE BODY.PEEK[])")
    if fetched.result != "OK" or len(fetched.lines) < 2:
        raise RuntimeError("IMAP body fetch failed")
    raw_rfc822 = fetched.lines[1]
    if not isinstance(raw_rfc822, (bytes, bytearray)):
        raise RuntimeError("IMAP body fetch returned an unexpected payload")
    if metadata is not None:
        metadata.update(receipt_metadata(fetched.lines, uid))
    return bytes(raw_rfc822)


def _ordered_unique_uids(values: list[int]) -> list[int]:
    return list(dict.fromkeys(values))


def _parse_sequence_uids(lines: list) -> dict[int, int]:
    sequence_uids: dict[int, int] = {}
    for raw_line in lines:
        if isinstance(raw_line, str):
            line = raw_line.encode("ascii", errors="ignore")
        elif isinstance(raw_line, (bytes, bytearray)):
            line = bytes(raw_line)
        else:
            continue
        match = _SEQUENCE_UID_RE.search(line)
        if match is None:
            continue
        sequence = int(match.group("sequence"))
        uid = int(match.group("uid"))
        if 1 <= sequence <= _IMAP_IDENTIFIER_MAX and 1 <= uid <= _IMAP_IDENTIFIER_MAX:
            sequence_uids[sequence] = uid
    return sequence_uids


async def poll_imap_metadata(
    conn,
    mailbox: str,
    cursor: dict,
    *,
    initial_backfill_count: int,
    metadata_batch_size: int,
) -> ImapMetadataPoll:
    """Fetch one bounded metadata-only mailbox batch and return resumable progress.

    This adapter performs no persistence or admission decisions.  It intentionally
    exposes enough cursor state for Phase 3 to persist after each successful batch.
    """
    metadata_batch_size = _validated_budget(
        metadata_batch_size,
        "metadata_batch_size",
        _METADATA_BATCH_HARD_CAP,
        minimum=1,
    )
    initial_backfill_count = _validated_budget(
        initial_backfill_count,
        "initial_backfill_count",
        _INITIAL_BACKFILL_HARD_CAP,
        minimum=0,
    )

    canonical_mailbox = canonicalize_mailbox(mailbox)
    selected = await conn.select(imap_mailbox_wire_name(canonical_mailbox))
    if selected.result != "OK":
        raise RuntimeError(f"IMAP SELECT {canonical_mailbox!r} failed: {selected.result}")
    uidvalidity, exists_count = _selected_uidvalidity_and_exists(selected, canonical_mailbox)

    old_uidvalidity = cursor.get("uidvalidity")
    if old_uidvalidity is not None:
        old_uidvalidity = _validated_imap_identifier(old_uidvalidity, "cursor uidvalidity")
    same_uidvalidity = old_uidvalidity == uidvalidity
    is_initial = old_uidvalidity is None
    uidvalidity_changed = not is_initial and not same_uidvalidity

    raw_highest_uid = cursor.get("highest_uid", 0) if same_uidvalidity else 0
    if isinstance(raw_highest_uid, bool) or not isinstance(raw_highest_uid, int):
        raise ValueError("cursor highest_uid must be an integer")
    highest_uid = raw_highest_uid
    if not 0 <= highest_uid <= _IMAP_IDENTIFIER_MAX:
        raise ValueError(f"cursor highest_uid must be between 0 and {_IMAP_IDENTIFIER_MAX}")

    pending: list[int] = []
    if same_uidvalidity:
        for pending_uid in cursor.get("pending_metadata_uids", []):
            pending.append(_validated_imap_identifier(pending_uid, "pending metadata UID"))
    pending = _ordered_unique_uids(pending)

    raw_resync = cursor.get("resync") if same_uidvalidity else None
    resync: ImapResyncCursor | None = None
    if raw_resync and raw_resync.get("uidvalidity") == uidvalidity:
        next_sequence = int(raw_resync.get("next_sequence", 0))
        if next_sequence > 0:
            resync = {
                "uidvalidity": uidvalidity,
                "next_sequence": min(next_sequence, exists_count),
            }
    if uidvalidity_changed and exists_count:
        resync = {"uidvalidity": uidvalidity, "next_sequence": exists_count}

    candidates: list[int] = []
    remaining_pending: list[int] = []

    if is_initial:
        initial_count = min(initial_backfill_count, exists_count)
        if exists_count and initial_count == 0:
            highest_uid = max(await _fetch_uids_by_seq_chunked(conn, exists_count, exists_count))
        elif initial_count:
            seq_start = exists_count - initial_count + 1
            initial_uids = sorted(
                set(await _fetch_uids_by_seq_chunked(conn, seq_start, exists_count)),
                reverse=True,
            )
            highest_uid = max(initial_uids)
            candidates = initial_uids[:metadata_batch_size]
            remaining_pending = initial_uids[metadata_batch_size:]
    elif uidvalidity_changed:
        if resync is not None:
            seq_end = resync["next_sequence"]
            seq_start = max(1, seq_end - metadata_batch_size + 1)
            candidates = sorted(
                set(await _fetch_uids_by_seq_chunked(conn, seq_start, seq_end)),
                reverse=True,
            )
            highest_uid = max(candidates)
            resync = (
                {"uidvalidity": uidvalidity, "next_sequence": seq_start - 1}
                if seq_start > 1
                else None
            )
    else:
        new_uids = await _search_uids_after(conn, highest_uid) if exists_count else []
        has_resync_work = resync is not None and resync["next_sequence"] > 0
        forward_lanes = int(bool(new_uids)) + int(has_resync_work)
        pending_quota = (
            metadata_batch_size
            if not forward_lanes
            else max(0, metadata_batch_size - min(forward_lanes, metadata_batch_size))
        )
        candidates.extend(pending[:pending_quota])
        remaining_pending = pending[pending_quota:]

        available = metadata_batch_size - len(candidates)
        if new_uids and has_resync_work and available:
            # Both walks must make progress under sustained arrivals. With the
            # normal budget this divides the remaining slots approximately evenly.
            new_quota = max(1, available // 2)
            if available == 1:
                new_quota = 0  # finish the finite resync before admitting more arrivals
        elif new_uids:
            new_quota = available
        else:
            new_quota = 0

        selected_new_uids = new_uids[:new_quota]
        candidates.extend(selected_new_uids)
        if selected_new_uids:
            highest_uid = max(highest_uid, max(selected_new_uids))

        available = metadata_batch_size - len(candidates)
        if has_resync_work and available:
            seq_end = min(resync["next_sequence"], exists_count)
            seq_start = max(1, seq_end - available + 1)
            resync_uids = sorted(
                set(await _fetch_uids_by_seq_chunked(conn, seq_start, seq_end)),
                reverse=True,
            )
            candidates.extend(resync_uids)
            resync = (
                {"uidvalidity": uidvalidity, "next_sequence": seq_start - 1}
                if seq_start > 1
                else None
            )

    candidates = _ordered_unique_uids(candidates)
    requested = sorted(candidates)
    records = await _fetch_metadata_records(
        conn,
        mailbox=canonical_mailbox,
        uidvalidity=uidvalidity,
        uids=requested,
    )
    records_by_uid = {record.uid: record for record in records if record.uid in requested}
    # Initial discovery and UIDVALIDITY resync walk from the newest sequence down.
    # Preserve that priority despite the server's own FETCH response ordering.
    records = [records_by_uid[uid] for uid in candidates if uid in records_by_uid]
    returned_uids = set(records_by_uid)
    missing_uids = [uid for uid in candidates if uid not in returned_uids]
    next_pending = _ordered_unique_uids(remaining_pending + missing_uids)

    return ImapMetadataPoll(
        records=tuple(records),
        cursor={
            "uidvalidity": uidvalidity,
            "highest_uid": highest_uid,
            "pending_metadata_uids": next_pending,
            "resync": resync,
        },
    )


def _parse_uids_from_fetch_lines(lines: list, min_uid: int = 0) -> list[int]:
    uids = []
    for raw_line in lines:
        if isinstance(raw_line, str):
            line = raw_line.encode("ascii", errors="ignore")
        elif isinstance(raw_line, (bytes, bytearray)):
            line = bytes(raw_line)
        else:
            continue
        m = _UID_RE.search(line)
        if m:
            uid_val = int(m.group(1))
            if min_uid <= uid_val <= _IMAP_IDENTIFIER_MAX:
                uids.append(uid_val)
    return uids


async def _fetch_uids_by_seq(conn, seq_range: str) -> list[int]:
    """Fetch UIDs for a sequence-number range (non-UID FETCH)."""
    resp = await conn.fetch(seq_range, "(UID)")
    if resp.result != "OK":
        return []
    return _parse_uids_from_fetch_lines(resp.lines)


async def _fetch_uids_by_uid_range(conn, uid_from: int, uid_to: str | int) -> list[int]:
    """Fetch UIDs in a UID range, chunked to avoid recursion overflow."""
    resp = await conn.uid("FETCH", f"{uid_from}:{uid_to}", "(FLAGS)")
    if resp.result != "OK":
        return []
    return _parse_uids_from_fetch_lines(resp.lines, min_uid=uid_from)


async def poll_imap_mailbox(
    conn,
    mailbox: str,
    cursor: dict,
    backfill_count: int = 50,
) -> tuple[list[int], int, int]:
    """Return new UIDs in a mailbox since the cursor's highest_uid.

    Returns (uids, new_uidvalidity, new_highest_uid).

    On the initial poll (cursor empty or UIDVALIDITY changed), limits to the
    most recent `backfill_count` messages by sequence number so that a large
    existing inbox doesn't recurse past Python's stack limit.

    Each FETCH call is chunked to at most _FETCH_CHUNK response lines.
    The cursor is not updated here — callers persist it after deferring tasks.
    """
    resp = await conn.select(mailbox)
    if resp.result != "OK":
        raise RuntimeError(f"IMAP SELECT {mailbox!r} failed: {resp.result}")

    server_uidvalidity: int | None = None
    exists_count: int = 0
    for line in resp.lines:
        if isinstance(line, (bytes, bytearray)):
            decoded = line.decode(errors="replace")
        else:
            decoded = str(line)
        if server_uidvalidity is None:
            m = re.search(r"\[UIDVALIDITY\s+(\d+)\]", decoded, re.IGNORECASE)
            if m:
                server_uidvalidity = int(m.group(1))
        if not exists_count:
            m2 = _EXISTS_RE.search(decoded)
            if m2:
                exists_count = int(m2.group(1))

    if server_uidvalidity is None:
        raise RuntimeError(f"Could not determine UIDVALIDITY for mailbox {mailbox!r}")

    if exists_count == 0:
        return [], server_uidvalidity, cursor.get("highest_uid", 0)

    cursor_uidvalidity = cursor.get("uidvalidity")
    if cursor_uidvalidity == server_uidvalidity:
        cursor_highest_uid: int = cursor.get("highest_uid", 0)
    else:
        log.info(
            "IMAP UIDVALIDITY changed for mailbox %r (%s → %s); resetting cursor",
            mailbox,
            cursor_uidvalidity,
            server_uidvalidity,
        )
        cursor_highest_uid = 0

    if cursor_highest_uid == 0:
        # Initial or reset fetch: pull only the last backfill_count messages
        # by sequence number to avoid fetching thousands of lines at once.
        seq_start = max(1, exists_count - backfill_count + 1)
        uids = []
        for chunk_start in range(seq_start, exists_count + 1, _FETCH_CHUNK):
            chunk_end = min(chunk_start + _FETCH_CHUNK - 1, exists_count)
            uids.extend(await _fetch_uids_by_seq(conn, f"{chunk_start}:{chunk_end}"))
    else:
        # Incremental fetch: get new UIDs since cursor, chunked.
        search_from = cursor_highest_uid + 1
        uids = []
        # Fetch in chunks; use "*" for the final chunk upper bound.
        chunk_start = search_from
        while True:
            chunk_end = chunk_start + _FETCH_CHUNK - 1
            batch = await _fetch_uids_by_uid_range(conn, chunk_start, chunk_end)
            uids.extend(batch)
            if len(batch) < _FETCH_CHUNK:
                # Fewer results than chunk size means we've reached the end.
                break
            chunk_start = max(batch) + 1

    uids = sorted(set(uids))
    new_highest_uid = max(uids) if uids else cursor_highest_uid
    return uids, server_uidvalidity, new_highest_uid


def external_id_for_message(msg: Message, uid: int, uidvalidity: int) -> str:
    """Derive a stable external_id for an email message.

    Prefers the Message-ID header; falls back to 'uidvalidity:uid'.
    """
    message_id = (msg.get("Message-ID") or "").strip()
    if message_id:
        return message_id[:512]
    return f"{uidvalidity}:{uid}"


def retained_email_content(raw: bytes, content_type: str, meta: dict):
    """Rebuild analysis input from the selected MIME body retained at capture."""
    from lucid.ingest.normalize import NormalizedDocument, normalize_email_html

    if content_type == "text/plain":
        text = raw.decode("utf-8", errors="strict")
        normalized = NormalizedDocument(text, None)
    elif content_type in {"text/html", "application/xhtml+xml"}:
        normalized = normalize_email_html(raw)
        text = normalized.markdown
    else:
        raise ValueError("source_unavailable")
    structured = {
        key: decode_mail_header(meta[key]) if key in {"subject", "from"} else meta[key]
        for key in ("subject", "from", "date", "external_id")
        if isinstance(meta.get(key), str)
    }
    return AcquiredContent(
        raw_bytes=raw,
        content_type=content_type,
        title=structured.get("subject", ""),
        meta={},
        structured=structured,
        text_parts=(TextPart(id="body", text=text, pointer="/selected_mime_body"),),
        coverage={
            "body": "retained_selected_mime_part",
            "other_mime_parts": "not_analyzed",
            "structured_transformations": {
                "subject": "rfc2047_decoded",
                "from": "rfc2047_decoded",
            },
        },
    ), normalized


async def acquire_email_message(
    raw_rfc822: bytes,
    stream_id: uuid.UUID,
    uid: int,
    uidvalidity: int,
) -> AcquiredContent:
    """Convert raw RFC822 bytes to AcquiredContent.

    Body preference: the most useful readable body.
    """
    msg = email.message_from_bytes(raw_rfc822)

    subject = decode_mail_header(msg.get("Subject") or "")
    from_addr = decode_mail_header(msg.get("From") or "")
    date_str = (msg.get("Date") or "").strip()
    external_id = external_id_for_message(msg, uid, uidvalidity)

    if subject:
        title = subject
    elif from_addr:
        title = f"Email from {from_addr}"
    else:
        title = f"Email UID {uid}"

    meta = {
        "subject": subject,
        "from": from_addr,
        "date": date_str,
        "uid": uid,
        "uidvalidity": uidvalidity,
        "external_id": external_id,
    }

    body_bytes, content_type, body_source = _extract_best_body(msg)
    meta["email_body_source"] = body_source

    return AcquiredContent(
        raw_bytes=body_bytes,
        content_type=content_type,
        title=title,
        meta=meta,
        structured={key: meta[key] for key in ("subject", "from", "date", "external_id")},
        text_parts=(
            (
                TextPart(
                    id="body",
                    text=body_bytes.decode("utf-8", errors="replace"),
                    pointer="/selected_mime_body",
                ),
            )
            if content_type == "text/plain"
            else None
        ),
        coverage={
            "body": "selected_mime_part",
            "other_mime_parts": "not_analyzed",
            "structured_transformations": {
                "subject": "rfc2047_decoded",
                "from": "rfc2047_decoded",
            },
        },
    )


_PLAIN_STUB_RE = re.compile(
    r"("
    r"view (this )?(email|message) in (your )?browser|"
    r"open (this )?(email|message) in (your )?browser|"
    r"does not support html|"
    r"enable html|"
    r"html version|"
    r"this message contains html|"
    r"click here to view"
    r")",
    re.IGNORECASE,
)
_TAG_RE = re.compile(r"<[^>]+>")
_WHITESPACE_RE = re.compile(r"\s+")


def _decode_part_payload(part: Message) -> bytes | None:
    payload = part.get_payload(decode=True)
    if not payload:
        raw_payload = part.get_payload()
        if isinstance(raw_payload, str) and raw_payload:
            return raw_payload.encode("utf-8")
        return None
    charset = part.get_content_charset() or "utf-8"
    try:
        text = payload.decode(charset, errors="replace")
    except LookupError:
        text = payload.decode("utf-8", errors="replace")
    return text.encode("utf-8")


def _readability_text(body: bytes, content_type: str) -> str:
    text = body.decode("utf-8", errors="replace")
    if content_type == "text/html":
        text = _TAG_RE.sub(" ", text)
        text = html.unescape(text)
    return _WHITESPACE_RE.sub(" ", text).strip()


def _body_score(body: bytes, content_type: str) -> int:
    text = _readability_text(body, content_type)
    if not text:
        return 0
    score = len(text)
    if content_type == "text/plain" and _is_plain_stub(text):
        score = min(score, 20)
    return score


def _is_plain_stub(text: str) -> bool:
    return bool(_PLAIN_STUB_RE.search(text))


def _extract_best_body(msg: Message) -> tuple[bytes, str, str]:
    """Walk a MIME message and return (body_bytes, content_type, source).

    Strong plain text still wins, but HTML beats empty or stubby plain text.
    Attachment parts are ignored. Returns empty plain text when no body exists.
    """
    plain: bytes | None = None
    html: bytes | None = None

    if msg.is_multipart():
        for part in msg.walk():
            ct = part.get_content_type()
            cd = part.get("Content-Disposition", "")
            if "attachment" in cd:
                continue
            if ct == "text/plain" and plain is None:
                payload = _decode_part_payload(part)
                if payload:
                    plain = payload
            elif ct == "text/html" and html is None:
                payload = _decode_part_payload(part)
                if payload:
                    html = payload
    else:
        ct = msg.get_content_type()
        payload = _decode_part_payload(msg)
        if payload:
            if ct == "text/plain":
                plain = payload
            elif ct == "text/html":
                html = payload

    if plain is not None and html is not None:
        plain_score = _body_score(plain, "text/plain")
        html_score = _body_score(html, "text/html")
        plain_text = _readability_text(plain, "text/plain")
        if (_is_plain_stub(plain_text) and html_score > plain_score) or html_score > max(
            plain_score * 2, plain_score + 80
        ):
            return html, "text/html", "html"
        return plain, "text/plain", "plain"
    if plain is not None:
        return plain, "text/plain", "plain"
    if html is not None:
        return html, "text/html", "html"
    return b"", "text/plain", "empty"


def extract_attachments(
    msg: Message,
    max_bytes: int = 10 * 1024 * 1024,
) -> list[tuple[bytes, str, str]]:
    """Extract ingestable attachments (PDF, DOC, DOCX) from an email message.

    Returns list of (data, filename, mime_type). Skips oversized attachments.
    """
    results = []
    for part in msg.walk():
        cd = part.get("Content-Disposition", "").lower()
        if "attachment" not in cd:
            continue

        mime_type = part.get_content_type()
        if mime_type not in _INGESTABLE_ATTACHMENT_TYPES:
            continue

        filename = part.get_filename() or "attachment"
        data = part.get_payload(decode=True)
        if not data:
            continue

        if len(data) > max_bytes:
            log.debug(
                "acquire_email: skipping oversized attachment %s (%d bytes)", filename, len(data)
            )
            continue

        results.append((data, filename, mime_type))

    return results
