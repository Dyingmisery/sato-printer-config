# SPDX-License-Identifier: GPL-3.0-or-later
"""Bi-Com status requests from PN 9001096E Unit 6.

These are queries. None of them change a setting. Unit 6 says Bi-Com 5 only
works in Multi-Job Buffer mode, and a print-job ACK/NAK is documented for the
RS-232 interface. A printer whose protocol codes are Standard may stay silent
on port 9100. Callers treat an empty read as "no response", not as a failure
of the send and not as a change of settings.
"""

from __future__ import annotations

import re

from sato_config.sbpl import ENQ, ETX, SBPLError, SOH, STX

# Printer-status (MG) enumerations, 1-based byte numbers from pages 6-4 to 6-6.
_SPEED = {
    0x00: "2 ips",
    0x01: "3 ips",
    0x02: "4 ips",
    0x03: "5 ips",
    0x04: "6 ips",
    0x05: "7 ips",
    0x06: "8 ips",
    0x07: "9 ips",
    0x08: "10 ips",
    0x09: "12 ips",
}
_JOB_STATUS = {
    "0": "online, no errors",
    "1": "online, ribbon near end",
    "2": "online, buffer near full",
    "3": "online, ribbon near end and buffer near full",
    "4": "online, print stop (without error)",
    "A": "online, waiting for data, no errors",
    "B": "online, waiting for data, ribbon near end",
    "C": "online, waiting for data, buffer near full",
    "D": "online, waiting for data, ribbon near end and buffer near full",
    "E": "online, waiting for data, print stop (without error)",
    "G": "online, printing, no errors",
    "H": "online, printing, ribbon near end",
    "I": "online, printing, buffer near full",
    "J": "online, printing, ribbon near end and buffer near full",
    "K": "online, printing, print stop (without error)",
    "M": "online, waiting to dispense, no errors",
    "N": "online, waiting to dispense, ribbon near end",
    "O": "online, waiting to dispense, buffer near full",
    "P": "online, waiting to dispense, ribbon near end and buffer near full",
    "Q": "online, waiting to dispense, print stop (without error)",
    "S": "online, compiling, no errors",
    "T": "online, compiling, ribbon near end",
    "U": "online, compiling, buffer near full",
    "V": "online, compiling, ribbon near end and buffer near full",
    "W": "online, compiling, print stop (without error)",
    "b": "offline, head open",
    "c": "offline, paper end",
    "d": "offline, ribbon end",
    "e": "offline, media error",
    "f": "offline, sensor error",
    "g": "offline, head error",
    "j": "offline, cutter error",
    "k": "offline, other error",
}


NO_RESPONSE = (
    "No response before the timeout. Unit 6 says Bi-Com 5 status only works "
    "in Multi-Job Buffer mode. A printer that reports Standard protocol codes "
    "may not answer ENQ or SOH queries on port 9100. The request was sent and "
    "nothing came back. No setting was changed."
)


QUERY_HELP: dict[str, str] = {
    "enq": "Single ENQ byte (05 hex). Get printer status.",
    "job": "STX SOH ENQ + 5-digit item + ETX. Job status request.",
    "printer": "STX SOH MG ETX. Printer status. Byte 30 reports the buzzer; it cannot be changed.",
    "counters": "STX SOH ME ETX. Life and head counters.",
    "sensor-level": "STX SOH SG ETX. Sensor levels. This does not calibrate.",
    "head": "STX SOH HC ETX. Print-head electrical status.",
    "version": "STX SOH SB ETX. Firmware version text. This does not update it.",
    "memory": "STX SOH EB ETX. User-memory allocation.",
    "forms": "STX SOH FO ETX. Form-overlay registration.",
    "fonts": "STX SOH FG ETX. Stored font or graphic record.",
    "link": "STX SOH IG ETX. Interface type. This is not the ESC IG sensor command.",
    "serial-link": "STX SOH H2 ETX. Serial interface parameters.",
}


