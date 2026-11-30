# SPDX-License-Identifier: GPL-3.0-or-later
"""Command bytes, validation, status decoding, and a mock TCP listener."""

from __future__ import annotations

import io
import os
import socket
import sys
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from sato_config.cli import main
from sato_config.commands import SETTINGS, build_setting
from sato_config.graphics import (
    MonoImage,
    bmp_to_sato_hex,
    delete_stored,
    parse_bmp,
    print_bmp,
    store_sato,
    to_mono_bmp,
)
from sato_config.sbpl import frame, network_mix_error, prepare_file
from sato_config.status import NO_RESPONSE, explain, query_bytes
from sato_config.transport import Client


ROOT = Path(__file__).resolve().parents[1]


def esc(body: str) -> bytes:
    return b"\x1bA\x1b" + body.encode("ascii") + b"\x1bZ"


class CaptureServer:
    def __init__(self, reply: bytes = b"") -> None:
        self.reply = reply
        self.payloads: list[bytes] = []
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(16)
        self.sock.settimeout(0.2)
        self.port = self.sock.getsockname()[1]
        self._stop = threading.Event()
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.thread.start()

    def _serve(self) -> None:
        while not self._stop.is_set():
            try:
                conn, _addr = self.sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            with conn:
                conn.settimeout(1)
                data = b""
                while True:
                    try:
                        chunk = conn.recv(65536)
                    except socket.timeout:
                        break
                    if not chunk:
                        break
                    data += chunk
                self.payloads.append(data)
                if self.reply:
                    conn.sendall(self.reply)

    def wait(self, count: int, timeout: float = 2.0) -> bool:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if len(self.payloads) >= count:
                return True
            time.sleep(0.02)
        return False

    def close(self) -> None:
        self._stop.set()
        self.sock.close()
        self.thread.join(timeout=2)


