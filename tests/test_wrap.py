# SPDX-License-Identifier: GPL-3.0-or-later
"""Word wrap used by the terminal menu."""

from __future__ import annotations

import unittest

from sato_config.commands import build_setting, danger_message
from sato_config.sbpl import frame, preview
from sato_config.tui import layout_screen, wrap_text


class WrapTests(unittest.TestCase):
    def test_prose_wraps_at_80_and_60_without_dropping_words(self) -> None:
        built = build_setting("ip", "192.168.1.50", "cg412")
        text = built.detail + "\n\n" + danger_message("network")
        for width in (80, 60, 40):
            lines = wrap_text(text, width)
            self.assertTrue(lines)
            self.assertTrue(all(len(line) <= width for line in lines), lines)
            joined = " ".join(line for line in lines if line)
            self.assertIn("Default in the manual is", joined)
            self.assertIn("Factory Clear / All Clear", joined)
            self.assertIn("000000000000", joined)

    def test_narrower_width_reflows_the_same_words(self) -> None:
        text = "Default in the manual is 000000000000. Takes effect after reboot."
        wide = [line for line in wrap_text(text, 80) if line]
        narrow = [line for line in wrap_text(text, 60) if line]
        self.assertGreater(len(narrow), len(wide))
        self.assertEqual(" ".join(wide), " ".join(narrow))

    def test_hex_wraps_on_byte_groups(self) -> None:
        payload = frame(b"W1192168001050")
        rendered = preview(payload)
        hex_line = next(line for line in rendered.splitlines() if line.startswith("hex:"))
        expected = "".join(token for token in hex_line.split() if token != "hex:")
        lines = wrap_text(hex_line, 24)
        self.assertTrue(all(len(line) <= 24 for line in lines), lines)
        collected = []
        for line in lines:
            for token in line.split():
                if token == "hex:":
                    continue
                self.assertEqual(len(token), 2, token)
                int(token, 16)
                collected.append(token)
        self.assertEqual("".join(collected), expected)

    def test_long_token_is_split_and_kept(self) -> None:
        self.assertEqual(wrap_text("ABCDEFGHIJ", 4), ["ABCD", "EFGH", "IJ"])
        self.assertEqual("".join(wrap_text("ABCDEFGHIJ", 4)), "ABCDEFGHIJ")

    def test_blank_lines_stay_blank(self) -> None:
        self.assertEqual(wrap_text("alpha\n\nbeta", 20), ["alpha", "", "beta"])

    def test_preview_title_stays_at_the_top(self) -> None:
        built = build_setting("ip", "192.168.1.50", "cg412")
        body = preview(built.frames[0]) + "\n" + built.detail
        title, lines = layout_screen("IP address", body, 60)
        self.assertEqual(title, ["IP address"])
        self.assertTrue(all(len(line) <= 60 for line in lines))
        self.assertIn("Default in the manual is", " ".join(lines))
        self.assertTrue(any(line.startswith("length:") for line in lines))