def query_bytes(name: str, item: str = "00000") -> bytes:
    if name not in QUERY_HELP:
        known = ", ".join(QUERY_HELP)
        raise SBPLError(f"unknown query {name!r}; expected one of: {known}")
    if name == "enq":
        return ENQ
    if name == "job":
        if not re.fullmatch(r"(?:\d{5}|\*{5})", item):
            raise SBPLError("job item must be five digits or *****")
        return STX + SOH + ENQ + item.encode("ascii") + ETX
    code = {
        "printer": b"MG",
        "counters": b"ME",
        "sensor-level": b"SG",
        "head": b"HC",
        "version": b"SB",
        "memory": b"EB",
        "forms": b"FO",
        "fonts": b"FG",
        "link": b"IG",
        "serial-link": b"H2",
    }[name]
    return STX + SOH + code + ETX


def _hex(data: bytes) -> str:
    return " ".join(f"{byte:02x}" for byte in data)


def _strip(data: bytes) -> bytes:
    if data.startswith(STX) and data.endswith(ETX) and len(data) >= 2:
        return data[1:-1]
    return data


def _job_status_name(text: str) -> str:
    return _JOB_STATUS.get(text, "not listed in the Unit 6 status table")


def explain(name: str, data: bytes) -> str:
    """Decode a reply, or explain a timeout with no bytes."""
    if not data:
        return NO_RESPONSE
    return decode(name, data)


def decode(name: str, data: bytes) -> str:
    """Describe a response. Unrecognized lengths are shown as raw hex."""
    if not data:
        return "no response"
    lines = [f"raw: {_hex(data)} ({len(data)} bytes)"]
    if name == "enq":
        lines.extend(_decode_enq(data))
    elif name == "job":
        lines.extend(_decode_enq(data))
    elif name == "printer":
        lines.extend(_decode_printer(data))
    elif name == "counters":
        lines.extend(_decode_counters(data))
    elif name == "sensor-level":
        lines.extend(_decode_sensor(data))
    elif name == "head":
        lines.extend(_decode_head(data))
    elif name == "version":
        lines.extend(_decode_version(data))
    elif name == "memory":
        lines.extend(_decode_memory(data))
    elif name == "forms":
        lines.extend(_decode_forms(data))
    elif name == "fonts":
        lines.extend(_decode_fonts(data))
    elif name == "link":
        lines.extend(_decode_link(data))
    elif name == "serial-link":
        lines.extend(_decode_h2(data))
    return "\n".join(lines)


def _decode_enq(data: bytes) -> list[str]:
    # Page 6-3 prose: STX + 2 ID + 1 status + 6 remaining + 16 job name + ETX.
    # The byte table on the same page is a different 22-byte layout.
    if len(data) == 27 and data[0:1] == STX and data[-1:] == ETX:
        body = data[1:-1]
        status = chr(body[2]) if 32 <= body[2] < 127 else f"{body[2]:02x}"
        return [
            "layout: 27-byte enquire response (page 6-3 prose)",
            f"id: {body[0:2].decode('ascii', 'replace')}",
            f"status: {status} ({_job_status_name(status)})",
            f"labels remaining: {body[3:9].decode('ascii', 'replace')}",
            f"job name: {body[9:25].decode('ascii', 'replace')}",
        ]
    if len(data) == 22 and data[0:1] == STX and data[-1:] == ETX:
        body = data[1:-1]
        status = body[5:7].decode("ascii", "replace")
        return [
            "layout: 22-byte enquire table (page 6-3)",
            f"item: {body[0:5].decode('ascii', 'replace')}",
            f"item status: {status} ({_job_status_name(status[:1])})",
            f"item in process: {body[7:12].decode('ascii', 'replace')}",
            f"status in process: {body[12:14].decode('ascii', 'replace')}",
            f"issues in process: {body[14:20].decode('ascii', 'replace')}",
        ]
    return [
        "length matches neither documented enquire layout "
        "(27-byte prose or 22-byte table)"
    ]


