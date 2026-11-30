# SPDX-License-Identifier: GPL-3.0-or-later
"""Command-line interface. The menu is optional; every action has a command."""

from __future__ import annotations

import argparse
import sys

from sato_config import __version__
from sato_config.commands import (
    MODELS,
    SETTINGS,
    build_setting,
    danger_message,
    effect_message,
    supported_models_text,
)
from sato_config.config import read_config, require_host, resolve
from sato_config.graphics import (
    bmp_to_sato_hex,
    card_status,
    delete_stored,
    format_card,
    print_bmp,
    print_pcx,
    print_sato,
    recall,
    recall_character,
    store_bmp,
    store_character,
    store_pcx,
    store_sato,
)
from sato_config.sbpl import SBPLError, network_mix_error, prepare_file, preview, split_frames
from sato_config.status import QUERY_HELP, explain, query_bytes
from sato_config.transport import Client, TransportError


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command is None:
            if sys.stdin.isatty() and sys.stdout.isatty():
                args.command = "menu"
            else:
                parser.print_help()
                return 2
        return dispatch(args)
    except SBPLError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except TransportError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("", file=sys.stderr)
        return 130


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sato-config",
        description=(
            "View and change settings on a SATO CG408/CG412 (product L) over "
            "raw SBPL on TCP port 9100."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=supported_models_text(),
    )
    parser.add_argument("--host", help="printer address. No default.")
    parser.add_argument("--port", type=int, help="TCP port. Default 9100.")
    parser.add_argument(
        "--model",
        choices=("cg408", "cg412"),
        help="cg412 (default) is CG412DT and CG412TT. cg408 is CG408DT and CG408TT.",
    )
    parser.add_argument("--config", help="config file with host= and port=")
    parser.add_argument("--timeout", type=float, help="seconds. Default 3.")
    parser.add_argument("--dry-run", action="store_true", help="print commands, do not connect")
    parser.add_argument("--yes", action="store_true", help="send without the confirmation prompt")
    parser.add_argument("--version", action="version", version=f"sato-config {__version__}")
    commands = parser.add_subparsers(dest="command")

    commands.add_parser("menu", help="open the terminal menu")
    commands.add_parser("list", help="list settings and queries")

    set_cmd = commands.add_parser("set", help="send one setting")
    set_cmd.add_argument("setting")
    set_cmd.add_argument("value", nargs="?", help="omit for commands that take none")

    preview_cmd = commands.add_parser("preview", help="print one command and do not connect")
    preview_cmd.add_argument("setting")
    preview_cmd.add_argument("value", nargs="?")

    query_cmd = commands.add_parser("query", help="send one status query, or 'all'")
    query_cmd.add_argument("name")
    query_cmd.add_argument("--item", default="00000", help="five-digit job item for query job")

    test_cmd = commands.add_parser("test", help="test print")
    test_cmd.add_argument("kind", help="0, 1, 2, or 3")
    commands.add_parser("tear", help="forced tear-off")

    send = commands.add_parser("send-file", help="send a raw SBPL file")
    send.add_argument("path")
    send.add_argument("--mode", choices=("auto", "text", "binary"), default="auto")
    send.add_argument(
        "--split-frames",
        action="store_true",
        help="open a new connection for each ESC A ... ESC Z frame",
    )

    graphic = commands.add_parser("graphic", help="store, recall, or print a logo")
    graphic_commands = graphic.add_subparsers(dest="graphic_command")
    _add_graphic_commands(graphic_commands)
    return parser


def _add_graphic_commands(commands: argparse._SubParsersAction) -> None:
    def at(parser: argparse.ArgumentParser) -> None:
        parser.add_argument("--at", default="100,100", help="horizontal,vertical dots")
        parser.add_argument("--copies", type=int, default=1)

    bmp = commands.add_parser("print-bmp")
    bmp.add_argument("path")
    at(bmp)
    pcx = commands.add_parser("print-pcx")
    pcx.add_argument("path")
    at(pcx)
    printed = commands.add_parser("print-sato")
    _blocks(printed)
    at(printed)

    stored = commands.add_parser("store-bmp")
    stored.add_argument("path")
    _id_slot(stored)
    stored_pcx = commands.add_parser("store-pcx")
    stored_pcx.add_argument("path")
    _id_slot(stored_pcx)
    sato = commands.add_parser("store-sato")
    _blocks(sato)
    _id_slot(sato)
    from_bmp = commands.add_parser("store-bmp-as-sato")
    from_bmp.add_argument("path")
    _id_slot(from_bmp)

    recalled = commands.add_parser("recall")
    recalled.add_argument("kind", choices=("sato", "bmp", "pcx"))
    _id_slot(recalled)
    at(recalled)

    removed = commands.add_parser("delete")
    removed.add_argument("kind", choices=("G", "P", "M", "F", "O", "R"))
    _id_slot(removed)
    formatted = commands.add_parser("format-card")
    formatted.add_argument("name")
    formatted.add_argument("--slot", type=int, default=1)
    status = commands.add_parser("card-status")
    status.add_argument("--slot", type=int, default=1)

    character = commands.add_parser("store-char")
    _char(character)
    recalled_char = commands.add_parser("recall-char")
    _char(recalled_char)
    at(recalled_char)


