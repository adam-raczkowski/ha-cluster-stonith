# -*- coding: utf-8 -*-
"""Kolory stanów i drobne funkcje tekstowe wspólne dla modułów panelu."""

import html

COLOR_ON = "#2e9d4a"
COLOR_OFF = "#d0453a"
COLOR_UNKNOWN = "#c98a00"


def format_duration(ms):
    seconds = int(ms // 1000)
    if seconds < 60:
        return "%d s" % seconds
    minutes = seconds // 60
    if minutes < 60:
        return "%d min" % minutes
    return "%d h %d min" % (minutes // 60, minutes % 60)


def dot(color):
    return '<span style="color:%s">●</span>' % color


def colored(color, text):
    return '<span style="color:%s">%s</span>' % (color, html.escape(text))


def first_line(text, limit=90):
    lines = [line.strip() for line in text.strip().splitlines() if line.strip()]
    return (lines[0][:limit] if lines else "brak odpowiedzi")
