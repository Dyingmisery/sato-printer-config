# SPDX-License-Identifier: GPL-3.0-or-later
"""Small curses menu for an SSH session, including a phone-sized terminal.

Keys are letters and arrows. Function keys are not required. The same
builders as the command line decide what is sent.
"""

from __future__ import annotations

from sato_config.commands import MODELS, SETTINGS, Spec, build_setting, danger_message, effect_message
from sato_config.graphics import (
    bmp_to_sato_hex,
    card_status,
    delete_stored,
    format_card,
    print_bmp,
    recall,
    store_bmp,
    store_character,
    store_sato,
)
from sato_config.sbpl import SBPLError, prepare_file, preview
from sato_config.status import QUERY_HELP, explain, query_bytes
from sato_config.transport import Client, TransportError


def wrap_text(text: str, width: int) -> list[str]:
    """Wrap body text to ``width`` columns.

    Blank lines stay blank. Ordinary words stay whole. A token longer than
    the width is split, and a hex dump wraps between bytes so each group
    stays two digits.
    """
    width = max(1, int(width))
    if text is None:
        return [""]
    lines: list[str] = []
    for raw in str(text).split("\n"):
        if raw.strip() == "":
            lines.append("")
            continue
        lines.extend(_wrap_line(raw, width))
    return lines or [""]


def _logical_tokens(line: str) -> list[str]:
    tokens: list[str] = []
    for part in line.split():
        if "<ESC>" in part:
            tokens.extend(_split_esc(part))
        else:
            tokens.append(part)
    return tokens


def _split_esc(part: str) -> list[str]:
    """Break a command stream apart before each ``<ESC>`` marker."""
    pieces: list[str] = []
    rest = part
    while rest:
        if rest.startswith("<ESC>"):
            nxt = rest.find("<ESC>", len("<ESC>"))
            if nxt == -1:
                pieces.append(rest)
                break
            pieces.append(rest[:nxt])
            rest = rest[nxt:]
            continue
        nxt = rest.find("<ESC>")
        if nxt == -1:
            pieces.append(rest)
            break
        if nxt:
            pieces.append(rest[:nxt])
        rest = rest[nxt:]
    return pieces


def _wrap_line(line: str, width: int) -> list[str]:
    rows: list[str] = []
    current = ""
    for token in _logical_tokens(line):
        pieces = [token[index : index + width] for index in range(0, len(token), width)] or [""]
        for index, piece in enumerate(pieces):
            if current == "":
                current = piece
                continue
            if index == 0 and len(current) + 1 + len(piece) <= width:
                current = current + " " + piece
                continue
            rows.append(current)
            current = piece
    if current:
        rows.append(current)
    return rows or [""]


def layout_screen(title: str, body: str, width: int) -> tuple[list[str], list[str]]:
    """Title lines stay pinned. Body lines are wrapped to the same width."""
    wrap_width = max(1, int(width))
    title_lines = wrap_text(title, wrap_width) if title else []
    body_lines = wrap_text(body, wrap_width) if body else [""]
    return title_lines, body_lines


def _tty_size() -> tuple[int, int] | None:
    import fcntl
    import struct
    import termios

    try:
        packed = fcntl.ioctl(1, termios.TIOCGWINSZ, struct.pack("HHHH", 0, 0, 0, 0))
    except OSError:
        return None
    rows, cols = struct.unpack("HHHH", packed)[:2]
    if rows <= 0 or cols <= 0:
        return None
    return rows, cols


def _apply_resize(screen) -> bool:
    """Apply the tty size when it differs from the curses window.

    ``resizeterm`` can itself raise SIGWINCH. Applying it only when the
    size changed keeps getch from spinning on a stream of ``-1`` returns.
    """
    import curses

    size = _tty_size()
    if size is None:
        return False
    rows, cols = size
    current = screen.getmaxyx()
    if current == (rows, cols):
        return False
    try:
        curses.resizeterm(rows, cols)
    except curses.error:
        return False
    if hasattr(curses, "update_lines_cols"):
        try:
            curses.update_lines_cols()
        except curses.error:
            pass
    return True


def _resize_key(key: int) -> bool:
    import curses

    return key in (-1, curses.KEY_RESIZE)