def _id_slot(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--id", type=int, required=True)
    parser.add_argument("--slot", type=int, default=1)


def _blocks(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--width-blocks", type=int, required=True)
    parser.add_argument("--height-blocks", type=int, required=True)
    parser.add_argument("--format", choices=("H", "B"), default="H")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--hex")
    group.add_argument("--hex-file")


def _char(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--size", type=int, choices=(16, 24), required=True)
    parser.add_argument("--address", required=True)
    parser.add_argument("--slot", type=int, default=1)
    parser.add_argument("--hex")
    parser.add_argument("--hex-file")


def dispatch(args: argparse.Namespace) -> int:
    if args.command == "list":
        print_catalog()
        return 0
    if args.command == "preview":
        built = build_setting(args.setting, args.value, _model_only(args))
        print(_format_built(built, target=None))
        return 0
    resolved = resolve(args)
    if args.command == "menu":
        host, port = require_host(resolved)
        from sato_config.tui import run_menu

        run_menu(
            Client(host, port, str(resolved["model"]), float(resolved["timeout"]), args.dry_run)
        )
        return 0
    host, port = require_host(resolved)
    client = Client(host, port, str(resolved["model"]), float(resolved["timeout"]), args.dry_run)
    if args.command == "set":
        return send_setting(args, client, args.setting, args.value)
    if args.command == "test":
        return send_setting(args, client, "test", args.kind)
    if args.command == "tear":
        return send_setting(args, client, "tear", None)
    if args.command == "query":
        return run_query(client, args.name, args.item)
    if args.command == "send-file":
        return run_send_file(args, client)
    if args.command == "graphic":
        return run_graphic(args, client)
    print(f"error: unknown command {args.command}", file=sys.stderr)
    return 2


def _model_only(args: argparse.Namespace) -> str:
    """Preview does not need a config file or a host."""
    model = args.model or "cg412"
    try:
        read_config(args.config)
    except SBPLError:
        if args.config or args.model is None:
            resolved = resolve(args)
            return str(resolved["model"])
    if args.config or args.model is None:
        # Honor SATO_MODEL and the config file when they exist.
        try:
            return str(resolve(args)["model"])
        except SBPLError:
            return model
    return model


def print_catalog() -> None:
    print(supported_models_text())
    print("\nSettings for CG408/CG412 (product L in PN 9001096E)")
    category = ""
    for spec in SETTINGS.values():
        if spec.category != category:
            category = spec.category
            print(f"\n{category}")
        print(f"  {spec.name:<16} {spec.syntax:<36} p.{spec.manual}")
        print(f"  {'':<16} {spec.help}")
    print("\nQueries (read-only; may get no answer)")
    for name, text in QUERY_HELP.items():
        print(f"  {name:<16} {text}")
    print("\nGraphics: graphic print-bmp, print-pcx, print-sato, store-bmp,")
    print("  store-pcx, store-sato, store-bmp-as-sato, recall, delete,")
    print("  format-card, card-status, store-char, recall-char")
    print("\nRaw file: send-file PATH [--mode auto|text|binary] [--split-frames]")


def send_setting(args: argparse.Namespace, client: Client, name: str, value: str | None) -> int:
    built = build_setting(name, value, client.model)
    report = _format_built(built, target=f"{client.host}:{client.port}")
    print(report)
    if not _approve(args, built.danger):
        print("not sent", file=sys.stderr)
        return 2
    client.send_frames(built.frames, read=False)
    if client.dry_run:
        print("dry-run: not sent")
    else:
        total = sum(len(item) for item in built.frames)
        print(f"sent {total} bytes on {len(built.frames)} connection(s)")
    return 0


def _format_built(built, target: str | None) -> str:
    lines = []
    if target:
        lines.append(f"target: {target}")
    lines.append(f"setting: {built.name}")
    for item in built.frames:
        lines.append(preview(item))
    if built.detail:
        lines.append(built.detail)
    lines.append(effect_message(built.effect))
    warning = danger_message(built.danger)
    if warning:
        lines.append("warning: " + warning)
    return "\n".join(lines)


def _approve(args: argparse.Namespace, danger: str) -> bool:
    if args.dry_run:
        return True
    if args.yes:
        return True
    if not sys.stdin.isatty():
        print(
            "refusing to send without --yes because stdin is not a terminal",
            file=sys.stderr,
        )
        return False
    if danger:
        print("This change can disconnect the printer or erase stored data.", file=sys.stderr)
    try:
        answer = input("Send this to the printer? [y/N] ")
    except EOFError:
        return False
    return answer.strip().lower() in {"y", "yes"}


def run_query(client: Client, name: str, item: str) -> int:
    names = list(QUERY_HELP) if name == "all" else [name]
    if name != "all" and name not in QUERY_HELP:
        known = ", ".join(QUERY_HELP)
        raise SBPLError(f"unknown query {name!r}; expected one of: {known}, all")
    exit_code = 0
    for query_name in names:
        payload = query_bytes(query_name, item)
        print(f"target: {client.host}:{client.port}")
        print(f"query: {query_name}")
        print(preview(payload))
        print(QUERY_HELP[query_name])
        if client.dry_run:
            print("dry-run: not sent")
            continue
        try:
            reply = client.send_frames([payload], read=True)[0]
        except TransportError as exc:
            print(f"error: {exc}", file=sys.stderr)
            exit_code = 1
            continue
        print(explain(query_name, reply))
        print()
    return exit_code


def run_send_file(args: argparse.Namespace, client: Client) -> int:
    with open(args.path, "rb") as handle:
        raw = handle.read()
    data = prepare_file(raw, args.mode)
    try:
        frames = split_frames(data)
    except SBPLError:
        frames = [data]
    print(f"target: {client.host}:{client.port}")
    print(f"file: {args.path}")
    for item in frames:
        mixed = network_mix_error(item)
        if mixed:
            raise SBPLError(mixed)
        print(preview(item))
    print(
        "Network commands in this file must already be in their own "
        "ESC A ... ESC Z frames. --split-frames uses one connection each."
    )
    if not _approve(args, "network" if _file_looks_network(data) else ""):
        print("not sent", file=sys.stderr)
        return 2
    sent = client.send_buffer(data, split=args.split_frames)
    if client.dry_run:
        print("dry-run: not sent")
    else:
        print(f"sent {len(data)} bytes on {len(sent)} connection(s)")
    return 0


def _file_looks_network(data: bytes) -> bool:
    try:
        frames = split_frames(data)
    except SBPLError:
        return False
    from sato_config.sbpl import NETWORK_BODY, command_parts

    for item in frames:
        try:
            parts = command_parts(item)
        except SBPLError:
            continue
        if any(NETWORK_BODY.match(part) for part in parts):
            return True
    return False


def run_graphic(args: argparse.Namespace, client: Client) -> int:
    if not args.graphic_command:
        raise SBPLError("graphic needs a subcommand; try graphic card-status")
    model = MODELS[client.model]
    command = args.graphic_command
    note = ""
    danger = ""
    if command == "print-bmp":
        horizontal, vertical = _at(args.at)
        frame, note = print_bmp(_read(args.path), horizontal, vertical, args.copies, model)
    elif command == "print-pcx":
        horizontal, vertical = _at(args.at)
        frame, note = print_pcx(_read(args.path), horizontal, vertical, args.copies, model)
    elif command == "print-sato":
        horizontal, vertical = _at(args.at)
        frame, note = print_sato(
            args.width_blocks,
            args.height_blocks,
            _hex(args),
            args.format,
            horizontal,
            vertical,
            args.copies,
            model,
        )
    elif command == "store-bmp":
        frame, note = store_bmp(_read(args.path), args.id, args.slot)
    elif command == "store-pcx":
        frame, note = store_pcx(_read(args.path), args.id, args.slot)
    elif command == "store-sato":
        frame, note = store_sato(
            args.width_blocks, args.height_blocks, args.id, _hex(args), args.format, args.slot
        )
    elif command == "store-bmp-as-sato":
        blocks_w, blocks_h, text, note = bmp_to_sato_hex(_read(args.path))
        frame, extra = store_sato(blocks_w, blocks_h, args.id, text, "H", args.slot)
        note = note + " " + extra
    elif command == "recall":
        horizontal, vertical = _at(args.at)
        frame, note = recall(args.kind, args.id, args.slot, horizontal, vertical, args.copies, model)
    elif command == "delete":
        frame, note = delete_stored(args.kind, args.id, args.slot)
        danger = "erase"
    elif command == "format-card":
        frame, note = format_card(args.name, args.slot)
        danger = "erase"
    elif command == "card-status":
        frame, note = card_status(args.slot)
    elif command == "store-char":
        frame, note = store_character(args.size, args.address, _hex(args), args.slot)
    elif command == "recall-char":
        horizontal, vertical = _at(args.at)
        frame, note = recall_character(
            args.size, args.address, args.slot, horizontal, vertical, args.copies, model
        )
    else:
        raise SBPLError(f"unknown graphic command {command}")
    print(f"target: {client.host}:{client.port}")
    print(preview(frame))
    print(note)
    if not _approve(args, danger):
        print("not sent", file=sys.stderr)
        return 2
    client.send_frames([frame], read=False)
    if client.dry_run:
        print("dry-run: not sent")
    else:
        print(f"sent {len(frame)} bytes")
    return 0


def _read(path: str) -> bytes:
    with open(path, "rb") as handle:
        return handle.read()


def _hex(args: argparse.Namespace) -> str:
    if getattr(args, "hex", None):
        return args.hex
    path = getattr(args, "hex_file", None)
    if not path:
        raise SBPLError("pass --hex or --hex-file")
    with open(path, "r", encoding="ascii") as handle:
        return handle.read()


def _at(text: str) -> tuple[int, int]:
    import re

    match = re.fullmatch(r"(\d{1,4}),(\d{1,4})", text.strip())
    if not match:
        raise SBPLError("--at must look like 100,100")
    return int(match.group(1)), int(match.group(2))