def _byte(body: bytes, number: int) -> int | None:
    index = number - 1
    if 0 <= index < len(body):
        return body[index]
    return None


def _decode_printer(data: bytes) -> list[str]:
    body = _strip(data)
    lines = ["layout: SOH MG printer status (pages 6-4 to 6-6)"]
    if len(body) < 30:
        lines.append(
            f"payload is {len(body)} bytes; the table describes 30 bytes. "
            "Fields past the end are omitted."
        )

    def one(number: int, label: str, mapping: dict[int, str]) -> None:
        value = _byte(body, number)
        if value is None:
            return
        lines.append(f"byte {number} {label}: {value:02x} ({mapping.get(value, 'not listed')})")

    one(1, "printer type", {0x00: "thermal transfer", 0x01: "direct thermal"})
    one(2, "resolution", {0x00: "203 dpi", 0x01: "305 dpi"})
    one(3, "print speed", _SPEED)
    one(
        4,
        "mode",
        {
            0x00: "not supported",
            0x01: "not supported",
            0x02: "not supported",
            0x03: "label dispense",
            0x04: "reserved",
        },
    )
    one(
        6,
        "dispense position",
        {0x00: "at print head", 0x01: "at dispense position"},
    )
    one(
        9,
        "print density",
        {0x00: "level 1", 0x01: "level 2", 0x02: "level 3", 0x03: "level 4", 0x04: "level 5"},
    )
    one(
        10,
        "sensor type",
        {0x00: "reflective (eye-mark)", 0x01: "gap (see-thru)", 0x02: "none"},
    )
    one(11, "zero slash", {0x00: "disabled", 0x01: "enabled"})
    one(14, "online feed", {0x00: "disabled", 0x01: "enabled"})
    one(15, "pitch", {0x00: "fixed", 0x01: "proportional"})
    if len(body) >= 23:
        lines.append(
            "bytes 20-23 offsets: "
            f"{_hex(body[19:23])} (raw; signed 16-bit reading is not exact "
            "against the printed FC19/-792 note)"
        )
    one(28, "compatibility", {0x00: "enabled", 0x01: "disabled"})
    one(30, "buzzer", {0x00: "enabled", 0x01: "disabled"})
    lines.append(
        "Byte 30 reports the buzzer (00 enabled, 01 disabled). "
        "PN 9001096E has no command that sets it. "
        "<ESC>IU and <ESC>CL are not buzzer commands: IU is not in the manual, "
        "and CL is CR/LF deletion and is not listed for product L. "
        "Change the buzzer with SATO's Windows All-In-One Tool."
    )
    return lines


def _decode_counters(data: bytes) -> list[str]:
    body = _strip(data)
    labels = [
        (0, 8, "life counter"),
        (8, 12, "current head counter"),
        (12, 16, "previous head counter"),
        (16, 20, "third head counter"),
    ]
    lines = ["layout: SOH ME counters (page 6-6)"]
    for start, end, label in labels:
        if len(body) >= end:
            lines.append(f"{label}: {_hex(body[start:end])}")
    if len(body) < 20:
        lines.append("response is shorter than the 24-byte table")
    return lines


def _decode_sensor(data: bytes) -> list[str]:
    body = _strip(data)
    lines = ["layout: SOH SG sensor status (page 6-6)"]
    names = [
        (1, "reflective sensor level"),
        (2, "transmissive sensor level"),
        (3, "paper"),
        (4, "head"),
    ]
    paper = {0x00: "out of paper", 0x01: "paper present"}
    head = {0x00: "head open", 0x01: "head closed"}
    for number, label in names:
        value = _byte(body, number)
        if value is None:
            continue
        if number == 3:
            lines.append(f"{label}: {value:02x} ({paper.get(value, 'not listed')})")
        elif number == 4:
            lines.append(f"{label}: {value:02x} ({head.get(value, 'not listed')})")
        else:
            lines.append(f"{label}: {value:02x} (hex level, scale not given)")
    lines.append("This is a reading. The manual has no SBPL command that sets the slice level.")
    return lines