def run_menu(client: Client) -> None:
    import curses

    try:
        curses.wrapper(lambda screen: _run(screen, client))
    except curses.error as exc:
        raise SystemExit(f"the terminal UI needs a usable TERM ({exc}). The set and query commands still work.")


def _run(screen, client: Client) -> None:
    import curses
    import signal

    def _on_winch(_signum, _frame) -> None:
        # A handler makes the blocked getch return so the screen can re-wrap.
        return None

    signal.signal(signal.SIGWINCH, _on_winch)
    curses.curs_set(0)
    screen.keypad(True)
    categories = _categories()
    while True:
        labels = [
            "Status (read-only, buzzer included)",
            *categories,
            "Graphics and memory",
            "Send SBPL file",
            "Quit",
        ]
        choice = _menu(screen, _banner(client), labels)
        if choice is None or labels[choice] == "Quit":
            return
        if choice == 0:
            _status_menu(screen, client)
        elif choice == len(labels) - 3:
            _graphics_menu(screen, client)
        elif choice == len(labels) - 2:
            _send_file(screen, client)
        else:
            _setting_menu(screen, client, categories[choice - 1])


def _categories() -> list[str]:
    found: list[str] = []
    for spec in SETTINGS.values():
        if spec.category not in found:
            found.append(spec.category)
    return found


def _banner(client: Client) -> str:
    mode = "dry-run" if client.dry_run else "live"
    return f"{client.model}  {client.host}:{client.port}  {mode}"


def _setting_menu(screen, client: Client, category: str) -> None:
    specs = [spec for spec in SETTINGS.values() if spec.category == category]
    while True:
        labels = [spec.title for spec in specs]
        choice = _menu(screen, category, labels)
        if choice is None:
            return
        _edit_setting(screen, client, specs[choice])


def _edit_setting(screen, client: Client, spec: Spec) -> None:
    value: str | None = None
    if spec.needs_value:
        entered = _prompt(screen, spec.title, spec.help + "  (empty cancels)")
        if entered is None or entered == "":
            return
        value = entered
    try:
        built = build_setting(spec.name, value, client.model)
    except SBPLError as exc:
        _show(screen, f"Not sent.\n\n{exc}")
        return
    parts = [preview(item) for item in built.frames]
    parts.append(built.detail)
    parts.append(effect_message(built.effect))
    warning = danger_message(built.danger)
    if warning:
        parts.append("")
        parts.append(warning)
    title = spec.title
    if client.dry_run:
        parts.append("")
        parts.append("Dry-run: nothing will be sent.")
        _show(screen, "\n".join(parts), title=title)
        return
    if not _confirm(screen, "\n".join(parts), title=title):
        _show(screen, "Not sent.", title=title)
        return
    try:
        client.send_frames(built.frames, read=False)
    except (TransportError, SBPLError) as exc:
        _show(screen, f"Not confirmed as delivered.\n\n{exc}", title=title)
        return
    total = sum(len(item) for item in built.frames)
    _show(screen, "\n".join(parts + ["", f"Sent {total} bytes."]), title=title)


def _graphics_menu(screen, client: Client) -> None:
    actions = [
        ("Print a BMP on a label", _graphic_print_bmp),
        ("Store a BMP", _graphic_store_bmp),
        ("Store a BMP as a SATO graphic", _graphic_store_sato_bmp),
        ("Recall a stored graphic", _graphic_recall),
        ("Delete a stored item", _graphic_delete),
        ("Print memory-card status", _graphic_status),
        ("Format memory card", _graphic_format),
        ("Store a 16 or 24 dot character", _graphic_char),
    ]
    while True:
        choice = _menu(screen, "Graphics and memory", [label for label, _action in actions])
        if choice is None:
            return
        actions[choice][1](screen, client)


def _slot_id(screen) -> tuple[int, int] | None:
    slot_text = _prompt(screen, "Memory slot", "0 internal, 1, or 2. Empty cancels.")
    if not slot_text:
        return None
    ident = _prompt(screen, "Storage id", "1 to 999. Empty cancels.")
    if not ident:
        return None
    try:
        return int(slot_text), int(ident)
    except ValueError:
        _show(screen, "Slot and id must be numbers.")
        return None


