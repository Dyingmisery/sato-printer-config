# SPDX-License-Identifier: GPL-3.0-or-later
"""Graphic, font-character, and memory-card commands listed for product L.

BMP files are parsed with the standard library. A color BMP is thresholded
to a black-and-white BMP before GM or GT, because those commands reject color.
There is no FD flash-logo command and no TrueType BJ download in the product-L
command list, so neither is sent.
"""

from __future__ import annotations

import re
import struct

from sato_config.sbpl import SBPLError, frame_parts

GM_MAX = 32768
STORE_MAX = 99999


def _slot(slot: int) -> bytes:
    if slot not in (0, 1, 2):
        raise SBPLError("memory slot must be 0 (internal), 1, or 2")
    return f"CC{slot}".encode("ascii")


def _storage_id(number: int, limit: int = 999) -> str:
    if not 1 <= number <= limit:
        raise SBPLError(f"storage id must be 1 to {limit}")
    return f"{number:03d}"


def _position(horizontal: int, vertical: int, model: dict[str, object]) -> list[bytes]:
    max_width = int(model["width"])
    max_length = int(model["length"])
    if not 0 <= horizontal <= max_width:
        raise SBPLError(f"horizontal position must be 0 to {max_width}")
    if not 0 <= vertical <= max_length:
        raise SBPLError(f"vertical position must be 0 to {max_length}")
    return [f"H{horizontal:04d}".encode("ascii"), f"V{vertical:04d}".encode("ascii")]


def _copies(copies: int) -> bytes:
    if not 1 <= copies <= 999999:
        raise SBPLError("copies must be 1 to 999999")
    return f"Q{copies}".encode("ascii")


def _size_field(size: int, limit: int) -> str:
    if not 1 <= size <= limit:
        raise SBPLError(f"file is {size} bytes; the documented limit here is {limit}")
    return f"{size:05d}"


class MonoImage:
    def __init__(self, width: int, height: int, rows: list[list[int]], converted: bool):
        self.width = width
        self.height = height
        self.rows = rows
        self.converted = converted