class CommandTests(unittest.TestCase):
    def test_manual_examples(self) -> None:
        cases = {
            ("ip", "123.220.000.040"): "W1123220000040",
            ("subnet", "255.255.255.000"): "W2255255255000",
            ("gateway", "128.220.001.001"): "W3128220001001",
            ("dhcp", "on"): "WI1",
            ("dhcp", "manual"): "WI0",
            ("rarp", "on"): "WM1",
            ("lan", "0"): "I30",
            ("speed", "3"): "CS3",
            ("darkness", "2"): "#E2",
            ("darkness", "3A"): "#E3",
            ("print-mode", "tear-off"): "PM1",
            ("print-mode", "cut-after"): "PM2",
            ("print-method", "direct"): "PH1",
            ("ribbon", "1"): "CP1",
            ("media", "800x640"): "A108000640",
            ("sensor", "gap"): "IG1",
            ("sensor-select", "1"): "CI1",
            ("base", "H0300V0075"): "A3H0300V0075",
            ("base", "H-0100V-0020"): "A3H-0100V-0020",
            ("offset", "3+08"): "PO3+08",
            ("tear-offset", "+19"): "CB+19",
            ("tear-offset", "-5"): "CB-05",
            ("end-position", None): "EP",
            ("pitch", "20"): "P20",
            ("spacing", "fixed"): "PR",
            ("rotate", "90"): "%1",
            ("tear-wait", "15"): "TW015",
            ("cut-interval", "2"): "CT2",
            ("expand", None): "EX0",
            ("interface", "usb"): "DI0",
            ("serial-port", "9600,n,8,1"): "CR9600,N,8,1",
            ("serial-mode", "10003"): "I210003",
            ("ieee", "0,010"): "I10010",
            ("motion", "26,1"): "PC26,1",
            ("test", "2"): "TP2",
            ("tear", None): "TK",
            ("clock", "9312251300"): "WT9312251300",
        }
        for (name, value), body in cases.items():
            built = build_setting(name, value, "cg412")
            self.assertEqual(built.frames, [esc(body)], msg=name)
            self.assertNotIn(b"\r", built.frames[0])
            self.assertNotIn(b"\n", built.frames[0])
            self.assertIsNone(network_mix_error(built.frames[0]))

    def test_protocol_example(self) -> None:
        built = build_setting("protocol", "{,},%,#,&,*,~,0,0,D5", "cg412")
        self.assertEqual(built.frames, [esc("LD,{,},%,#,&,*,~,0,0,D5")])

    def test_dotted_address_padding(self) -> None:
        built = build_setting("ip", "192.168.1.50", "cg412")
        self.assertEqual(built.frames, [esc("W1192168001050")])

    def test_rejects_bad_values(self) -> None:
        with self.assertRaises(Exception):
            build_setting("ip", "192.168.1.256", "cg412")
        with self.assertRaises(Exception):
            build_setting("subnet", "255.255.0.255", "cg412")
        with self.assertRaises(Exception):
            build_setting("speed", "6", "cg412")
        with self.assertRaises(Exception):
            build_setting("darkness", "6", "cg412")
        with self.assertRaises(Exception):
            build_setting("tear-offset", "+99", "cg412")
        with self.assertRaises(Exception):
            build_setting("tear-offset", "-6", "cg412")
        with self.assertRaises(Exception):
            build_setting("sensor-select", "gap", "cg412")
        with self.assertRaises(Exception):
            build_setting("interface", "4", "cg412")
        with self.assertRaises(Exception):
            build_setting("media", "800x900", "cg408")
        with self.assertRaises(Exception):
            build_setting("buzzer", "on", "cg412")
        with self.assertRaises(Exception):
            build_setting("iu", "1", "cg412")
        with self.assertRaises(Exception):
            build_setting("cl", "0", "cg412")

    def test_no_buzzer_setting_exists(self) -> None:
        self.assertNotIn("buzzer", SETTINGS)
        self.assertNotIn("iu", SETTINGS)
        self.assertNotIn("cl", SETTINGS)

    def test_network_commands_are_alone(self) -> None:
        mixed = esc("W1192168001050")[:-2] + b"\x1bIG1\x1bZ"
        self.assertIsNotNone(network_mix_error(mixed))

    def test_query_bytes(self) -> None:
        self.assertEqual(query_bytes("enq"), b"\x05")
        self.assertEqual(query_bytes("printer"), b"\x02\x01MG\x03")
        self.assertEqual(query_bytes("job", "00000"), b"\x02\x01\x0500000\x03")
        self.assertEqual(query_bytes("sensor-level"), b"\x02\x01SG\x03")

    def test_printer_status_buzzer_is_read_only(self) -> None:
        body = bytearray(30)
        body[0] = 0x01
        body[2] = 0x01
        body[8] = 0x02
        body[9] = 0x01
        body[29] = 0x00
        text = explain("printer", b"\x02" + bytes(body) + b"\x03")
        self.assertIn("direct thermal", text)
        self.assertIn("3 ips", text)
        self.assertIn("level 3", text)
        self.assertIn("gap", text)
        self.assertIn("buzzer: 00 (enabled)", text)
        self.assertIn("All-In-One", text)
        self.assertIn("IU", text)
        self.assertIn("CL", text)

    def test_empty_status_is_a_clear_timeout(self) -> None:
        text = explain("printer", b"")
        self.assertEqual(text, NO_RESPONSE)
        self.assertIn("Multi-Job Buffer", text)
        self.assertIn("Standard", text)
        self.assertIn("nothing came back", text)

    def test_bmp_round_trip_and_sato_blocks(self) -> None:
        rows = [[1] * 8] + [[0] * 8 for _ in range(7)]
        data = to_mono_bmp(MonoImage(8, 8, rows, False))
        parsed = parse_bmp(data)
        self.assertEqual(parsed.rows, rows)
        width, height, text, _note = bmp_to_sato_hex(data)
        self.assertEqual((width, height), (1, 1))
        self.assertEqual(text, "FF" + "00" * 7)
        frame_bytes, _note = store_sato(width, height, 1, text, "H", 1)
        self.assertIn(b"GIH001001001FF", frame_bytes)
        printed, _note = print_bmp(data, 100, 100, 1, {"width": 1248, "length": 3600})
        self.assertTrue(printed.startswith(b"\x1bA\x1bH0100\x1bV0100\x1bGM"))
        self.assertTrue(printed.endswith(b"\x1bQ1\x1bZ"))

    def test_delete_frame(self) -> None:
        frame_bytes, _note = delete_stored("G", 1, 1)
        self.assertEqual(frame_bytes, b"\x1bA\x1bCC1\x1b*G,001\x1bZ")

    def test_text_file_strips_line_breaks(self) -> None:
        raw = b"<ESC>A\n<ESC>TK\n<ESC>Z\n"
        self.assertEqual(prepare_file(raw, "auto"), b"\x1bA\x1bTK\x1bZ")