def _transmit_graphic(screen, client: Client, frame: bytes, note: str, danger: str = "", title: str = "Graphic") -> None:
    parts = [preview(frame), note]
    if danger:
        parts.append("")
        parts.append(danger_message(danger))
    if client.dry_run:
        parts.append("")
        parts.append("Dry-run: nothing will be sent.")
        _show(screen, "\n".join(parts), title=title)
        return
    if not _confirm(screen, "\n".join(parts), title=title):
        _show(screen, "Not sent.", title=title)
        return
    try:
        client.send_frames([frame], read=False)
    except (TransportError, SBPLError) as exc:
        _show(screen, str(exc), title=title)
        return
    _show(screen, "\n".join(parts + ["", f"Sent {len(frame)} bytes."]), title=title)


def _graphic_print_bmp(screen, client: Client) -> None:
    path = _prompt(screen, "Print BMP", "Path to a BMP file. Empty cancels.")
    if not path:
        return
    try:
        frame, note = print_bmp(_read_path(path), 100, 100, 1, MODELS[client.model])
    except (OSError, SBPLError) as exc:
        _show(screen, str(exc))
        return
    _transmit_graphic(screen, client, frame, note, title="Print BMP")


def _graphic_store_bmp(screen, client: Client) -> None:
    path = _prompt(screen, "Store BMP", "Path to a BMP file. Empty cancels.")
    picked = _slot_id(screen) if path else None
    if not path or picked is None:
        return
    slot, ident = picked
    try:
        frame, note = store_bmp(_read_path(path), ident, slot)
    except (OSError, SBPLError) as exc:
        _show(screen, str(exc))
        return
    _transmit_graphic(screen, client, frame, note, title="Store BMP")


def _graphic_store_sato_bmp(screen, client: Client) -> None:
    path = _prompt(screen, "Store SATO graphic", "Path to a BMP file. Empty cancels.")
    picked = _slot_id(screen) if path else None
    if not path or picked is None:
        return
    slot, ident = picked
    try:
        width, height, text, note = bmp_to_sato_hex(_read_path(path))
        frame, extra = store_sato(width, height, ident, text, "H", slot)
    except (OSError, SBPLError) as exc:
        _show(screen, str(exc))
        return
    _transmit_graphic(screen, client, frame, note + " " + extra, title="Store SATO graphic")


def _graphic_recall(screen, client: Client) -> None:
    kind = _prompt(screen, "Recall", "sato, bmp, or pcx. Empty cancels.")
    picked = _slot_id(screen) if kind else None
    if not kind or picked is None:
        return
    slot, ident = picked
    try:
        frame, note = recall(kind.strip().lower(), ident, slot, 100, 100, 1, MODELS[client.model])
    except SBPLError as exc:
        _show(screen, str(exc))
        return
    _transmit_graphic(screen, client, frame, note, title="Recall graphic")


def _graphic_delete(screen, client: Client) -> None:
    kind = _prompt(screen, "Delete", "G, P, M, F, O, or R. Empty cancels.")
    picked = _slot_id(screen) if kind else None
    if not kind or picked is None:
        return
    slot, ident = picked
    try:
        frame, note = delete_stored(kind.strip().upper(), ident, slot)
    except SBPLError as exc:
        _show(screen, str(exc))
        return
    _transmit_graphic(screen, client, frame, note, danger="erase", title="Delete stored item")


def _graphic_status(screen, client: Client) -> None:
    slot_text = _prompt(screen, "Card status", "Slot 0, 1, or 2. Empty cancels.")
    if not slot_text:
        return
    try:
        frame, note = card_status(int(slot_text))
    except (ValueError, SBPLError) as exc:
        _show(screen, str(exc))
        return
    _transmit_graphic(screen, client, frame, note, title="Memory card status")


def _graphic_format(screen, client: Client) -> None:
    name = _prompt(screen, "Format card", "1 to 8 character card name. Empty cancels.")
    slot_text = _prompt(screen, "Format card", "Slot 0, 1, or 2.") if name else None
    if not name or not slot_text:
        return
    try:
        frame, note = format_card(name, int(slot_text))
    except (ValueError, SBPLError) as exc:
        _show(screen, str(exc))
        return
    _transmit_graphic(screen, client, frame, note, danger="erase", title="Format memory card")