def parse_bmp(data: bytes) -> MonoImage:
    """Read an uncompressed BMP into top-down rows of 0 (white) and 1 (black)."""
    if len(data) < 54 or data[:2] != b"BM":
        raise SBPLError("file is not a BMP")
    pixel_offset = struct.unpack_from("<I", data, 10)[0]
    header_size = struct.unpack_from("<I", data, 14)[0]
    if header_size < 40:
        raise SBPLError("BMP header is not a BITMAPINFOHEADER")
    width, height = struct.unpack_from("<ii", data, 18)
    planes, bpp = struct.unpack_from("<HH", data, 26)
    compression = struct.unpack_from("<I", data, 30)[0]
    if planes != 1 or compression != 0:
        raise SBPLError("BMP must be uncompressed")
    top_down = height < 0
    height = abs(height)
    if width <= 0 or height <= 0 or width > 9999 or height > 9999:
        raise SBPLError("BMP dimensions are not usable")
    if bpp not in (1, 24):
        raise SBPLError("BMP must be 1-bit or 24-bit; other depths are not converted")
    if pixel_offset >= len(data):
        raise SBPLError("BMP pixel offset is outside the file")
    stride = ((width * bpp + 31) // 32) * 4
    needed = pixel_offset + stride * height
    if needed > len(data):
        raise SBPLError("BMP pixel data is truncated")
    rows: list[list[int]] = []
    if bpp == 1:
        palette = data[14 + header_size : 14 + header_size + 8]
        if len(palette) < 8:
            raise SBPLError("1-bit BMP is missing its palette")
        black_index = _black_palette_index(palette)
        for row_index in range(height):
            start = pixel_offset + row_index * stride
            row = []
            for column in range(width):
                bit = (data[start + column // 8] >> (7 - (column % 8))) & 1
                row.append(1 if bit == black_index else 0)
            rows.append(row)
    else:
        for row_index in range(height):
            start = pixel_offset + row_index * stride
            row = []
            for column in range(width):
                blue, green, red = data[start + column * 3 : start + column * 3 + 3]
                luminance = (red * 299 + green * 587 + blue * 114) // 1000
                row.append(1 if luminance < 128 else 0)
            rows.append(row)
    if not top_down:
        rows.reverse()
    return MonoImage(width, height, rows, converted=bpp != 1)


def _black_palette_index(palette: bytes) -> int:
    def luminance(offset: int) -> int:
        blue, green, red = palette[offset : offset + 3]
        return (red * 299 + green * 587 + blue * 114) // 1000

    return 0 if luminance(0) <= luminance(4) else 1


def pad_blocks(image: MonoImage) -> tuple[int, int, list[list[int]]]:
    """Pad to 8-dot blocks with white. Returns block counts and rows."""
    width_blocks = (image.width + 7) // 8
    height_blocks = (image.height + 7) // 8
    padded_width = width_blocks * 8
    padded_height = height_blocks * 8
    rows: list[list[int]] = []
    for row in image.rows:
        rows.append(row + [0] * (padded_width - image.width))
    while len(rows) < padded_height:
        rows.append([0] * padded_width)
    return width_blocks, height_blocks, rows


def rows_to_hex(rows: list[list[int]]) -> str:
    width = len(rows[0]) if rows else 0
    chars: list[str] = []
    for row in rows:
        for start in range(0, width, 8):
            value = 0
            for bit in row[start : start + 8]:
                value = (value << 1) | (1 if bit else 0)
            chars.append(f"{value:02X}")
    return "".join(chars)


def to_mono_bmp(image: MonoImage) -> bytes:
    """Write a 1-bit uncompressed BMP. Black is palette index 1."""
    width = image.width
    height = image.height
    rows = image.rows
    stride = ((width + 31) // 32) * 4
    header_size = 14 + 40 + 8
    pixels = bytearray()
    # BMP rows are bottom-up.
    for row in reversed(rows):
        packed = bytearray(stride)
        for column, bit in enumerate(row):
            if bit:
                packed[column // 8] |= 0x80 >> (column % 8)
        pixels.extend(packed)
    file_size = header_size + len(pixels)
    out = bytearray()
    out.extend(b"BM")
    out.extend(struct.pack("<IHHI", file_size, 0, 0, header_size))
    out.extend(struct.pack("<IiiHHIIiiII", 40, width, height, 1, 1, 0, len(pixels), 0, 0, 2, 2))
    # Index 0 is white and index 1 is black, so a set bit is a dark dot.
    out.extend(bytes((255, 255, 255, 0)))
    out.extend(bytes((0, 0, 0, 0)))
    out.extend(pixels)
    return bytes(out)


def _bmp_payload(data: bytes, limit: int) -> tuple[bytes, str]:
    image = parse_bmp(data)
    if image.converted:
        payload = to_mono_bmp(image)
        note = (
            "24-bit BMP was thresholded at luminance 128 into a 1-bit BMP, "
            "because GM/GT accept black-and-white files only."
        )
    else:
        payload = data
        note = "1-bit BMP sent unchanged."
    if not 1 <= len(payload) <= limit:
        raise SBPLError(f"BMP payload is {len(payload)} bytes; limit is {limit}")
    return payload, note


def _pcx_payload(data: bytes, limit: int) -> bytes:
    if not data or data[0] != 0x0A:
        raise SBPLError("PCX files start with byte 0x0A")
    if not 1 <= len(data) <= limit:
        raise SBPLError(f"PCX payload is {len(data)} bytes; limit is {limit}")
    return data


def print_bmp(data: bytes, horizontal: int, vertical: int, copies: int, model: dict) -> tuple[bytes, str]:
    payload, note = _bmp_payload(data, GM_MAX)
    body = b"GM" + _size_field(len(payload), GM_MAX).encode("ascii") + b"," + payload
    frame = frame_parts(_position(horizontal, vertical, model) + [body, _copies(copies)])
    return frame, note + " GM prints the image; it does not store it. Limit 32K."


def print_pcx(data: bytes, horizontal: int, vertical: int, copies: int, model: dict) -> tuple[bytes, str]:
    payload = _pcx_payload(data, GM_MAX)
    body = b"GP" + _size_field(len(payload), GM_MAX).encode("ascii") + b"," + payload
    frame = frame_parts(_position(horizontal, vertical, model) + [body, _copies(copies)])
    return frame, "GP prints the PCX; it does not store it. Limit 32K."


def store_bmp(data: bytes, storage_id: int, slot: int) -> tuple[bytes, str]:
    payload, note = _bmp_payload(data, STORE_MAX)
    ident = _storage_id(storage_id)
    body = (
        b"GT"
        + ident.encode("ascii")
        + b","
        + _size_field(len(payload), STORE_MAX).encode("ascii")
        + b","
        + payload
    )
    return frame_parts([_slot(slot), body]), (
        note
        + " GT stores a BMP in expanded memory. The example includes spaces and "
        "Q1; this sends CC and GT with no spaces and no Q, matching the format line "
        "and the 'no printer output' note. Page 5-18 says a color BMP causes an error."
    )


def store_pcx(data: bytes, storage_id: int, slot: int) -> tuple[bytes, str]:
    payload = _pcx_payload(data, STORE_MAX)
    ident = _storage_id(storage_id)
    body = (
        b"PI"
        + ident.encode("ascii")
        + b","
        + _size_field(len(payload), STORE_MAX).encode("ascii")
        + b","
        + payload
    )
    return (
        frame_parts([_slot(slot), body]),
        "PI stores a black-and-white PCX. Expanded memory is required. "
        "The braces in the format line are not sent.",
    )


def _hex_graphic(width_blocks: int, height_blocks: int, text: str, encoding: str) -> bytes:
    if not 1 <= width_blocks <= 999 or not 1 <= height_blocks <= 999:
        raise SBPLError("graphic block counts must be 1 to 999")
    cleaned = re.sub(r"\s+", "", text).upper()
    if encoding == "H":
        if not re.fullmatch(r"[0-9A-F]+", cleaned):
            raise SBPLError("hex graphic data must be hexadecimal")
        expect = width_blocks * height_blocks * 8 * 2
        if len(cleaned) != expect:
            raise SBPLError(
                f"hex data is {len(cleaned)} characters; {width_blocks} by "
                f"{height_blocks} blocks need {expect}"
            )
        return cleaned.encode("ascii")
    if encoding != "B":
        raise SBPLError("graphic format must be H or B")
    raw = bytes.fromhex(cleaned) if re.fullmatch(r"[0-9A-F]+", cleaned) else None
    if raw is None:
        raise SBPLError("binary graphic data must be given as hex digits")
    expect_bytes = width_blocks * height_blocks * 8
    if len(raw) != expect_bytes:
        raise SBPLError(
            f"binary graphic is {len(raw)} bytes; {width_blocks} by "
            f"{height_blocks} blocks need {expect_bytes}"
        )
    return raw


def store_sato(
    width_blocks: int,
    height_blocks: int,
    storage_id: int,
    text: str,
    encoding: str,
    slot: int,
) -> tuple[bytes, str]:
    ident = _storage_id(storage_id, 999)
    data = _hex_graphic(width_blocks, height_blocks, text, encoding)
    body = f"GI{encoding}{width_blocks:03d}{height_blocks:03d}{ident}".encode("ascii") + data
    return frame_parts([_slot(slot), body]), (
        "GI stores an 8x8-block graphic. The format line says storage numbers "
        "001-099; the quick reference and the capacity note say 001-999. "
        "Ids 1-999 are accepted. Each graphic must be its own frame."
    )


def print_sato(
    width_blocks: int,
    height_blocks: int,
    text: str,
    encoding: str,
    horizontal: int,
    vertical: int,
    copies: int,
    model: dict,
) -> tuple[bytes, str]:
    data = _hex_graphic(width_blocks, height_blocks, text, encoding)
    body = f"G{encoding}{width_blocks:03d}{height_blocks:03d}".encode("ascii") + data
    frame = frame_parts(_position(horizontal, vertical, model) + [body, _copies(copies)])
    return frame, "G prints a custom graphic in this job. It does not store it."


def bmp_to_sato_hex(data: bytes) -> tuple[int, int, str, str]:
    image = parse_bmp(data)
    width_blocks, height_blocks, rows = pad_blocks(image)
    note = "BMP padded with white to a multiple of 8 dots."
    if image.converted:
        note += " 24-bit pixels were thresholded at luminance 128."
    return width_blocks, height_blocks, rows_to_hex(rows), note


def recall(kind: str, storage_id: int, slot: int, horizontal: int, vertical: int, copies: int, model: dict) -> tuple[bytes, str]:
    command = {"sato": "GR", "bmp": "GC", "pcx": "PY"}.get(kind)
    if command is None:
        raise SBPLError("recall kind must be sato, bmp, or pcx")
    ident = _storage_id(storage_id)
    body = f"{command}{ident}".encode("ascii")
    frame = frame_parts(
        [_slot(slot)] + _position(horizontal, vertical, model) + [body, _copies(copies)]
    )
    return frame, f"{command} recalls storage {ident}. Expanded memory is required."


def delete_stored(kind: str, storage_id: int, slot: int) -> tuple[bytes, str]:
    key = kind.strip().upper()
    if key not in {"G", "P", "M", "F", "O", "R"}:
        raise SBPLError("delete kind must be G, P, M, F, O, or R")
    if key == "O":
        if not 0 <= storage_id <= 999:
            raise SBPLError("TrueType clear id must be 000 to 999")
    elif not 1 <= storage_id <= 999:
        raise SBPLError("storage id must be 001 to 999")
    body = f"*{key},{storage_id:03d}".encode("ascii")
    return frame_parts([_slot(slot), body]), (
        "Clear uses the command-page letters: G graphic, P PCX, M BMP, "
        "F format, O TrueType, R form overlay. The quick reference swaps M "
        "and R and its example is *0,09, which is not a listed letter. "
        "CC is sent in the same frame because the notes require it first."
    )


def format_card(name: str, slot: int) -> tuple[bytes, str]:
    if not re.fullmatch(r"[!-~]{1,8}", name) or "," in name:
        raise SBPLError("card name must be 1 to 8 printable characters and not a comma")
    body = b"FM" + name.encode("ascii")
    return frame_parts([_slot(slot), body]), (
        "FM initializes the card. The example is CC1 then FMSATO in one frame, "
        "even though the notes say FM cannot be combined with other commands. "
        "CC is the required prefix. This erases the card."
    )


def card_status(slot: int) -> tuple[bytes, str]:
    return frame_parts([_slot(slot), b"FP"]), (
        "FP prints the memory-card status. The notes say the label should be "
        "56 mm wide and 90 mm high, and FP cannot be combined with other "
        "commands. CC is included because the example and the notes require it."
    )


def store_character(size: int, address: str, text: str, slot: int) -> tuple[bytes, str]:
    if size not in (16, 24):
        raise SBPLError("character size must be 16 or 24")
    addr = address.strip().upper()
    if not re.fullmatch(r"[0-9A-F]{2}", addr):
        raise SBPLError("character address must be two hex digits")
    number = int(addr, 16)
    if not 0x21 <= number <= 0x9E:
        raise SBPLError("address must be in 21-7F (JIS) or 40-9E (Shift-JIS)")
    cleaned = re.sub(r"\s+", "", text).upper()
    expect = 64 if size == 16 else 144
    if not re.fullmatch(r"[0-9A-F]+", cleaned) or len(cleaned) != expect:
        raise SBPLError(f"{size}x{size} character data must be {expect} hex characters")
    which = "1" if size == 16 else "2"
    body = f"T{which}H{addr}{cleaned}".encode("ascii")
    return frame_parts([_slot(slot), body]), (
        f"T{which} registers a {size}x{size} character at {addr}. "
        "The card slot is sent first, as the notes require. "
        "Existing data at that address can be overwritten."
    )


def recall_character(
    size: int,
    address: str,
    slot: int,
    horizontal: int,
    vertical: int,
    copies: int,
    model: dict,
) -> tuple[bytes, str]:
    if size not in (16, 24):
        raise SBPLError("character size must be 16 or 24")
    addr = address.strip().upper()
    if not re.fullmatch(r"[0-9A-F]{2}", addr) or not 0x21 <= int(addr, 16) <= 0x9E:
        raise SBPLError("character address must be two hex digits from 21 to 9E")
    which = "1" if size == 16 else "2"
    body = f"K{which}H90{addr}".encode("ascii")
    frame = frame_parts(
        [_slot(slot)] + _position(horizontal, vertical, model) + [body, _copies(copies)]
    )
    return frame, (
        f"Recall uses K{which}H90{addr}, the horizontal hex form from the "
        "example K1H9021. The example captions on page 4-43 swap 16x16 and "
        "24x24 relative to the T1 and T2 headings, so T1 is paired with K1 "
        "and T2 with K2."
    )