class ListenerTests(unittest.TestCase):
    def setUp(self) -> None:
        self._saved = {}
        for key in ("SATO_HOST", "SATO_PORT", "SATO_MODEL", "SATO_CONFIG", "SATO_TIMEOUT"):
            self._saved[key] = os.environ.get(key)
            os.environ.pop(key, None)
        self.stdin = sys_stdin()

    def tearDown(self) -> None:
        sys.stdin = self.stdin
        for key, value in self._saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def test_mock_listener_receives_exact_ip_frame(self) -> None:
        server = CaptureServer()
        try:
            out = io.StringIO()
            with redirect_stdout(out):
                code = main(
                    [
                        "--host",
                        "127.0.0.1",
                        "--port",
                        str(server.port),
                        "--timeout",
                        "2",
                        "--yes",
                        "set",
                        "ip",
                        "123.220.000.040",
                    ]
                )
            self.assertEqual(code, 0, out.getvalue())
            self.assertTrue(server.wait(1))
            self.assertEqual(server.payloads, [esc("W1123220000040")])
            self.assertIn("Factory Clear", out.getvalue())
            self.assertIn("sent ", out.getvalue())
        finally:
            server.close()

    def test_dry_run_does_not_connect(self) -> None:
        server = CaptureServer()
        try:
            out = io.StringIO()
            with redirect_stdout(out):
                code = main(
                    [
                        "--host",
                        "127.0.0.1",
                        "--port",
                        str(server.port),
                        "--dry-run",
                        "set",
                        "ip",
                        "192.168.1.50",
                    ]
                )
            self.assertEqual(code, 0)
            self.assertEqual(server.payloads, [])
            self.assertIn("dry-run: not sent", out.getvalue())
            self.assertIn("W1192168001050", out.getvalue())
        finally:
            server.close()

    def test_refuses_to_send_without_confirmation(self) -> None:
        server = CaptureServer()
        sys.stdin = io.StringIO("")
        try:
            out = io.StringIO()
            err = io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                code = main(
                    [
                        "--host",
                        "127.0.0.1",
                        "--port",
                        str(server.port),
                        "set",
                        "gateway",
                        "192.168.1.1",
                    ]
                )
            self.assertEqual(code, 2)
            self.assertEqual(server.payloads, [])
            self.assertIn("refusing", err.getvalue())
            self.assertIn("Factory Clear", out.getvalue())
        finally:
            server.close()

    def test_split_frames_use_separate_connections(self) -> None:
        server = CaptureServer()
        payload = b"\x1bA\x1bTK\x1bZ\x1bA\x1bTP2\x1bZ"
        try:
            with tempfile.NamedTemporaryFile(delete=False) as handle:
                handle.write(payload)
                path = handle.name
            out = io.StringIO()
            with redirect_stdout(out):
                code = main(
                    [
                        "--host",
                        "127.0.0.1",
                        "--port",
                        str(server.port),
                        "--yes",
                        "send-file",
                        path,
                        "--mode",
                        "binary",
                        "--split-frames",
                    ]
                )
            self.assertEqual(code, 0, out.getvalue())
            self.assertTrue(server.wait(2))
            self.assertEqual(server.payloads, [b"\x1bA\x1bTK\x1bZ", b"\x1bA\x1bTP2\x1bZ"])
        finally:
            server.close()
            os.unlink(path)

    def test_mixed_network_frame_is_refused(self) -> None:
        server = CaptureServer()
        try:
            with tempfile.NamedTemporaryFile(delete=False) as handle:
                handle.write(b"<ESC>A<ESC>W1192168001050<ESC>IG1<ESC>Z")
                path = handle.name
            err = io.StringIO()
            with redirect_stdout(io.StringIO()), redirect_stderr(err):
                code = main(
                    [
                        "--host",
                        "127.0.0.1",
                        "--port",
                        str(server.port),
                        "--yes",
                        "send-file",
                        path,
                    ]
                )
            self.assertEqual(code, 2)
            self.assertEqual(server.payloads, [])
            self.assertIn("network command", err.getvalue())
        finally:
            server.close()
            os.unlink(path)

    def test_query_timeout_message(self) -> None:
        server = CaptureServer(reply=b"")
        try:
            out = io.StringIO()
            with redirect_stdout(out):
                code = main(
                    [
                        "--host",
                        "127.0.0.1",
                        "--port",
                        str(server.port),
                        "--timeout",
                        "1",
                        "query",
                        "printer",
                    ]
                )
            self.assertEqual(code, 0)
            self.assertEqual(server.payloads, [b"\x02\x01MG\x03"])
            self.assertIn("No response before the timeout", out.getvalue())
            self.assertIn("Multi-Job Buffer", out.getvalue())
        finally:
            server.close()

    def test_query_decodes_a_reply(self) -> None:
        body = bytes([0x01]) + bytes(28) + bytes([0x01])
        server = CaptureServer(reply=b"\x02" + body + b"\x03")
        try:
            out = io.StringIO()
            with redirect_stdout(out):
                code = main(
                    [
                        "--host",
                        "127.0.0.1",
                        "--port",
                        str(server.port),
                        "--timeout",
                        "2",
                        "query",
                        "printer",
                    ]
                )
            self.assertEqual(code, 0, out.getvalue())
            self.assertIn("buzzer: 01 (disabled)", out.getvalue())
            self.assertIn("All-In-One", out.getvalue())
        finally:
            server.close()

    def test_client_object_matches_the_listener(self) -> None:
        server = CaptureServer()
        try:
            client = Client("127.0.0.1", server.port, "cg412", 2, False)
            client.send_frames([frame(b"TK")])
            self.assertTrue(server.wait(1))
            self.assertEqual(server.payloads, [b"\x1bA\x1bTK\x1bZ"])
        finally:
            server.close()


