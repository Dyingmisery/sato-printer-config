# SPDX-License-Identifier: GPL-3.0-or-later
"""Product-L configuration commands from PN 9001096E.

Product L is the CG408/CG412. Ranges that the programming reference leaves
as "see the product manual" use the CG4 Series Operator Manual, and the
error text says so. Commands the programming reference does not list for
product L are not built here.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from sato_config.sbpl import SBPLError, frame, ipv4_digits

MODELS = {
    "cg408": {"length": 2400, "width": 832, "label": "CG408"},
    "cg412": {"length": 3600, "width": 1248, "label": "CG412"},
}
BASE_LIMIT = 792

# PN 9001096E assigns product letter L to "CG408/412" only.
# The CG4 Series Operator Manual names the four models in that group.
PRODUCT_L = (
    ("CG412DT", "tested over LAN"),
    ("CG412TT", "same command set, untested"),
    ("CG408DT", "same command set, untested"),
    ("CG408TT", "same command set, untested"),
)

# Other families in the programming-reference printer table. Not implemented.
OTHER_PRODUCTS = (
    ("A", "CL408/412e"),
    ("B", "CL608/612e"),
    ("C", "M8400RVe"),
    ("D", "M5900RVe"),
    ("E", "M8459/60/85/90Se"),
    ("F", "CT400/410, D508/D512"),
    ("G", "M84Pro"),
    ("H", "M10e"),
    ("I", "XL400/410e"),
    ("J", "LM408/412e"),
    ("K", "CG208/212"),
    ("M", "TG308/312"),
)


def supported_models_text() -> str:
    """Text for --help and `list`. Names are the manuals' names."""
    lines = ["Supported printers, product L in PN 9001096E (CG408/412):"]
    for name, status in PRODUCT_L:
        lines.append(f"  {name:<10} {status}")
    lines.append("  --model cg412 is CG412DT and CG412TT (the default).")
    lines.append("  --model cg408 is CG408DT and CG408TT.")
    lines.append("Not supported yet. These are the other families in that printer table:")
    for letter, name in OTHER_PRODUCTS:
        lines.append(f"  ({letter})  {name}")
    return "\n".join(lines)

NETWORK_WARNING = (
    "A wrong value can make the printer unreachable until a Factory Clear / "
    "All Clear. The CG4 operator manual says LAN configuration is initialized "
    "through All Clear of Factory Clear mode, and it refers that procedure to "
    "authorized SATO servicing personnel. This program cannot undo a bad "
    "address remotely."
)
INTERFACE_WARNING = (
    "Changing the active interface can disconnect the LAN session. Recovery "
    "may require the front-panel interface selection or a Factory Clear / "
    "All Clear."
)
PROTOCOL_WARNING = (
    "LD replaces the protocol characters, including ESC. A character the host "
    "cannot type leaves the printer unable to accept later commands. The "
    "manual says a wrong count or a value outside the hexadecimal range makes "
    "the printer ignore the command, but a successful download is kept."
)
ERASE_WARNING = (
    "This erases data stored in the selected memory area. The manual says a "
    "card format destroys previously written data."
)


@dataclass(frozen=True)
class Built:
    name: str
    frames: list[bytes]
    effect: str
    danger: str
    detail: str


@dataclass(frozen=True)
class Spec:
    name: str
    title: str
    category: str
    syntax: str
    manual: str
    effect: str
    danger: str
    help: str
    needs_value: bool
    build: object


def _ascii(text: str) -> bytes:
    try:
        return text.encode("ascii")
    except UnicodeError as exc:
        raise SBPLError("command values must be ASCII") from exc


def _choice(value: str, mapping: dict[str, str], label: str) -> str:
    key = value.strip().lower()
    if key not in mapping:
        options = ", ".join(sorted(set(mapping)))
        raise SBPLError(f"{label}: expected one of: {options}")
    return mapping[key]


def _model(name: str) -> dict[str, object]:
    key = name.strip().lower()
    if key not in MODELS:
        raise SBPLError("model must be cg408 or cg412")
    return MODELS[key]


def _one(name: str, body: str, effect: str, danger: str, detail: str) -> Built:
    return Built(name, [frame(_ascii(body))], effect, danger, detail)


def build_ip(value: str, _model_name: str) -> Built:
    digits = ipv4_digits(value)
    return _one(
        "ip",
        "W1" + digits,
        "cycle",
        "network",
        "W1 is 12 digits. 192.168.1.50 is sent as 192168001050. "
        "Default in the manual is 000000000000. Takes effect after reboot. "
        "Cannot be combined with another command.",
    )