def _decode_head(data: bytes) -> list[str]:
    body = _strip(data)
    lines = ["layout: SOH HC head status (page 6-6)"]
    value = _byte(body, 1)
    if value is not None:
        meaning = {0x00: "print head OK", 0x01: "electrical fault"}.get(value, "not listed")
        lines.append(f"head: {value:02x} ({meaning})")
    return lines


def _decode_version(data: bytes) -> list[str]:
    body = _strip(data)
    text = body[:50].decode("ascii", "replace").rstrip("\x00 ").strip()
    return ["layout: SOH SB firmware version (page 6-6)", f"version: {text or '(empty)'}"]


def _decode_memory(data: bytes) -> list[str]:
    body = _strip(data)
    labels = [
        "free font",
        "total font",
        "free form overlay",
        "total form overlay",
        "free graphic",
        "total graphic",
    ]
    lines = ["layout: SOH EB memory status (page 6-7)"]
    for index, label in enumerate(labels):
        start = index * 4
        if len(body) >= start + 4:
            lines.append(f"{label}: {_hex(body[start:start + 4])}")
    if len(body) < 24:
        lines.append("response is shorter than the 24-byte table")
    return lines


def _decode_forms(data: bytes) -> list[str]:
    body = _strip(data)
    lines = ["layout: SOH FO form overlay status (page 6-8)"]
    if len(body) >= 2:
        lines.append(f"registration: {body[0:2].decode('ascii', 'replace')}")
    if len(body) >= 3:
        lines.append(f"name: {body[2:18].decode('ascii', 'replace').rstrip()}")
    return lines


def _decode_fonts(data: bytes) -> list[str]:
    body = _strip(data)
    lines = ["layout: SOH FG font configuration (page 6-8)"]
    if len(body) >= 2:
        lines.append(f"id: {body[0:2].decode('ascii', 'replace')}")
    if len(body) >= 4:
        lines.append(f"font/graphic flag: {_hex(body[2:4])}")
    if len(body) >= 36:
        lines.append(f"name: {body[4:36].decode('ascii', 'replace').rstrip()}")
    if len(body) < 36:
        lines.append("response is shorter than the font record; remaining fields omitted")
    return lines


def _decode_link(data: bytes) -> list[str]:
    body = _strip(data)
    mapping = {
        0x30: "IEEE1284 parallel",
        0x31: "RS-232 serial",
        0x32: "LAN",
        0x33: "USB",
        0x00: "IEEE1284 parallel",
        0x01: "RS-232 serial",
        0x02: "LAN",
        0x03: "USB",
    }
    lines = ["layout: SOH IG interface status (page 6-8)"]
    value = _byte(body, 1)
    if value is not None:
        lines.append(f"interface: {value:02x} ({mapping.get(value, 'not listed')})")
    lines.append("ASCII 0-3 and binary 0-3 are both shown because the page prints bare digits.")
    return lines


def _decode_h2(data: bytes) -> list[str]:
    body = _strip(data)
    baud = {0: "9600", 1: "19200", 2: "38400", 3: "57600"}
    parity = {0: "none", 1: "odd", 2: "even"}
    stop = {0: "1", 1: "2"}
    comm = {
        0: "single-item buffer, ready/busy",
        1: "multi-item buffer, ready/busy",
        2: "XON/XOFF",
        3: "Status4 bi-com",
        4: "Status3 bi-com",
    }
    lines = ["layout: SOH H2 interface settings (page 6-9)"]
    fields = ((1, "baud", baud), (2, "parity", parity), (3, "stop bits", stop), (4, "communication", comm))
    for number, label, mapping in fields:
        value = _byte(body, number)
        if value is None:
            continue
        # The page prints 0, 1, 2 rather than hex, so accept ASCII digits too.
        key = value - 0x30 if 0x30 <= value <= 0x39 else value
        lines.append(f"{label}: {value:02x} ({mapping.get(key, 'not listed')})")
    return lines
