#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Panel STONITH uruchamiany prosto z repozytorium, bez instalacji.

Kod panelu jest w panel/stonith_panel/, a zainstalowana aplikacja to polecenie
stonith-panel (README — „Panel GUI”). Opcje i plik ustawień są te same:

    python3 tools/stonith_gui.py
    # z symulatorem (python3 tools/fake_esp32.py --port 8080 --token sekret):
    python3 tools/stonith_gui.py --device 127.0.0.1 --port 8080 \
        --token-file plik_z_tokenem --node1 127.0.0.1 --node2 192.0.2.1
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "panel"))

from stonith_panel.app import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