def build_subnet(value: str, _model_name: str) -> Built:
    digits = ipv4_digits(value, mask=True)
    return _one(
        "subnet",
        "W2" + digits,
        "cycle",
        "network",
        "W2 is 12 digits. 255.255.255.0 is sent as 255255255000. "
        "The W2 notes say 'Default gateway: 000000000000', which repeats the "
        "W3 sentence. Takes effect after reboot.",
    )


def build_gateway(value: str, _model_name: str) -> Built:
    digits = ipv4_digits(value)
    return _one(
        "gateway",
        "W3" + digits,
        "cycle",
        "network",
        "W3 is 12 digits. 192.168.1.1 is sent as 192168001001. "
        "0.0.0.0 is the documented default. Takes effect after reboot.",
    )


def build_dhcp(value: str, _model_name: str) -> Built:
    digit = _choice(
        value,
        {"0": "0", "manual": "0", "off": "0", "static": "0", "1": "1", "dhcp": "1", "on": "1"},
        "dhcp",
    )
    meaning = "DHCP" if digit == "1" else "manual"
    return _one(
        "dhcp",
        "WI" + digit,
        "cycle",
        "network",
        f"WI{digit} selects {meaning}. The command is the letters W and I, not W1. "
        "Default in the manual is 1 (DHCP). Takes effect after reboot.",
    )


def build_rarp(value: str, _model_name: str) -> Built:
    digit = _choice(
        value,
        {"0": "0", "off": "0", "disabled": "0", "1": "1", "on": "1", "enabled": "1"},
        "rarp",
    )
    return _one(
        "rarp",
        "WM" + digit,
        "cycle",
        "network",
        "WM0 disables RARP and WM1 enables it. The notes say the default is "
        "'IP Address: 1 (RARP Enabled)'. Takes effect after reboot.",
    )


def build_lan(value: str, _model_name: str) -> Built:
    digit = _choice(
        value,
        {
            "0": "0",
            "cyclic": "0",
            "status4-cyclic": "0",
            "1": "1",
            "enq": "1",
            "status4-enq": "1",
            "2": "2",
            "status3": "2",
        },
        "lan",
    )
    meanings = {
        "0": "2-port, unsolicited (driver protocol)",
        "1": "2-port, solicited by ENQ (driver protocol)",
        "2": "1-port, solicited by ENQ (STATUS3)",
    }
    return _one(
        "lan",
        "I3" + digit,
        "unknown",
        "network",
        f"I3{digit} is {meanings[digit]}. The I3 page has no note about reboot "
        "or combining commands. A mode the host does not speak can make the "
        "printer stop answering on this port.",
    )


def build_speed(value: str, _model_name: str) -> Built:
    if not re.fullmatch(r"[234]", value.strip()):
        raise SBPLError(
            "speed must be 2, 3, or 4. The CG4 operator manual lists "
            "50-100 mm/s (about 2-4 ips). The programming-reference example "
            "CS6 is outside that range."
        )
    return _one(
        "speed",
        "CS" + value.strip(),
        "kept",
        "",
        "CS sets inches per second. The manual says the value is stored and "
        "is not affected by cycling power. It also says to send CS in its own "
        "data stream.",
    )


def build_darkness(value: str, _model_name: str) -> Built:
    match = re.fullmatch(r"([1-5])A?", value.strip().upper())
    if not match:
        raise SBPLError(
            "darkness must be 1 to 5. A trailing A, as on the factory test "
            "print (1A-5A), is accepted and is not sent."
        )
    return _one(
        "darkness",
        "#E" + match.group(1),
        "kept",
        "",
        "The programming reference example is #E2 and does not give a CG4 "
        "range. The operator manual lists darkness levels 1 to 5. The setting "
        "is stored. The darkness page's note about print speed is copied from "
        "the speed command.",
    )


