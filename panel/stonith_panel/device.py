# -*- coding: utf-8 -*-
"""Urządzenie STONITH (API firmware ESP32), ping węzłów i odczyt tokenu.

Wywołania są blokujące — okno uruchamia je w wątkach (gui.Dispatcher).
"""

import http.client
import json
import re
import shutil
import subprocess
import urllib.error
import urllib.request
from pathlib import Path

HTTP_TIMEOUT_S = 3.0

TOKEN_DEFINE_RE = re.compile(r'^#define\s+STONITH_AUTH_TOKEN\s+"([^"]*)"', re.MULTILINE)
RTT_RE = re.compile(r"= [\d.]+/([\d.]+)/")


class DeviceError(Exception):
    pass


class Device:
    """Klient API firmware (src/http_api.cpp)."""

    def __init__(self, host, port, token):
        self.host = host
        self.base_url = "http://%s:%d" % ("[%s]" % host if ":" in host else host, port)
        self.token = token
        # bez serwerów proxy ze zmiennych środowiskowych — tylko bezpośrednio do urządzenia
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def request(self, method, path):
        """Zwraca (kod HTTP, JSON albo None). Brak odpowiedzi → DeviceError."""
        request = urllib.request.Request(self.base_url + path, method=method,
                                         headers={"X-Auth-Token": self.token},
                                         data=b"" if method == "POST" else None)
        try:
            with self.opener.open(request, timeout=HTTP_TIMEOUT_S) as response:
                code, body = response.status, response.read()
        except urllib.error.HTTPError as error:
            with error:  # odpowiedź z kodem błędu też trzeba zamknąć
                code, body = error.code, error.read()
        except urllib.error.URLError as error:
            raise DeviceError("brak połączenia (%s)" % error.reason)
        except (OSError, http.client.HTTPException) as error:
            raise DeviceError("brak odpowiedzi (%s)" % (str(error) or error.__class__.__name__))
        try:
            data = json.loads(body.decode("utf-8")) if body else None
        except (ValueError, UnicodeDecodeError):
            data = None
        return code, data

    def status(self):
        code, data = self.request("GET", "/status")
        if code == 401:
            raise DeviceError("urządzenie odrzuciło token (HTTP 401)")
        if code != 200 or not isinstance(data, dict) or not isinstance(data.get("nodes"), list):
            raise DeviceError("nieoczekiwana odpowiedź GET /status (HTTP %d)" % code)
        return data

    def action(self, action, node):
        return self.request("POST", "/%s?node=%d" % (action, node))


def ping(address):
    """Jeden ping. Zwraca (True | False | None, opis): odpowiada / brak odpowiedzi / błąd."""
    path = shutil.which("ping")
    if path is None:
        return None, "nie znaleziono programu ping"
    try:
        result = subprocess.run([path, "-n", "-q", "-c", "1", "-W", "1", address],
                                stdin=subprocess.DEVNULL, capture_output=True, text=True,
                                timeout=5)
    except (OSError, subprocess.TimeoutExpired) as error:
        return None, str(error)
    if result.returncode == 0:
        match = RTT_RE.search(result.stdout)
        return True, ("%s ms" % match.group(1).replace(".", ",")) if match else ""
    if result.returncode == 1:
        return False, ""
    lines = result.stderr.strip().splitlines()
    return None, lines[0] if lines else "kod wyjścia %d" % result.returncode


def read_token(path):
    """Token z include/secrets.h (#define STONITH_AUTH_TOKEN) albo z pliku z samym tokenem."""
    text = Path(path).read_text(encoding="utf-8")
    match = TOKEN_DEFINE_RE.search(text)
    token = match.group(1) if match else text.strip()
    if not token or any(not "\x21" <= c <= "\x7e" for c in token):
        raise ValueError("w %s nie ma poprawnego tokenu" % path)
    return token
