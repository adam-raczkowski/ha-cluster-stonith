# -*- coding: utf-8 -*-
"""Panel urządzenia STONITH dla stacji administratora (PySide6).

Ręczne impulsy on/off przez API ESP32 i stan węzłów na podstawie pinga,
z odliczaniem do następnego pingu. Stan przekaźników i trwające impulsy
pochodzą z GET /status, więc widać też impulsy wysłane przez Pacemakera.

Stan klastra (Pacemaker, kworum Corosync, QDevice, DRBD) i akcje klastra
(standby, zatrzymanie/uruchomienie, zamknięcie systemu, ogrodzenie, tryb
konserwacji, czyszczenie błędów) idą przez SSH kluczem z wymuszonym poleceniem:
na węzłach działa wyłącznie cluster/cluster-panel z zamkniętą listą akcji
(README — „Panel GUI”). Bez klucza ta część jest pusta.

Zasady jak w agencie fence_esp32: POST nie jest ponawiany w ciemno, a „on”
trafia do urządzenia tylko wtedy, gdy węzeł nie odpowiada na ping — krótkie
wciśnięcie działającego komputera może go wyłączyć (HandlePowerKey w logind).

Moduły: device (ESP32, ping, token), cluster (SSH, parsery, ocena), gui (okno),
config (plik ustawień), app (uruchomienie), fmt (kolory i tekst).
"""

__version__ = "1.0.0"