def build_print_mode(value: str, _model_name: str) -> Built:
    digit = _choice(
        value,
        {
            "0": "0",
            "continuous": "0",
            "1": "1",
            "tear": "1",
            "tear-off": "1",
            "tearoff": "1",
            "2": "2",
            "cut-after": "2",
            "3": "3",
            "cut-before": "3",
            "4": "4",
            "cut-none": "4",
            "cut-no-backfeed": "4",
            "7": "7",
            "dispense-after": "7",
            "dispense-head": "7",
            "8": "8",
            "dispense-before": "8",
            "dispense": "8",
        },
        "print-mode",
    )
    return _one(
        "print-mode",
        "PM" + digit,
        "lost",
        "",
        "Page 4-112 lists 0 continuous, 1 tear-off, 7 dispense after print, "
        "and 8 dispense before print. The quick reference also lists 2 cut "
        "after, 3 cut before, and 4 cut with no backfeed. The value is lost "
        "at power cycle; the page says EEPROM storage is the PC command.",
    )


def build_print_method(value: str, _model_name: str) -> Built:
    digit = _choice(
        value,
        {
            "0": "0",
            "transfer": "0",
            "thermal-transfer": "0",
            "1": "1",
            "direct": "1",
            "direct-thermal": "1",
        },
        "print-method",
    )
    return _one(
        "print-method",
        "PH" + digit,
        "lost",
        "",
        "PH0 is thermal transfer and PH1 is direct thermal. A DT model has no "
        "ribbon. The value is lost at power cycle.",
    )


def build_ribbon(value: str, _model_name: str) -> Built:
    digit = _choice(
        value,
        {"0": "0", "direct": "0", "off": "0", "1": "1", "transfer": "1", "on": "1"},
        "ribbon",
    )
    return _one(
        "ribbon",
        "CP" + digit,
        "unknown",
        "",
        "CP0 is direct thermal and CP1 is thermal transfer. The page does not "
        "say when it takes effect. Product L only.",
    )


def build_media(value: str, model_name: str) -> Built:
    match = re.fullmatch(r"(\d{1,4})[xX,](\d{1,4})", value.strip())
    if not match:
        raise SBPLError("media must be length x width in dots, such as 800x640")
    length = int(match.group(1))
    width = int(match.group(2))
    limits = _model(model_name)
    max_length = int(limits["length"])
    max_width = int(limits["width"])
    if not 0 <= length <= max_length:
        raise SBPLError(
            f"label length {length} is outside 0-{max_length} dots for {limits['label']}"
        )
    if not 0 <= width <= max_width:
        raise SBPLError(
            f"label width {width} is outside 0-{max_width} dots for {limits['label']}"
        )
    return _one(
        "media",
        f"A1{length:04d}{width:04d}",
        "unknown",
        "",
        "A1 is height/pitch then width, eight digits. The example A108000640 "
        "is 800 dots long and 640 dots wide. The command page swaps the Hmax "
        "and Vmax labels; the example and the quick reference agree with "
        "length then width. CG4 limits come from the operator manual.",
    )


def build_sensor(value: str, _model_name: str) -> Built:
    digit = _choice(
        value,
        {
            "0": "0",
            "reflective": "0",
            "eye": "0",
            "eye-mark": "0",
            "eyemark": "0",
            "1": "1",
            "gap": "1",
            "transmissive": "1",
            "see-thru": "1",
            "seethru": "1",
            "2": "2",
            "off": "2",
            "none": "2",
            "unused": "2",
        },
        "sensor",
    )
    meanings = {
        "0": "reflective (eye-mark)",
        "1": "gap / transmissive",
        "2": "sensor not used",
    }
    return _one(
        "sensor",
        "IG" + digit,
        "lost",
        "",
        f"IG{digit} is {meanings[digit]}. The quick reference says 'transmissive "
        "(see-thru)' where the command page says 'gap (transmissive)'. The "
        "value is lost at power cycle. CI is a different numbering.",
    )


def build_sensor_select(value: str, _model_name: str) -> Built:
    digit = _choice(
        value,
        {
            "0": "0",
            "off": "0",
            "none": "0",
            "unused": "0",
            "1": "1",
            "imark": "1",
            "i-mark": "1",
            "cx": "1",
            "2": "2",
            "transmissive": "2",
        },
        "sensor-select",
    )
    meanings = {
        "0": "sensor not used",
        "1": "I-mark (CX-compatible)",
        "2": "transmissive",
    }
    return _one(
        "sensor-select",
        "CI" + digit,
        "unknown",
        "",
        f"CI{digit} is {meanings[digit]}. Default on the page is 2. The "
        "function sentence says it adjusts darkness; the parameter list is a "
        "sensor type. 'gap' is not accepted here because IG uses that word "
        "for a different code. Product L only. The page does not say whether "
        "a power cycle keeps it.",
    )