def _graphic_char(screen, client: Client) -> None:
    size_text = _prompt(screen, "External character", "16 or 24. Empty cancels.")
    address = _prompt(screen, "External character", "Two hex digits, 21 to 9E.") if size_text else None
    path = _prompt(screen, "External character", "Path to a hex file.") if address else None
    slot_text = _prompt(screen, "External character", "Slot 0, 1, or 2.") if path else None
    if not size_text or not address or not path or not slot_text:
        return
    try:
        with open(path, "r", encoding="ascii") as handle:
            text = handle.read()
        frame, note = store_character(int(size_text), address, text, int(slot_text))
    except (OSError, ValueError, SBPLError) as exc:
        _show(screen, str(exc))
        return
    _transmit_graphic(screen, client, frame, note, title="Store character")


def _send_file(screen, client: Client) -> None:
    path = _prompt(screen, "Send SBPL file", "Path to a text or binary SBPL file. Empty cancels.")
    if not path:
        return
    try:
        with open(path, "rb") as handle:
            data = prepare_file(handle.read(), "auto")
    except (OSError, SBPLError) as exc:
        _show(screen, str(exc))
        return
    title = "Send SBPL file"
    parts = [preview(data), "Text files with <ESC> have their line breaks removed."]
    if client.dry_run:
        parts.append("")
        parts.append("Dry-run: nothing will be sent.")
        _show(screen, "\n".join(parts), title=title)
        return
    if not _confirm(screen, "\n".join(parts), title=title):
        _show(screen, "Not sent.", title=title)
        return
    try:
        client.send_buffer(data, split=True)
    except (TransportError, SBPLError) as exc:
        _show(screen, str(exc), title=title)
        return
    _show(screen, "\n".join(parts + ["", f"Sent {len(data)} bytes, one connection per frame."]), title=title)


def _read_path(path: str) -> bytes:
    with open(path, "rb") as handle:
        return handle.read()


def _status_menu(screen, client: Client) -> None:
    names = list(QUERY_HELP)
    labels = [f"{name}: {QUERY_HELP[name]}" for name in names] + ["All queries"]
    while True:
        choice = _menu(screen, "Status", labels)
        if choice is None:
            return
        selected = names if choice == len(names) else [names[choice]]
        _run_queries(screen, client, selected)


def _run_queries(screen, client: Client, names: list[str]) -> None:
    blocks: list[str] = []
    for name in names:
        payload = query_bytes(name)
        block = [f"query {name}", preview(payload), QUERY_HELP[name]]
        if client.dry_run:
            block.append("Dry-run: not sent.")
            blocks.append("\n".join(block))
            continue
        if not _confirm(screen, "\n".join(block + ["", "This only reads. Send it?"]), title=f"Query {name}"):
            blocks.append(f"{name}: not sent")
            continue
        try:
            reply = client.send_frames([payload], read=True)[0]
        except TransportError as exc:
            blocks.append(f"{name}: {exc}")
            continue
        blocks.append("\n".join(block + ["", explain(name, reply)]))
    _show(screen, "\n\n".join(blocks), title="Status")


def _menu(screen, title: str, labels: list[str]) -> int | None:
    import curses

    cursor = 0
    scroll = 0
    while True:
        height, width = screen.getmaxyx()
        if height < 6 or width < 20:
            screen.erase()
            screen.addstr(0, 0, "Terminal is too small.")
            screen.refresh()
            if screen.getch() in (ord("q"), 27):
                return None
            continue
        screen.erase()
        _add(screen, 0, 0, title, width)
        _add(screen, 1, 0, "j/k or arrows, Enter, q back", width)
        visible = max(1, height - 3)
        if cursor < scroll:
            scroll = cursor
        if cursor >= scroll + visible:
            scroll = cursor - visible + 1
        for row, label in enumerate(labels[scroll : scroll + visible]):
            marker = ">" if scroll + row == cursor else " "
            _add(screen, 2 + row, 0, f"{marker} {label}", width)
        screen.refresh()
        key = screen.getch()
        if _resize_key(key):
            _apply_resize(screen)
            continue
        if key in (ord("q"), ord("b"), curses.KEY_BACKSPACE, 127, curses.KEY_LEFT):
            return None
        if key in (ord("k"), curses.KEY_UP):
            cursor = (cursor - 1) % len(labels)
        elif key in (ord("j"), curses.KEY_DOWN):
            cursor = (cursor + 1) % len(labels)
        elif key in (10, 13, curses.KEY_ENTER, curses.KEY_RIGHT):
            return cursor
        elif ord("1") <= key <= ord("9"):
            index = key - ord("1")
            if index < len(labels):
                return index


