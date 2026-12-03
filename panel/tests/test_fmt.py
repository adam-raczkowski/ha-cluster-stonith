# -*- coding: utf-8 -*-
"""Testy modułu fmt: kolory stanów i funkcje tekstowe."""

import re
import unittest

import support  # noqa: F401 — ustawia ścieżki do testowanego pakietu
from stonith_panel import fmt


class FormatDurationTest(unittest.TestCase):
    def test_seconds(self):
        self.assertEqual(fmt.format_duration(0), "0 s")
        self.assertEqual(fmt.format_duration(999), "0 s")
        self.assertEqual(fmt.format_duration(1000), "1 s")
        self.assertEqual(fmt.format_duration(59999), "59 s")

    def test_minutes(self):
        self.assertEqual(fmt.format_duration(60000), "1 min")
        self.assertEqual(fmt.format_duration(3599999), "59 min")

    def test_hours(self):
        self.assertEqual(fmt.format_duration(3600000), "1 h 0 min")
        self.assertEqual(fmt.format_duration(5400000), "1 h 30 min")
        self.assertEqual(fmt.format_duration(100 * 3600000 + 59 * 60000), "100 h 59 min")

    def test_fractional_milliseconds(self):
        # okno dodaje do uptime_ms wiek odczytu w sekundach × 1000 — liczbę zmiennoprzecinkową
        self.assertEqual(fmt.format_duration(1500.7), "1 s")
        self.assertEqual(fmt.format_duration(61234.5), "1 min")


class MarkupTest(unittest.TestCase):
    def test_colors_are_hex(self):
        for color in (fmt.COLOR_ON, fmt.COLOR_OFF, fmt.COLOR_UNKNOWN):
            self.assertRegex(color, r"^#[0-9a-f]{6}$")
        self.assertEqual(len({fmt.COLOR_ON, fmt.COLOR_OFF, fmt.COLOR_UNKNOWN}), 3)

    def test_dot(self):
        self.assertEqual(fmt.dot("#123456"), '<span style="color:#123456">●</span>')

    def test_colored_escapes_html(self):
        # tekst pochodzi m.in. z wyjścia poleceń na węzłach — nie może stać się znacznikiem
        text = fmt.colored("#123456", '<b>x</b> & "y"')
        self.assertEqual(text, '<span style="color:#123456">&lt;b&gt;x&lt;/b&gt; &amp; '
                               '&quot;y&quot;</span>')
        self.assertEqual(len(re.findall(r"<[^>]+>", text)), 2)  # tylko własny <span>…</span>

    def test_colored_plain(self):
        self.assertEqual(fmt.colored("#000000", "online, DC"),
                         '<span style="color:#000000">online, DC</span>')


class FirstLineTest(unittest.TestCase):
    def test_skips_blank_lines_and_strips(self):
        self.assertEqual(fmt.first_line("\n\n   pierwszy  \ndrugi\n"), "pierwszy")

    def test_empty(self):
        self.assertEqual(fmt.first_line(""), "brak odpowiedzi")
        self.assertEqual(fmt.first_line(" \n\t\n"), "brak odpowiedzi")

    def test_limit(self):
        self.assertEqual(fmt.first_line("x" * 200), "x" * 90)
        self.assertEqual(fmt.first_line("abcdef", limit=3), "abc")


if __name__ == "__main__":
    unittest.main()