def build_base(value: str, _model_name: str) -> Built:
    match = re.fullmatch(r"H(-?)(\d{1,4})V(-?)(\d{1,4})", value.strip().upper())
    if not match:
        raise SBPLError("base must look like H0300V0075 or H-0100V-0020")
    h_sign, h_digits, v_sign, v_digits = match.groups()
    horizontal = int(h_digits)
    vertical = int(v_digits)
    if horizontal > BASE_LIMIT or vertical > BASE_LIMIT:
        raise SBPLError(
            f"base reference offsets must be within +/-{BASE_LIMIT} dots "
            "(CG4 operator manual)"
        )
    h_text = ("-" if h_sign and horizontal else "") + f"{horizontal:04d}"
    v_text = ("-" if v_sign and vertical else "") + f"{vertical:04d}"
    return _one(
        "base",
        f"A3H{h_text}V{v_text}",
        "kept",
        "",
        "The example is A3H0300V0075. The format line writes H-aaaa-Vbbbb; "
        "the minus is described for the horizontal field, and a minus is also "
        "accepted before V because the operator manual lists both offsets as "
        "+/-792. The value stays until another A3 or the operator panel.",
    )


def build_offset(value: str, _model_name: str) -> Built:
    match = re.fullmatch(r"([0-3])([+-])(\d{1,2})", value.strip())
    if not match:
        raise SBPLError("offset must look like 3+08 (motion, sign, 0-99 dots)")
    motion, sign, distance_text = match.groups()
    distance = int(distance_text)
    if distance > 99:
        raise SBPLError("offset distance must be 00 to 99 dots")
    motions = {
        "0": "cutter",
        "1": "dispenser",
        "2": "tear-off",
        "3": "continuous",
    }
    return _one(
        "offset",
        f"PO{motion}{sign}{distance:02d}",
        "unknown",
        "",
        f"PO{motion}{sign}{distance:02d} is the {motions[motion]} stop offset. "
        "The command page says 'only applicable to the CT400/410', while the "
        "contents list product L and the CG4 operator manual lists these four "
        "offsets. The page does not say the value is stored.",
    )


def build_tear_offset(value: str, _model_name: str) -> Built:
    match = re.fullmatch(r"([+-])(\d{1,2})", value.strip())
    if not match:
        raise SBPLError("tear-offset must look like +19 or -05")
    sign, distance_text = match.groups()
    distance = int(distance_text)
    limit = 98 if sign == "+" else 5
    if distance > limit:
        raise SBPLError("tear-offset range is -5 mm to +98 mm")
    return _one(
        "tear-offset",
        f"CB{sign}{distance:02d}",
        "cycle",
        "",
        "CB sets the tear-off position in millimetres. The notes show that "
        "CB-02 after CB+06 leaves -2 mm, so this replaces the value. It "
        "takes effect after the printer is powered off. Product L only. "
        "This is not the dot offset command PO.",
    )


def build_end_position(_value: str | None, _model_name: str) -> Built:
    return _one(
        "end-position",
        "EP",
        "unknown",
        "",
        "EP changes the stop position when the sensor is disabled, and the "
        "page says to use it together with A1. This sends EP alone, which is "
        "the example. Set the sensor and the label size separately.",
    )


def build_pitch(value: str, _model_name: str) -> Built:
    if not re.fullmatch(r"\d{1,2}", value.strip()):
        raise SBPLError("pitch must be 0 to 99 dots")
    number = int(value.strip())
    if number > 99:
        raise SBPLError("pitch must be 0 to 99 dots")
    return _one(
        "pitch",
        f"P{number:02d}",
        "job",
        "",
        "P is the character pitch in dots, not the label length. The notes "
        "say it reverts unless it is sent before each font command. Label "
        "length is the media command.",
    )


def build_spacing(value: str, _model_name: str) -> Built:
    kind = _choice(value, {"fixed": "PR", "proportional": "PS", "pr": "PR", "ps": "PS"}, "spacing")
    return _one(
        "spacing",
        kind,
        "job",
        "",
        "PR returns to fixed spacing and PS selects proportional spacing. "
        "The proportional command's note says it works with the X fonts. "
        "This is the character-pitch mode, not the label pitch.",
    )


def build_rotate(value: str, _model_name: str) -> Built:
    digit = _choice(
        value,
        {"0": "0", "1": "1", "90": "1", "2": "2", "180": "2", "3": "3", "270": "3"},
        "rotate",
    )
    return _one(
        "rotate",
        "%" + digit,
        "job",
        "",
        "%0 normal, %1 90 degrees counter-clockwise, %2 180, %3 270 "
        "counter-clockwise. This is a print-direction command.",
    )