def _prompt(screen, title: str, hint: str) -> str | None:
    import curses

    curses.curs_set(1)
    curses.echo()
    try:
        height, width = screen.getmaxyx()
        wrap_width = max(1, width - 1)
        title_lines = wrap_text(title, wrap_width)
        hint_lines = wrap_text(hint, wrap_width)
        screen.erase()
        row = 0
        for line in title_lines:
            if row >= height - 2:
                break
            _add(screen, row, 0, line, width)
            row += 1
        for line in hint_lines:
            if row >= height - 2:
                break
            _add(screen, row, 0, line, width)
            row += 1
        row = min(row + 1, max(1, height - 2))
        _add(screen, row, 0, ">", width)
        screen.refresh()
        raw = screen.getstr(row, 2, max(1, min(180, width - 3)))
    finally:
        curses.noecho()
        curses.curs_set(0)
    if not raw:
        return ""
    return raw.decode("ascii", "replace").strip()


def _viewport(height: int, width: int, title: str, body: str) -> tuple[list[str], list[str], int]:
    """Return title lines, body lines, and how many body rows fit above the footer."""
    wrap_width = max(1, width - 1)
    title_lines, body_lines = layout_screen(title, body, wrap_width)
    footer_row = max(0, height - 1)
    max_title = max(0, footer_row - 1)
    shown_title = title_lines[:max_title]
    visible = max(0, footer_row - len(shown_title))
    return shown_title, body_lines, visible


def _paint(screen, title_lines: list[str], body_lines: list[str], scroll: int, visible: int, footer: str) -> None:
    height, width = screen.getmaxyx()
    screen.erase()
    for row, line in enumerate(title_lines):
        _add(screen, row, 0, line, width)
    top = len(title_lines)
    for row, line in enumerate(body_lines[scroll : scroll + visible]):
        _add(screen, top + row, 0, line, width)
    if height > 0:
        _add(screen, height - 1, 0, footer, width)
    screen.refresh()


def _confirm(screen, text: str, title: str = "") -> bool:
    """Scrollable yes/no. The body is wrapped again whenever the terminal resizes."""
    import curses

    scroll = 0
    body = text + "\n\ny sends it. n or q cancels."
    while True:
        height, width = screen.getmaxyx()
        title_lines, body_lines, visible = _viewport(height, width, title, body)
        scroll = min(scroll, max(0, len(body_lines) - max(visible, 1)))
        _paint(screen, title_lines, body_lines, scroll, visible, "y send, n cancel, j/k scroll")
        key = screen.getch()
        if _resize_key(key):
            _apply_resize(screen)
            continue
        if key in (ord("y"), ord("Y")):
            return True
        if key in (ord("n"), ord("N"), ord("q"), ord("b"), 27):
            return False
        if key in (ord("j"), curses.KEY_DOWN):
            scroll = min(scroll + 1, max(0, len(body_lines) - max(visible, 1)))
        elif key in (ord("k"), curses.KEY_UP):
            scroll = max(0, scroll - 1)


def _show(screen, text: str, title: str = "", wait: bool = True) -> None:
    import curses

    scroll = 0
    while True:
        height, width = screen.getmaxyx()
        title_lines, body_lines, visible = _viewport(height, width, title, text)
        scroll = min(scroll, max(0, len(body_lines) - max(visible, 1)))
        footer = "j/k scroll, q back" if wait else "y send, other key cancels"
        _paint(screen, title_lines, body_lines, scroll, visible, footer)
        if not wait:
            return
        key = screen.getch()
        if _resize_key(key):
            _apply_resize(screen)
            continue
        if key in (ord("q"), ord("b"), 27):
            return
        if key in (ord("j"), curses.KEY_DOWN):
            scroll = min(scroll + 1, max(0, len(body_lines) - max(visible, 1)))
        elif key in (ord("k"), curses.KEY_UP):
            scroll = max(0, scroll - 1)


def _add(screen, row: int, col: int, text: str, width: int) -> None:
    if row < 0 or col >= width:
        return
    clipped = text[: max(0, width - col - 1)]
    try:
        screen.addstr(row, col, clipped)
    except Exception:
        return
