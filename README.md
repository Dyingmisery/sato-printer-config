# sato-config

Terminal menu and command-line tool for viewing and changing settings on a
SATO CG408/CG412 label printer (product **L** in the SATO E/Pro Programming
Reference, PN 9001096E). It speaks raw SBPL on TCP port 9100.

This project is an independent program and is **not affiliated** with SATO
Corporation. SBPL and the printer names are used only to describe the protocol.

The buzzer has no set command in PN 9001096E. Change it with SATO's Windows
All-In-One Tool. Details are in [Buzzer](#buzzer).

## Screens

Dry-run, pointed at the example address 192.168.1.50. The main menu and the
Network list are a 60-column terminal. The IP preview is 80 columns, with
the setting name kept at the top and the warning wrapped instead of cut off.

![Main menu](docs/screenshots/main-menu.png)

![Network settings](docs/screenshots/network.png)

![IP address preview](docs/screenshots/ip-preview.png)

## Supported printers

PN 9001096E assigns one product letter, **L**, to **CG408/412**. The CG4
Series Operator Manual names the four models in that group. This program
sends the product-L command set. `--model cg412` (the default) is the
CG412 dot limits, and `--model cg408` is the CG408 dot limits. DT and TT
of the same resolution share those limits.

| Model | Status |
| --- | --- |
| CG412DT | tested over LAN |
| CG412TT | same command set, untested |
| CG408DT | same command set, untested |
| CG408TT | same command set, untested |

The operator manual's cover and specification tables are the source of
those four names. One procedure heading also reads "CG418 DT", and one
settings cell reads "CG406TT". Those strings are not on the cover and are
not in the programming-reference product table, so they are not listed as
further models.

These other families are in the same programming-reference printer table
and are not supported yet:

| Letter | Models |
| --- | --- |
| A | CL408/412e |
| B | CL608/612e |
| C | M8400RVe |
| D | M5900RVe |
| E | M8459/60/85/90Se |
| F | CT400/410, D508/D512 |
| G | M84Pro |
| H | M10e |
| I | XL400/410e |
| J | LM408/412e |
| K | CG208/212 |
| M | TG308/312 |

`sato-config list` and `sato-config --help` print the same two lists.

## Why this is Python

The program is Python 3 and the standard library, including `curses` for the
menu. A stock Linux install can run it with no pip packages. Unraid images
often have Python and often do not have `dialog` or `whiptail`, so a curses
menu plus a plain command-line mode covers both the SSH session (including a
small iOS terminal) and scripts. If `TERM` cannot run curses, the `set`,
`query`, `graphic`, and `send-file` commands still work.

## Install

Unraid keeps its root filesystem in RAM. The installer uses
`/boot/config/sato-config` when that flash path exists, so the program
survives a reboot. Elsewhere it installs under `/usr/local`.

```sh
curl -fsSL https://raw.githubusercontent.com/Dyingmisery/sato-printer-config/main/install.sh | sh
```

Then, on Unraid:

```sh
/boot/config/sato-config/sato-config --host 192.168.1.50
```

From a clone, with no install step:

```sh
python3 sato-config --host 192.168.1.50
```

Python 3.9 or newer is required. The one-line install works after this tree
is on the `main` branch.

## Address, port, and model

There is no built-in printer address. Pass one of these. Later sources do
not override earlier ones: command line, then environment, then the config
file.

| Source | Host | Port | Model |
| --- | --- | --- | --- |
| Command line | `--host` | `--port` | `--model cg408` or `cg412` |
| Environment | `SATO_HOST` | `SATO_PORT` | `SATO_MODEL` |
| Config file | `host=` | `port=` | `model=` |

The port defaults to **9100**, the raw SBPL port. The model defaults to
`cg412` and only changes label-size limits. `SATO_CONFIG` points at a file.
Otherwise the program reads `$XDG_CONFIG_HOME/sato-config/config` or
`~/.sato-config`.

```
# example only
host=192.168.1.50
port=9100
model=cg412
timeout=3
```

## Usage

Open the menu:

```sh
sato-config --host 192.168.1.50
```

In the menu, `j`/`k` or the arrow keys move, Enter selects, and `q` goes
back. Digits `1` through `9` select a visible row. The menu shows the exact
bytes and asks before it sends. `--dry-run` shows the same bytes and does
not connect.

Scripted changes:

```sh
sato-config --host 192.168.1.50 preview ip 192.168.1.50
sato-config --host 192.168.1.50 --dry-run set ip 192.168.1.50
sato-config --host 192.168.1.50 --yes set ip 192.168.1.50
sato-config --host 192.168.1.50 --yes set subnet 255.255.255.0
sato-config --host 192.168.1.50 --yes set gateway 192.168.1.1
sato-config --host 192.168.1.50 --yes set dhcp off
sato-config --host 192.168.1.50 --yes set sensor gap
sato-config --host 192.168.1.50 --yes set offset 3+08
sato-config --host 192.168.1.50 --yes set tear-offset +19
sato-config --host 192.168.1.50 --yes set tear-offset -- -05
sato-config --host 192.168.1.50 --yes test 2
sato-config --host 192.168.1.50 --yes tear
sato-config --host 192.168.1.50 query printer
sato-config --host 192.168.1.50 query all
sato-config --host 192.168.1.50 --yes send-file job.sbpl
sato-config --host 192.168.1.50 --yes graphic print-bmp logo.bmp
```

`--yes` skips the prompt. Without it, a non-interactive shell refuses to
send a change. Queries are read-only and do not ask. `--dry-run` never
opens a socket. `--timeout 3` is the connect and read limit in seconds.

A text SBPL file may spell the escape byte as `<ESC>`. Line breaks in that
form are removed, because the programming reference says the stream must be
continuous. `--split-frames` uses a separate TCP connection for each
`ESC A` … `ESC Z` frame. A network command mixed into a frame with anything
else is rejected.

## Safety

- Every change is shown as `<ESC>` text and hex before it is sent.
- `W1`, `W2`, `W3`, `WI`, `WM`, and `I3` are each sent in their own
  `ESC A` … `ESC Z` frame, on their own connection. The manual forbids
  combining `WI`, `W1`, `W2`, `W3`, and `WM` with other commands.
- A wrong IP, mask, gateway, DHCP mode, RARP mode, LAN mode, or active
  interface can make the printer unreachable until a **Factory Clear /
  All Clear**. The CG4 operator manual says LAN configuration is initialized
  through All Clear of Factory Clear mode, and it refers that procedure to
  authorized SATO servicing personnel. This program does not send a
  factory-clear command.
- Commands whose manual page says "after reboot" or "after powering off"
  do not apply until the printer is power cycled. The program says which
  result applies to the command you sent.
- `IG`, `PH`, and `PM` are discarded at power cycle. The manual points at
  `<ESC>PC` to store them, and the CG4 item numbers for that register are
  not in the text of the reference. See [Ambiguities](#manual-ambiguities).
- `<ESC>LD` can replace the ESC character itself. A value the host cannot
  type again is difficult to undo.
- Formatting a memory card erases what is stored there.

LAN settings are not returned by any query in this reference. The CG4
operator manual says they are printed on the third sheet of the user test
print and the factory test print (`test 0` through `test 3`).

## Buzzer

PN 9001096E has no command that turns the buzzer on or off for product L.

- `<ESC>IU` does not appear in the manual. It is not sent.
- `<ESC>CL` is CR/LF deletion in this manual, and the contents list does not
  include product L for that command. It is not a buzzer switch and it is
  not sent.
- Unit 6, Printer Status (`SOH MG`), byte 30 reports the buzzer: `00`
  enabled, `01` disabled. `query printer` shows that byte when the printer
  answers. The same reply also carries darkness, speed, sensor, and offsets,
  using the table in the reference.
- Unit 6 says Bi-Com 5 only works in Multi-Job Buffer mode. A printer whose
  protocol codes are Standard may stay silent on port 9100. A timeout prints
  a clear "no response" message. The query does not change a setting, and a
  missing answer is not treated as a successful read.
- Changing the buzzer takes SATO's Windows All-In-One Tool (or the printer's
  own service procedure). This program will not invent a set command.

## Supported commands

Syntax below is the body inside one `<ESC>A … <ESC>Z` frame. Page numbers
are PN 9001096E. "Cycle" means the manual says to power-cycle before the
value applies. "Lost" means a power cycle restores the previous EEPROM
value. "Kept" means the manual says the value survives power-off.

| CLI | Syntax | Page | Effect |
| --- | --- | --- | --- |
| `set ip` | `<ESC>W1 + 12 digits` | 4-131 | cycle, own frame |
| `set subnet` | `<ESC>W2 + 12 digits` | 4-132 | cycle, own frame |
| `set gateway` | `<ESC>W3 + 12 digits` | 4-133 | cycle, own frame |
| `set dhcp` | `<ESC>WI + 0|1` | 4-126 | cycle, own frame. `WI`, not `W1` |
| `set rarp` | `<ESC>WM + 0|1` | 4-127 | cycle, own frame |
| `set lan` | `<ESC>I3 + 0|1|2` | 4-109 | own frame. Page has no timing note |
| `set speed` | `<ESC>CS + 2|3|4` | 4-81 | kept. CG4 is 2–4 ips |
| `set darkness` | `<ESC>#E + 1-5` | 4-82 | kept |
| `set print-mode` | `<ESC>PM + 0|1|2|3|4|7|8` | 4-112 | lost at power cycle |
| `set print-method` | `<ESC>PH + 0|1` | 4-111 | lost at power cycle |
| `set ribbon` | `<ESC>CP + 0|1` | 4-94 | timing not stated |
| `set media` | `<ESC>A1 + 8 digits` | 4-31 | length, then width |
| `set sensor` | `<ESC>IG + 0|1|2` | 4-106 | lost at power cycle |
| `set sensor-select` | `<ESC>CI + 0|1|2` | 4-92 | product L. Different numbering from `IG` |
| `set base` | `<ESC>A3H + offset` | 4-83 | kept until the next `A3` |
| `set offset` | `<ESC>PO + motion sign distance` | 4-34 | dot stop offset |
| `set tear-offset` | `<ESC>CB + sign and mm` | 4-91 | cycle. Millimetres, product L |
| `set end-position` | `<ESC>EP` | 4-86 | use with sensor off and `A1` |
| `set pitch` | `<ESC>P + 00-99` | 4-7 | character pitch, not label length |
| `set spacing` | `<ESC>PR or <ESC>PS` | 4-8 | fixed or proportional |
| `set rotate` | `<ESC>% + 0-3` | 3-16 | print direction |
| `set tear-wait` | `<ESC>TW + 005-200` | 4-120 | applies on receipt, then kept |
| `set cut-interval` | `<ESC>CT + 0-9999` | 4-95 | cutter installed |
| `set expand` | `<ESC>EX0` | 4-123 | lost at power cycle |
| `set interface` | `<ESC>DI + 0-3` | 4-96 | cycle. Can drop the LAN session |
| `set serial-port` | `<ESC>CR + baud,parity,bits,stop` | 4-93 | cycle. Product L |
| `set serial-mode` | `<ESC>I2 + abcde` | 4-108 | cycle. Includes flow control |
| `set ieee` | `<ESC>I1 + mode and width` | 4-107 | cycle. Product L |
| `set protocol` | `<ESC>LD + 10 fields` | 4-114 | kept. Can replace ESC |
| `set motion` | `<ESC>PC + fields` | 4-105 | kept. CG4 item names are not in the tables |
| `test` | `<ESC>TP + 0-3` | 4-122 | prints now |
| `tear` | `<ESC>TK` | 4-121 | tear-off mode only, own frame |
| `set clock` | `<ESC>WT + YYMMDDhhmm` | 5-4 | optional RTC |

Manual examples the builders reproduce: `W1123220000040`,
`W2255255255000`, `W3128220001001`, `WI1`, `I30`, `IG1`, `PO3+08`,
`PC26,1`, `TK`, `TP2`, `CB+19`, `CI1`, `CR9600,N,8,1`, `I10010`,
`I210003`, `A108000640`, `A3H0300V0075`, `#E2`, `TW015`.

`list` prints this catalog from the same table the program uses.

### Print mode values

| Value | Meaning | Where it is written |
| --- | --- | --- |
| 0 | continuous | page 4-112 and the quick reference |
| 1 | tear-off | page 4-112 and the quick reference |
| 2 | cut, backfeed after print | quick reference |
| 3 | cut, backfeed before print | quick reference |
| 4 | cut, no backfeed | quick reference |
| 7 | dispense, backfeed after print | page 4-112 and the quick reference |
| 8 | dispense, backfeed before print | page 4-112 and the quick reference |

### Sensor values

| Command | 0 | 1 | 2 |
| --- | --- | --- | --- |
| `<ESC>IG` | reflective / eye-mark | gap / transmissive | off |
| `<ESC>CI` | off | I-mark (CX-compatible) | transmissive |

`IG` is the job sensor and is lost at power cycle. `CI` is the product-L
command. Its function sentence says "darkness"; its parameter list is a
sensor type. The word `gap` is accepted only for `IG`.

### LAN mode (`I3`)

| Value | Meaning |
| --- | --- |
| 0 | 2-port, unsolicited (driver protocol) |
| 1 | 2-port, solicited by ENQ (driver protocol) |
| 2 | 1-port, solicited by ENQ (STATUS3) |

### Status queries

`query <name>` sends the Unit 6 request and waits. `query all` sends each
of these. An empty read prints the timeout explanation and continues.

| Name | Request |
| --- | --- |
| `enq` | single `05` hex byte |
| `job` | `STX SOH ENQ` + five-digit item + `ETX` |
| `printer` | `STX SOH MG ETX` (includes buzzer byte 30) |
| `counters` | `STX SOH ME ETX` |
| `sensor-level` | `STX SOH SG ETX` |
| `head` | `STX SOH HC ETX` |
| `version` | `STX SOH SB ETX` |
| `memory` | `STX SOH EB ETX` |
| `forms` | `STX SOH FO ETX` |
| `fonts` | `STX SOH FG ETX` |
| `link` | `STX SOH IG ETX` (interface type, not the sensor command) |
| `serial-link` | `STX SOH H2 ETX` |

The programming reference says a print-job ACK/NAK is for the RS-232
interface. This program does not treat a missing ACK on port 9100 as a
failed settings write. A successful TCP send is reported as bytes sent.

### Graphics, characters, and raw SBPL

These are listed for product L. Expanded memory or a memory card is
required for the store/recall commands. The notes say a missing card is a
card error. Slot `1` is the default because that is the manual's example.
Slot `0` is the documented internal slot.

| CLI | Command | Page |
| --- | --- | --- |
| `graphic print-bmp` | `<ESC>GM` | 4-138 |
| `graphic print-pcx` | `<ESC>GP` | 4-139 |
| `graphic print-sato` | `<ESC>G` | 4-137 |
| `graphic store-bmp` | `<ESC>CC` + `<ESC>GT` | 5-18 |
| `graphic store-pcx` | `<ESC>CC` + `<ESC>PI` | 5-20 |
| `graphic store-sato` | `<ESC>CC` + `<ESC>GI` | 5-22 |
| `graphic store-bmp-as-sato` | BMP converted to `<ESC>GI` | 5-22 |
| `graphic recall sato\|bmp\|pcx` | `<ESC>GR`, `<ESC>GC`, `<ESC>PY` | 5-17, 5-21, 5-19 |
| `graphic delete` | `<ESC>*` + letter and id | 5-7 |
| `graphic format-card` | `<ESC>CC` + `<ESC>FM` | 4-99 |
| `graphic card-status` | `<ESC>CC` + `<ESC>FP` | 4-100 |
| `graphic store-char` | `<ESC>T1` or `<ESC>T2` | 4-44 |
| `graphic recall-char` | `<ESC>K1` or `<ESC>K2` | 4-43 |
| `send-file` | the file's own SBPL | — |

`GM` and `GP` print once and do not store. Their documented size limit is
32K. A 24-bit BMP is thresholded at luminance 128 into a 1-bit BMP first,
because the manual says color files cause an error. PCX input must start
with byte `0x0A`. Delete letters follow the command page: `G` graphic,
`P` PCX, `M` BMP, `F` format, `O` TrueType, `R` form overlay.

There is no `<ESC>FD` internal-flash logo command in this reference, and
the TrueType `BJ` download commands are not listed for product L. Neither
is sent.

## Comparison with SATO All-In-One Tool

SATO's All-In-One Tool User Manual (edition 1.18, January 2022) lists the
CG2/CG4 series among the models it supports. It sends SBPL for configuration
and status, and it adds Windows-only features around that. This program
aims at the CG4 (product L) subset that PN 9001096E actually specifies.

| All-In-One Tool feature | This program |
| --- | --- |
| Printer configuration (speed, darkness, and the system values the reference defines) | `set speed`, `set darkness`, `set print-mode`, `set print-method`, `set ribbon`, `set spacing`, `set motion` |
| Label configuration (size, sensor, offsets, base reference, tear wait) | `set media`, `set sensor`, `set sensor-select`, `set offset`, `set tear-offset`, `set base`, `set tear-wait`, `set pitch` |
| LAN interface configuration (address, mask, gateway, DHCP, RARP, LAN mode) | `set ip`, `set subnet`, `set gateway`, `set dhcp`, `set rarp`, `set lan`, each in its own frame |
| Enquire / status monitoring | `query enq`, `query job`, `query printer`, and the other Unit 6 queries, with an explicit timeout when Bi-Com does not answer |
| Test print | `test 0`–`3` |
| Graphics download (`GI`/`GR`, `GT`/`GC`, `PI`/`PY`, and one-shot `GM`/`GP`) | `graphic store-*`, `graphic recall`, `graphic print-bmp`, `graphic print-pcx` |
| Send an SBPL file | `send-file` to port 9100 |
| Firmware version display | `query version` (`SOH SB`) reads it |
| Head counters | `query counters` (`SOH ME`) |
| Sensor level display | `query sensor-level` (`SOH SG`) reads levels |
| Real-time clock | `set clock` (`WT`), when the RTC option is fitted |
| Serial and IEEE1284 setup | `set serial-port`, `set serial-mode`, `set ieee` |
| Interface selection | `set interface` (`DI`) |
| Memory card format and status print | `graphic format-card`, `graphic card-status` |

### Still needs the Windows tool

These are part of All-In-One Tool, or of the CG4 operator manual, and this
reference does not give a product-L command for them. They are not
implemented.

- Buzzer on/off. Byte 30 of `SOH MG` is read-only here.
- Firmware download, and the operator manual's reboot-into-download mode.
- Auto-discovery and the IP-assignment scan.
- Reading the saved IP, mask, gateway, or DHCP mode back as data. Print a
  test label instead. Sheet 3 carries the LAN configuration.
- Sensor slice-level calibration. `SOH SG` and the factory test print show
  levels. No set command is documented.
- TrueType font download. The `BJ` store commands are not listed for product L.
- Bitmap-font or logo download to internal flash with the `FD` command used
  by All-In-One Tool. `FD` is not in PN 9001096E.
- JPG, GIF, and PNG conversion. This program accepts BMP and PCX.
- Wireless LAN. `<ESC>WZ` is product K (CG2), not product L.
- A full configuration clone. The reference has no dump of every EEPROM field
  for the CG4.
- NFC, RFID, keypad format download, and the tool's profile folders.
- The Factory Clear / All Clear button sequence. The operator manual refers
  it to authorized servicing.

Zero slash and online feed have their own commands (`LH`, `LF`) in the
reference, and the contents list does not include product L for either.
Zero slash on product L is only the corresponding field inside `<ESC>LD`,
which also replaces the protocol characters.

## Manual ambiguities

The command bytes follow the command page and its example when that page
and another part of the same manual disagree.

- **`PO`.** The contents list product L. The function sentence says the
  command is only for the CT400/410. The CG4 operator manual lists cutter,
  dispenser, tear-off, and continuous offsets of ±99 dots, which matches
  the four `PO` motion values. The tool sends `PO`. The page does not say
  the value is stored.
- **`IG` and `CI`.** The numbers are not the same command. The `CI` function
  line says it adjusts darkness; the parameter list is a sensor type. `IG`
  is lost at power cycle. The `CI` page does not say whether a power cycle
  keeps it.
- **`PM`.** Page 4-112 lists 0, 1, 7, and 8. The quick reference also lists
  cut modes 2, 3, and 4. The CG4 operator manual lists cutter and dispenser
  positions. All seven values are accepted, and the table above records
  which source names each one.
- **`W2` notes.** The subnet page ends with "Default gateway:
  000000000000", the same sentence as the gateway page. The command itself
  is the 12-digit mask. `0.0.0.0` is accepted. Any other mask must be
  contiguous.
- **`A1`.** The command page swaps the Hmax and Vmax labels. The example
  `A108000640` is 800 dots long and 640 dots wide, and the quick reference
  agrees. The tool sends length then width. Limits are the CG4 operator
  manual: CG408 1–2400 by 1–832 dots, CG412 1–3600 by 1–1248. The
  programming reference also allows 0, and 0 is accepted.
- **`A3`.** The minus sign is described on the horizontal field. A minus is
  also accepted on V because the operator manual lists both offsets as
  ±792 dots. The format line's hyphens are ambiguous.
- **`CS`.** The programming-reference example is `CS6`, and the page says
  to see the product manual for the range. The CG4 operator manual lists
  50–100 mm/s, about 2–4 ips. Values outside 2, 3, and 4 are rejected.
- **`#E`.** The programming reference does not give a CG4 range (the note
  under darkness talks about print speed, copied from the speed page).
  The operator manual lists levels 1–5. Factory test print shows `1A`–`5A`.
  A trailing `A` is accepted and is not transmitted.
- **`PC`.** The example is `PC26,1`. Commas may leave a field empty, and
  `F` selects every item. Appendix tables 44–47 are images of other models
  and do not name CG408/412 items. This tool checks the shape and does not
  invent item meanings.
- **`I3`.** The notes block is empty, so the page does not say when the
  mode applies. It is still confirmed like the other LAN commands, because
  a mode the host does not speak can stop answers on this port.
- **`CB`.** The heading says increment or decrement. Note 1 shows that
  `CB-02` after `CB+06` leaves −2 mm, so the command replaces the stored
  position. The range is −5 mm to +98 mm. It applies after power off.
- **Memory clear.** The example is `*0,09`, which is not one of the listed
  letters. The command page uses `G/P/M/F/O/R`. The quick reference uses
  `R` for a BMP and does not list `M`. The tool follows the command page
  and sends `*G,001` style ids. `CC` is included in that frame because the
  notes require the slot first.
- **`GI` id.** The format line says 001–099. The capacity note and the
  quick reference say up to 999. Ids 1–999 are accepted.
- **`GT`.** The example has spaces after the commas and a `Q1`. The format
  line has no spaces, and the note says there is no printer output. The
  tool omits the spaces and the `Q`.
- **`FM`.** The notes say it cannot be combined with other commands. The
  example is `CC1` and `FMSATO` in one frame. The tool sends that pair.
  `CC` is the required slot prefix.
- **`CR`.** The quick reference omits the commas. The example is
  `CR9600,N,8,1`, and that form is sent. `I2` is a second serial command,
  with a 57600 baud step and a flow-control digit that `CR` does not have.
- **`DI`.** Page 4-96 lists 0 USB, 1 RS-232C/LAN/IEEE1284, 2 keypad,
  3 scanner. The CG4 operator manual's interface table shows 0 USB, 1 LAN,
  and 4 auto. Value 4 is not in the programming reference and is rejected.
- **`EX0`.** The page says `AR` restores the normal print length. `AR` is
  not listed for product L, so it is not sent. Power cycle clears `EX0`.
- **`LD`.** The notes say the command is ignored unless it contains 10
  commas. The example has 9 commas and 10 fields. The tool follows the
  example.
- **Enquire layout.** The prose on page 6-3 is a 27-byte reply. The byte
  table on the same page is 22 bytes. Both lengths are decoded. Any other
  length is shown as hex.
- **`SOH` framing.** The only fully written request is
  `<STX>SOH{ENQ}00000<ETX>`, and the chapter says data is wrapped in STX
  and ETX. `{ENQ}` is sent as the `05` hex byte, not the letters E, N, Q.
  Other queries are `STX SOH` + the two-letter code + `ETX`.
- **Interface-status digits.** Page 6-8 prints 0–3 without saying ASCII or
  binary. Both encodings are labeled.
- **Offset words in `MG`.** Bytes 20–23 are shown as raw hex. The printed
  negative end `FC19` is not the signed 16-bit value of −792, so a signed
  conversion would be a guess.
- **`WM` default sentence.** It says "IP Address: 1 (RARP Enabled)".
- **Bi-Com.** Unit 6 limits Bi-Com 5 to Multi-Job Buffer mode. Standard
  protocol codes may produce the timeout message. That is an empty read,
  not a settings change.
- **Buzzer.** No set command. `IU` is absent. `CL` is a different command
  and is not listed for product L. Byte 30 is display-only.
- **System clear.** `<ESC>*` with `T`, `&`, or `X` is not listed for
  product L. Only the memory-card form is sent.
- **`WZ`.** Wireless LAN is product K, not L.

## Tests

```sh
python3 -m unittest discover -s tests -v
```

GitHub Actions runs that on Python 3.9 and 3.12. The tests check the manual's
example bytes, validation, graphic framing, and a local TCP listener that
records the exact bytes written. Nothing in the tests contacts a printer.

## License

GPL-3.0. See [LICENSE](LICENSE).