def build_tear_wait(value: str, _model_name: str) -> Built:
    if not re.fullmatch(r"\d{1,3}", value.strip()):
        raise SBPLError("tear-wait must be 5 to 200 (unit 100 ms)")
    number = int(value.strip())
    if not 5 <= number <= 200:
        raise SBPLError("tear-wait must be 5 to 200 (unit 100 ms)")
    return _one(
        "tear-wait",
        f"TW{number:03d}",
        "soon",
        "",
        "TW is the tear-off wait in units of 100 ms. TW015 is 1.5 seconds. "
        "The page says it takes effect when received and is kept after power off.",
    )


def build_cut_interval(value: str, _model_name: str) -> Built:
    if not re.fullmatch(r"\d{1,4}", value.strip()):
        raise SBPLError("cut-interval must be 0 to 9999 labels")
    number = int(value.strip())
    return _one(
        "cut-interval",
        f"CT{number}",
        "unknown",
        "",
        "CT is the number of labels between cuts. The example is CT2, so the "
        "number is not padded to four digits. 0 cuts nothing. Valid only with "
        "a cutter. The job-level ~ and ~A commands are not sent by this setting.",
    )


def build_expand(_value: str | None, _model_name: str) -> Built:
    return _one(
        "expand",
        "EX0",
        "lost",
        "",
        "EX0 sets the print length to the maximum until the printer is "
        "powered again. The page says AR resets it, but AR is not listed for "
        "product L, so this tool does not send AR.",
    )


def build_interface(value: str, _model_name: str) -> Built:
    digit = _choice(
        value,
        {
            "0": "0",
            "usb": "0",
            "1": "1",
            "lan": "1",
            "serial": "1",
            "parallel": "1",
            "rs232": "1",
            "2": "2",
            "keypad": "2",
            "3": "3",
            "scanner": "3",
            "keyboard": "3",
        },
        "interface",
    )
    meanings = {
        "0": "USB",
        "1": "RS-232C / LAN / IEEE1284",
        "2": "keypad",
        "3": "scanner / smart keyboard",
    }
    return _one(
        "interface",
        "DI" + digit,
        "cycle",
        "interface",
        f"DI{digit} selects {meanings[digit]}. Valid after reboot. The CG4 "
        "operator manual's interface table shows 0 USB, 1 LAN, and 4 auto, "
        "which is not the DI list on page 4-96. Value 4 is not sent.",
    )


def build_serial_port(value: str, _model_name: str) -> Built:
    match = re.fullmatch(
        r"(9600|19200|38400),([NOE]),([78]),([12])",
        value.strip().upper(),
    )
    if not match:
        raise SBPLError("serial-port must look like 9600,N,8,1")
    baud, parity, data_bits, stop_bits = match.groups()
    return _one(
        "serial-port",
        f"CR{baud},{parity},{data_bits},{stop_bits}",
        "cycle",
        "",
        "CR is the product-L serial-port command. Baud is 9600, 19200, or "
        "38400. The quick reference writes the fields without commas; the "
        "example is CR9600,N,8,1 and that is what is sent. Restart required. "
        "I2 is the other serial command and includes flow control.",
    )


def build_serial_mode(value: str, _model_name: str) -> Built:
    match = re.fullmatch(r"([0-3])([01])([0-2])([01])([0-4])", value.strip())
    if not match:
        raise SBPLError(
            "serial-mode must be five digits abcde: baud 0-3, data 0-1, "
            "parity 0-2, stop 0-1, control 0-4"
        )
    return _one(
        "serial-mode",
        "I2" + match.group(0),
        "cycle",
        "",
        "I2abcde. Baud 0=9600, 1=19200, 2=38400, 3=57600. Data 0=8, 1=7. "
        "Parity 0=none, 1=odd, 2=even. Stop 0=1, 1=2. Control 0=ready/busy "
        "single, 1=ready/busy multi, 2=XON/XOFF, 3=driver protocol, 4=status 3. "
        "The example I210003 is 19200, 8 data, no parity, 1 stop, driver protocol. "
        "Takes effect after reboot.",
    )