class ModelListTests(unittest.TestCase):
    def test_list_and_help_name_supported_and_unsupported_models(self) -> None:
        out = io.StringIO()
        with redirect_stdout(out):
            code = main(["list"])
        self.assertEqual(code, 0)
        text = out.getvalue()
        self.assertIn("CG412DT", text)
        self.assertIn("tested over LAN", text)
        self.assertIn("CG408TT", text)
        self.assertIn("same command set, untested", text)
        self.assertIn("CL408/412e", text)
        self.assertIn("CG208/212", text)
        self.assertIn("TG308/312", text)

        help_out = io.StringIO()
        with redirect_stdout(help_out):
            with self.assertRaises(SystemExit) as caught:
                main(["--help"])
        self.assertEqual(caught.exception.code, 0)
        self.assertIn("CG412DT", help_out.getvalue())
        self.assertIn("M8400RVe", help_out.getvalue())


class ReadmeTests(unittest.TestCase):
    def test_readme_lists_every_setting_syntax(self) -> None:
        text = (ROOT / "README.md").read_text(encoding="utf-8")
        for spec in SETTINGS.values():
            self.assertIn(spec.syntax, text, msg=spec.name)
        for phrase in (
            "All-In-One",
            "Factory Clear",
            "Multi-Job Buffer",
            "<ESC>IU",
            "<ESC>CL",
            "GPL-3.0",
            "not affiliated",
            "CG412DT",
            "tested over LAN",
            "same command set, untested",
            "CL408/412e",
            "CG208/212",
            "TG308/312",
            "docs/screenshots/main-menu.png",
        ):
            self.assertIn(phrase, text)


def sys_stdin():
    return sys.stdin


if __name__ == "__main__":
    unittest.main()
