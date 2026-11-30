# SPDX-License-Identifier: GPL-3.0-or-later
"""SBPL framing helpers.

Commands are bytes. A job is ESC A, then one or more ESC-prefixed commands,
then ESC Z. The programming reference says the stream must not be broken by
CR or LF (Unit 2, "Using Basic").
"""

from __future__ import annotations

import re

ESC = b"\x1b"
STX = b"\x02"
ETX = b"\x03"
SOH = b"\x01"
ENQ = b"\x05"

# A network command is one complete ESC-delimited body, nothing else.
NETWORK_BODY = re.compile(rb"^(?:W[123][0-9]{12}|WI[01]|WM[01]|I3[012])$")


class SBPLError(ValueError):
    """The command or the file is not valid SBPL for this tool."""


def frame_parts(parts: list[bytes]) -> bytes:
    """Build one ESC A ... ESC Z frame from command bodies.

    Each body is the bytes that follow its own ESC. Text commands must not
    contain ESC, CR, or LF. Pass binary graphic data as its own part; those
    bytes are copied unchanged and may contain any value.
    """
    if not parts:
        raise SBPLError("a frame needs at least one command")
    out = bytearray(b"\x1bA")
    for part in parts:
        if not part:
            raise SBPLError("empty command")
        out.extend(b"\x1b")
        out.extend(part)
    out.extend(b"\x1bZ")
    return bytes(out)


def frame(body: bytes) -> bytes:
    """One command in its own frame."""
    if b"\r" in body or b"\n" in body or b"\x1b" in body:
        raise SBPLError("command text must not contain ESC, CR, or LF")
    return frame_parts([body])


def command_parts(frame_bytes: bytes) -> list[bytes]:
    """Return the ESC-delimited bodies inside one frame, excluding A and Z."""
    if not frame_bytes.startswith(b"\x1bA") or not frame_bytes.endswith(b"\x1bZ"):
        raise SBPLError("frame must start with ESC A and end with ESC Z")
    middle = frame_bytes[2:-2]
    if not middle.startswith(b"\x1b"):
        raise SBPLError("frame has no command after ESC A")
    return [part for part in middle.split(b"\x1b") if part]


def network_mix_error(frame_bytes: bytes) -> str | None:
    """Refuse a frame that puts a LAN command next to anything else.

    WI, W1, W2, W3, and WM each say they cannot be combined with other
    commands. I3 is a LAN-mode command and is sent alone for the same reason.
    """
    try:
        parts = command_parts(frame_bytes)
    except SBPLError:
        return None
    if any(NETWORK_BODY.match(part) for part in parts) and len(parts) != 1:
        return (
            "a network command (W1, W2, W3, WI, WM, or I3) must be the only "
            "command in its ESC A ... ESC Z frame"
        )
    return None


def split_frames(data: bytes) -> list[bytes]:
    """Split a buffer into ESC A ... ESC Z frames with nothing left over."""
    frames: list[bytes] = []
    rest = data
    while rest:
        if not rest.startswith(b"\x1bA"):
            raise SBPLError("SBPL data does not start with ESC A")
        end = rest.find(b"\x1bZ")
        if end < 0:
            raise SBPLError("SBPL frame is missing ESC Z")
        frames.append(rest[: end + 2])
        rest = rest[end + 2 :]
    if not frames:
        raise SBPLError("file is empty")
    return frames


def prepare_file(data: bytes, mode: str) -> bytes:
    """Turn a file into the bytes that would go on the socket.

    ``text`` replaces ``<ESC>`` and drops CR/LF, because the manual prints
    commands on separate lines that must not be sent. ``binary`` is sent
    unchanged. ``auto`` uses text mode only when the file has ``<ESC>`` and
    no raw ESC byte.
    """
    if mode not in {"auto", "text", "binary"}:
        raise SBPLError("file mode must be auto, text, or binary")
    if mode == "auto":
        if b"\x1b" not in data and (b"<ESC>" in data or b"<esc>" in data):
            mode = "text"
        else:
            mode = "binary"
    if mode == "text":
        data = data.replace(b"<ESC>", b"\x1b").replace(b"<esc>", b"\x1b")
        data = data.replace(b"\r", b"").replace(b"\n", b"")
    if not data:
        raise SBPLError("file is empty")
    return data


def preview(payload: bytes, limit: int = 192) -> str:
    """Show a command as text and hex, truncating long graphic payloads."""
    shown = payload[:limit]
    hidden = len(payload) - len(shown)
    text: list[str] = []
    for byte in shown:
        if byte == 0x1B:
            text.append("<ESC>")
        elif 32 <= byte < 127:
            text.append(chr(byte))
        else:
            text.append(f"<{byte:02x}>")
    hex_text = " ".join(f"{byte:02x}" for byte in shown)
    lines = [
        f"length: {len(payload)} bytes",
        "text:   " + "".join(text),
        "hex:    " + hex_text,
    ]
    if hidden:
        lines.append(f"... {hidden} more bytes not shown")
    if b"\x1b" in payload[3:-2]:
        lines.append("note:   payload contains an ESC byte after the opening ESC A")
    return "\n".join(lines)


def ipv4_digits(text: str, *, mask: bool = False) -> str:
    """Encode a dotted IPv4 address as the 12 digits W1/W2/W3 require."""
    parts = text.strip().split(".")
    if len(parts) != 4:
        raise SBPLError("expected an IPv4 address such as 192.168.1.50")
    numbers: list[int] = []
    for part in parts:
        if not re.fullmatch(r"\d{1,3}", part):
            raise SBPLError(f"invalid IPv4 octet {part!r}")
        number = int(part)
        if number > 255:
            raise SBPLError(f"IPv4 octet {number} is outside 0-255")
        numbers.append(number)
    if mask:
        bits = "".join(f"{number:08b}" for number in numbers)
        if "01" in bits:
            raise SBPLError(
                "subnet mask must be a contiguous mask such as 255.255.255.0"
            )
    return "".join(f"{number:03d}" for number in numbers)


def validate_host(host: str) -> str:
    """Accept a hostname or IPv4 address. There is no default host."""
    host = host.strip()
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,253}", host):
        raise SBPLError(
            "host must be a hostname or IPv4 address, with no scheme or port"
        )
    if host.startswith("-") or host.endswith("-") or ".." in host:
        raise SBPLError("host name is not valid")
    return host


def validate_port(port: int) -> int:
    if not 1 <= int(port) <= 65535:
        raise SBPLError("port must be from 1 to 65535")
    return int(port)