def build_ieee(value: str, _model_name: str) -> Built:
    match = re.fullmatch(r"([01]),?(\d{3})", value.strip())
    if not match:
        raise SBPLError("ieee must look like 0,010 (mode, ACK width)")
    mode, width_text = match.groups()
    width = int(width_text)
    if not 10 <= width <= 200:
        raise SBPLError("IEEE1284 ACK width must be 010 to 200")
    return _one(
        "ieee",
        f"I1{mode}{width:03d}",
        "cycle",
        "",
        "I1 mode 0 is multi-item and 1 is single-item. ACK width is "
        "010-200, where 1 means 50 ns. The example is I10010. Takes effect "
        "after reboot. Product L only.",
    )


def build_protocol(value: str, _model_name: str) -> Built:
    text = value.strip()
    if text.startswith(","):
        text = text[1:]
    fields = text.split(",")
    if len(fields) != 10:
        raise SBPLError(
            "protocol needs 10 fields separated by 9 commas, as in the "
            "example {,},%,#,&,*,~,0,0,D5. The notes mention 10 commas; "
            "the example has 9."
        )
    for index, field in enumerate(fields[:7]):
        if len(field) != 1 or not 0x20 < ord(field) < 0x7F:
            raise SBPLError(
                f"protocol field {index + 1} must be one printable character"
            )
    if fields[7] not in {"0", "1"} or fields[8] not in {"0", "1"}:
        raise SBPLError("auto-online and zero-slash fields must be 0 or 1")
    if not re.fullmatch(r"[0-9A-Fa-f]{2}", fields[9]):
        raise SBPLError("the euro field must be two hex digits, as in D5")
    body = "LD," + ",".join(fields[:9]) + "," + fields[9].upper()
    return _one(
        "protocol",
        body,
        "kept",
        "protocol",
        "LD downloads protocol characters and also auto-online and zero slash. "
        "LH and LF are not listed for product L, so zero slash is only set "
        "here. The command prints a protocol status label. A wrong ESC "
        "character is hard to undo.",
    )


def build_motion(value: str, _model_name: str) -> Built:
    text = value.strip()
    if len(text) > 240 or " " in text:
        raise SBPLError("motion value is too long or contains a space")
    item = re.fullmatch(r"[0-9]{1,2},[0-9]{1,8}", text)
    all_items = re.fullmatch(r"F(?:,[0-9]*)*", text)
    sparse = re.fullmatch(r"[0-9]*(?:,[0-9]*)+", text)
    if not (item or all_items or sparse):
        raise SBPLError(
            "motion must look like 26,1 or F,0,1. Commas may leave a field empty."
        )
    return _one(
        "motion",
        "PC" + text,
        "kept",
        "",
        "The example is PC26,1. F means all items. Empty fields between "
        "commas stay at their previous value. Appendix tables 44-47 are "
        "images of other models and do not name CG408/412 items, so this "
        "tool does not invent item numbers. The setting remains after power off.",
    )


def build_test(value: str, _model_name: str) -> Built:
    digit = _choice(
        value,
        {
            "0": "0",
            "user-small": "0",
            "1": "1",
            "user-large": "1",
            "2": "2",
            "factory-small": "2",
            "3": "3",
            "factory-large": "3",
        },
        "test",
    )
    meanings = {
        "0": "small user test print",
        "1": "large user test print",
        "2": "small factory test print",
        "3": "large factory test print",
    }
    return _one(
        "test",
        "TP" + digit,
        "now",
        "",
        f"TP{digit} prints a {meanings[digit]}. The CG4 operator manual says "
        "LAN configuration is printed on the third sheet of the user test "
        "print and the factory test print. There is no command in this "
        "reference that returns the IP address as data.",
    )


def build_tear(_value: str | None, _model_name: str) -> Built:
    return _one(
        "tear",
        "TK",
        "now",
        "",
        "TK forces tear-off without waiting for TW. The page says it works "
        "only in tear-off mode, cannot be combined with other commands, and "
        "should not be sent repeatedly.",
    )


