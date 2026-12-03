# Surowy dziennik sondy z testów T1–T8 (4.10.2026)

`failover-probe-20261004.txt` to niezmienione wyjście `tools/failover_probe.py` uruchomionej na
stacji administratora (ping co 0,2 s, próg 0,5 s; cele: VIP 192.168.0.50, node1, node2).
Rozszerzenie `.txt` zamiast `.log`, bo `.gitignore` wyklucza pliki `*.log`. Wiersze
`-> Zabbix: processed…` to potwierdzenia wysyłki wyniku do pozycji trapper w Zabbixie.

Plik powstał 3.10.2026 o 15:34, ostatni wpis jest z 8.10.2026 o 20:23. Dziennik nie zapisuje dat,
tylko godziny: wpisy od 11:06 do 15:00 są z 4.10.2026. Wyniki zbiorcze w
dokumentacji LaTeX (tabela `tab:testy2`).

| Godzina (4.10) | Cel i przerwa | Zdarzenie |
|---|---|---|
| — (3.10 15:34 – 4.10 11:06) | brak przerw > 0,5 s | w tym test stabilności 8 h (00:03–08:03) |
| 11:06:24 | VIP 1,23 s | **T1**: node2 (aktywny) → standby, usługa na node1 (`rolling-restart --upgrade`) |
| 11:08:35–11:09:34 | node2 27,45 + 30,56 s | restart node2 na nowe jądro |
| 11:09:03 | node1 30,70 s, VIP 42,22 s | incydent przy starcie node2 (przebudowa RSTP), opisany w raporcie, poprawiony |
| 11:28:41 | VIP 2,07 s | **T1** w drugą stronę: node1 → standby, usługa na node2 |
| 11:31:03 | node1 59,47 s | restart node1 na nowe jądro; VIP bez przerwy |
| 13:20 | brak przerwy | **T2**: wyjęcie kabla 2,5 GbE, Corosync na LAN po 0,67 s |
| 13:25:38 | node2 0,61 s, VIP 0,62 s | **T3**: wyjęcie `eno1` z node2 (aktywnego), ruch przez sąsiada (RSTP) |
| 13:30–13:32 | brak przerwy | **T5**: odłączenie QDevice |
| 13:35:54 | wszystkie cele 166,9 s | **T7**: wyłączenie przełącznika S1 — stacja też traci LAN, więc sonda mierzy czas awarii przełącznika, nie przerwę usługi |
| 13:48:32 | wszystkie cele 180,1 s | **T7**, powtórka po poprawkach |
| 14:00:35 | VIP 24,37 s; node2 99,62 + 1,66 s | **T4**: awaria jądra node2 (aktywnego); node2 ogrodzony i uruchomiony ponownie |
| 14:24:02 | VIP 251,19 s; node1 323,89 s | **T6**: awaria node1 przy wyłączonym ESP32; usługa rusza po powrocie ESP32 |
| 14:39:14 | node2 0,61 s | **T8**, krok 1: wyjęcie `eno1` z node2 |
| 14:39:19 | VIP 22,87 s; node2 107,13 s | **T8**, krok 2: wyjęcie kabla 2,5 GbE — izolacja node2, ogrodzenie 11,2 s |
| 14:54:57 | wszystkie cele 306,8 s | **T7**, druga powtórka (14:55–15:00) |

Wpisy po 15:00 nie są pomiarami klastra:

| Wpis | Interpretacja |
|---|---|
| 16:28:02 → 21:15:40, 276 457 s | 4.10 → 7.10: sonda wstrzymana (uśpiona stacja); utraconych tylko 19 prób |
| 21:49:44, 0,84 s, 0 utraconych | 7.10: krótkie zawieszenie po stronie stacji, wszystkie cele jednocześnie |
| 22:30:15 → 20:23:34, 78 799 s | 7.10 → 8.10: ponownie uśpiona stacja; ostatni wpis w pliku |

Na stacji nie znaleziono: dzienników `write_probe.py` z T8 (RPO = 0, 731/731 zapisów, wynik w raporcie)
ani wyjścia `cluster/timeline.sh` (stan z 20.10.2026).