def build_clock(value: str, _model_name: str) -> Built:
    text = value.strip()
    named = re.fullmatch(
        r"(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})",
        text,
    )
    if named:
        year = int(named.group(1)) % 100
        parts = (year, int(named.group(2)), int(named.group(3)), int(named.group(4)), int(named.group(5)))
    else:
        compact = re.fullmatch(r"(\d{2})(\d{2})(\d{2})(\d{2})(\d{2})", text)
        if not compact:
            raise SBPLError("clock must be YYMMDDhhmm or YYYY-MM-DD HH:MM")
        parts = tuple(int(group) for group in compact.groups())
    year, month, day, hour, minute = parts
    if not 1 <= month <= 12 or not 1 <= day <= 31:
        raise SBPLError("clock month must be 01-12 and day 01-31")
    if not 0 <= hour <= 23 or not 0 <= minute <= 59:
        raise SBPLError("clock hour must be 00-23 and minute 00-59")
    body = f"WT{year:02d}{month:02d}{day:02d}{hour:02d}{minute:02d}"
    return _one(
        "clock",
        body,
        "now",
        "",
        "WT sets the optional real-time clock. The example WT9312251300 is "
        "1993-12-25 13:00. The year is two digits. The CG4 RTC is an option; "
        "the page does not describe the error when it is absent.",
    )


def _spec(name, title, category, syntax, manual, effect, danger, help_text, needs_value, builder):
    return Spec(name, title, category, syntax, manual, effect, danger, help_text, needs_value, builder)


SETTINGS: dict[str, Spec] = {}


def _add(spec: Spec) -> None:
    SETTINGS[spec.name] = spec


_add(_spec("ip", "IP address", "Network", "<ESC>W1 + 12 digits", "4-131", "cycle", "network", "Dotted IPv4, such as 192.168.1.50", True, build_ip))
_add(_spec("subnet", "Subnet mask", "Network", "<ESC>W2 + 12 digits", "4-132", "cycle", "network", "Contiguous mask, such as 255.255.255.0", True, build_subnet))
_add(_spec("gateway", "Default gateway", "Network", "<ESC>W3 + 12 digits", "4-133", "cycle", "network", "Dotted IPv4, or 0.0.0.0", True, build_gateway))
_add(_spec("dhcp", "DHCP", "Network", "<ESC>WI + 0|1", "4-126", "cycle", "network", "0/manual/off or 1/dhcp/on", True, build_dhcp))
_add(_spec("rarp", "RARP", "Network", "<ESC>WM + 0|1", "4-127", "cycle", "network", "0/off or 1/on", True, build_rarp))
_add(_spec("lan", "LAN mode", "Network", "<ESC>I3 + 0|1|2", "4-109", "unknown", "network", "0 cyclic, 1 ENQ, 2 STATUS3", True, build_lan))
_add(_spec("speed", "Print speed", "Print", "<ESC>CS + 2|3|4", "4-81", "kept", "", "2, 3, or 4 ips", True, build_speed))
_add(_spec("darkness", "Print darkness", "Print", "<ESC>#E + 1-5", "4-82", "kept", "", "1 to 5, optional trailing A", True, build_darkness))
_add(_spec("print-mode", "Print mode", "Print", "<ESC>PM + 0|1|2|3|4|7|8", "4-112", "lost", "", "continuous, tear-off, cut-*, dispense-*", True, build_print_mode))
_add(_spec("print-method", "Print method", "Print", "<ESC>PH + 0|1", "4-111", "lost", "", "0 transfer or 1 direct", True, build_print_method))
_add(_spec("ribbon", "Ribbon", "Print", "<ESC>CP + 0|1", "4-94", "unknown", "", "0 direct or 1 transfer", True, build_ribbon))
_add(_spec("media", "Label size", "Media", "<ESC>A1 + 8 digits", "4-31", "unknown", "", "length x width in dots, such as 800x640", True, build_media))
_add(_spec("sensor", "Sensor type", "Media", "<ESC>IG + 0|1|2", "4-106", "lost", "", "0 eye-mark, 1 gap, 2 off", True, build_sensor))
_add(_spec("sensor-select", "Sensor selection", "Media", "<ESC>CI + 0|1|2", "4-92", "unknown", "", "0 off, 1 I-mark, 2 transmissive", True, build_sensor_select))
_add(_spec("base", "Base reference", "Media", "<ESC>A3H + offset", "4-83", "kept", "", "H0300V0075 or H-0100V-0020", True, build_base))
_add(_spec("offset", "Stop offset", "Media", "<ESC>PO + motion sign distance", "4-34", "unknown", "", "3+08 for continuous, +8 dots", True, build_offset))
_add(_spec("tear-offset", "Tear-off correction", "Media", "<ESC>CB + sign and mm", "4-91", "cycle", "", "+19 or -05 millimetres", True, build_tear_offset))
_add(_spec("end-position", "Print end position", "Media", "<ESC>EP", "4-86", "unknown", "", "No value", False, build_end_position))
_add(_spec("pitch", "Character pitch", "Media", "<ESC>P + 00-99", "4-7", "job", "", "0 to 99 dots between characters", True, build_pitch))
_add(_spec("spacing", "Character spacing", "Media", "<ESC>PR or <ESC>PS", "4-8", "job", "", "fixed or proportional", True, build_spacing))
_add(_spec("rotate", "Rotation", "Media", "<ESC>% + 0-3", "3-16", "job", "", "0, 1, 2, or 3", True, build_rotate))
_add(_spec("tear-wait", "Tear-off wait", "Media", "<ESC>TW + 005-200", "4-120", "soon", "", "5 to 200, unit 100 ms", True, build_tear_wait))
_add(_spec("cut-interval", "Cut interval", "Media", "<ESC>CT + 0-9999", "4-95", "unknown", "", "Labels between cuts", True, build_cut_interval))
_add(_spec("expand", "Expand print length", "Media", "<ESC>EX0", "4-123", "lost", "", "No value", False, build_expand))
_add(_spec("interface", "Active interface", "Interface", "<ESC>DI + 0-3", "4-96", "cycle", "interface", "0 USB, 1 LAN/serial/parallel, 2 keypad, 3 scanner", True, build_interface))
_add(_spec("serial-port", "Serial port", "Interface", "<ESC>CR + baud,parity,bits,stop", "4-93", "cycle", "", "9600,N,8,1", True, build_serial_port))
_add(_spec("serial-mode", "Serial protocol", "Interface", "<ESC>I2 + abcde", "4-108", "cycle", "", "Five digits, such as 10003", True, build_serial_mode))
_add(_spec("ieee", "IEEE1284", "Interface", "<ESC>I1 + mode and width", "4-107", "cycle", "", "0,010", True, build_ieee))
_add(_spec("protocol", "Protocol codes", "Interface", "<ESC>LD + 10 fields", "4-114", "kept", "protocol", "{,},%,#,&,*,~,0,0,D5", True, build_protocol))
_add(_spec("motion", "Motion register", "Motion", "<ESC>PC + fields", "4-105", "kept", "", "26,1 or F,0,1", True, build_motion))
_add(_spec("test", "Test print", "Actions", "<ESC>TP + 0-3", "4-122", "now", "", "0 user small, 1 user large, 2 factory small, 3 factory large", True, build_test))
_add(_spec("tear", "Forced tear-off", "Actions", "<ESC>TK", "4-121", "now", "", "No value", False, build_tear))
_add(_spec("clock", "Real-time clock", "Actions", "<ESC>WT + YYMMDDhhmm", "5-4", "now", "", "YYMMDDhhmm or YYYY-MM-DD HH:MM", True, build_clock))


EFFECT_TEXT = {
    "cycle": "This takes effect after the printer is power cycled. Turn it off, then on.",
    "lost": (
        "Power cycling the printer discards this value and restores the EEPROM "
        "default. The manual says <ESC>PC stores that default, but the CG4 item "
        "numbers are not printed in appendix tables 44-47."
    ),
    "kept": "The manual says this is stored and survives power off.",
    "now": "This runs when the printer receives it.",
    "soon": "The manual says this takes effect when received and is kept after power off.",
    "job": "This applies to following print data. It is not documented as a saved setup value.",
    "unknown": (
        "The manual does not say whether a power cycle is required. "
        "Power-cycle the printer if the change does not appear."
    ),
}

DANGER_TEXT = {
    "": "",
    "network": NETWORK_WARNING,
    "interface": INTERFACE_WARNING,
    "protocol": PROTOCOL_WARNING,
    "erase": ERASE_WARNING,
}


def build_setting(name: str, value: str | None, model: str = "cg412") -> Built:
    _model(model)
    try:
        spec = SETTINGS[name]
    except KeyError as exc:
        known = ", ".join(SETTINGS)
        raise SBPLError(f"unknown setting {name!r}; expected one of: {known}") from exc
    if spec.needs_value and (value is None or value.strip() == ""):
        raise SBPLError(f"{name} needs a value. {spec.help}")
    if not spec.needs_value and value not in (None, ""):
        raise SBPLError(f"{name} does not take a value")
    return spec.build(value, model)


def effect_message(effect: str) -> str:
    return EFFECT_TEXT[effect]


def danger_message(danger: str) -> str:
    return DANGER_TEXT.get(danger, "")
