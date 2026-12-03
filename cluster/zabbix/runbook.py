#!/usr/bin/env python3
"""Instrukcje postępowania przy alarmach Zabbixa (pole „opis” wyzwalaczy i e-maile).

provision.py wpisuje tekst do pola comments wyzwalacza o tej samej nazwie; szablon e-maila
dołącza go jako „Co zrobić”. Uruchomiony bezpośrednio wypisuje dokument Markdown:

    python3 cluster/zabbix/runbook.py > cluster/zabbix/RUNBOOK.md
    python3 cluster/zabbix/runbook.py --latex > docs/runbook-tabela.tex   # dodatek do dokumentacji
"""

RUNBOOK = {
    # --- DRBD -------------------------------------------------------------------------------
    "DRBD na {HOST.NAME}: replikacja niespójna lub zerwana": """\
Replikacja nie jest w stanie Connected z dyskami UpToDate/UpToDate. Sprawdź `cat /proc/drbd` na obu
węzłach. SyncSource/SyncTarget po powrocie węzła to normalna resynchronizacja (postęp na stronie
„Klaster”). WFConnection — partner niedostępny lub zerwany kabel 2,5G (`ip -br link show enp1s0`).
StandAlone — patrz alarm o split-brain.""",
    "DRBD na {HOST.NAME}: StandAlone — możliwy split-brain": """\
DRBD przestał się łączyć z partnerem; zwykle po split-brain. NIE promuj ręcznie żadnej strony.
1) `cat /proc/drbd` i `journalctl -k | grep -i split` na obu węzłach. 2) Ustal, który węzeł ma
właściwe dane (ten z usługą/VIP). 3) `pcs property set maintenance-mode=true`. 4) Na węźle do
odrzucenia: `drbdadm disconnect r0; drbdadm secondary r0; drbdadm connect --discard-my-data r0`,
na drugim (jeśli StandAlone): `drbdadm connect r0`. 5) Po resynchronizacji (UpToDate/UpToDate)
`pcs property set maintenance-mode=false`.""",
    "DRBD na {HOST.NAME}: system plików zajęty w ponad 80%": """\
Na `/mnt/drbd` zostało mniej niż 20% miejsca. Sprawdź `du -sh /mnt/drbd/*` na węźle Primary.
Przy kopiach restic: `restic forget --prune` lokalnie na węźle (klienci w trybie tylko-dopisywanie
nie usuwają starych kopii).""",
    "DRBD na {HOST.NAME}: system plików zajęty w ponad 90%": """\
Krytycznie mało miejsca na `/mnt/drbd` — przy zapełnieniu usługi przestaną zapisywać. Zwolnij miejsce
jak przy alarmie 80% albo powiększ wolumin (LVM `vg_cluster/lv_drbd` na obu węzłach, potem
`drbdadm resize r0` i `resize2fs /dev/drbd0` na Primary).""",
    # --- Corosync i QDevice -------------------------------------------------------------------
    "{HOST.NAME}: brak kworum Corosync": """\
Węzeł nie ma kworum: nie widzi partnera ani QDevice. Pacemaker zatrzymuje na nim zasoby, a węzeł
z kworum może go ogrodzić. Sprawdź `corosync-quorumtool -s`, `corosync-cfgtool -s` i
`corosync-qdevice-tool -s`; czy działa sieć LAN, kabel 2,5G i Raspberry Pi (192.168.0.12).""",
    "{HOST.NAME}: łącze Corosync 0 (LAN) rozłączone": """\
Corosync nie widzi partnera przez LAN; klaster działa dalej na łączu 1 (kabel 2,5G). Sprawdź uplink
eno1, przełącznik i `corosync-cfgtool -s`. Krótkie rozłączenie przy przebudowie drzewa RSTP
(np. po wpięciu kabla) jest znane i nieszkodliwe.""",
    "{HOST.NAME}: łącze Corosync 1 (kabel 2,5G) rozłączone": """\
Zerwany kabel bezpośredni (enp1s0): Corosync działa przez LAN, ale DRBD replikuje tylko tym kablem —
spodziewaj się też alarmu o replikacji. Sprawdź `ip -br link show enp1s0` na obu węzłach i kabel.""",
    "{HOST.NAME}: QDevice rozłączony od ponad minuty": """\
Węzeł nie ma połączenia z QNetd na Raspberry Pi (192.168.0.12:5403). Klaster działa, ale przy
kolejnej awarii (utrata łączności między węzłami) zabraknie trzeciego głosu. Sprawdź ping do Pi,
`corosync-qdevice-tool -s` i czy Pi ma zasilanie.""",
    # --- Pacemaker -----------------------------------------------------------------------------
    "{HOST.NAME}: Pacemaker nie działa": """\
Na węźle nie działa Pacemaker (zatrzymany ręcznie, awaria lub restart przez needrestart). Sprawdź
`systemctl status pacemaker corosync` i `journalctl -u pacemaker -n 50`. Start: `pcs cluster start`.""",
    "{HOST.NAME}: klaster w trybie konserwacji": """\
maintenance-mode=true: Pacemaker nie zarządza zasobami (nie przełączy ich przy awarii). Po pracach:
`pcs property set maintenance-mode=false`.""",
    "{HOST.NAME}: nieudane akcje zasobów w Pacemakerze": """\
W `pcs status` są „Failed Resource Actions”. Przeczytaj przyczynę (`pcs status --full`,
`journalctl -u pacemaker`), usuń ją, potem `pcs resource cleanup`.""",
    "{HOST.NAME}: nie wszystkie węzły online w Pacemakerze": """\
Jeden węzeł jest offline albo w standby (`pcs status`). Jeśli to nie planowane prace, sprawdź
zasilanie i sieć węzła; po ogrodzeniu węzeł zostaje wyłączony — włącz go panelem (`on`).""",
    "{HOST.NAME}: zasoby zablokowane lub w stanie awarii": """\
Pacemaker oznaczył zasób jako zablokowany (np. nieudany stop bez możliwości ogrodzenia) albo
w awarii — sam go nie naprawi. `pcs status --full`, przyczyna w `journalctl -u pacemaker`; po
usunięciu przyczyny `pcs resource cleanup <zasób>`. Nie restartuj klastra na ślepo — przy
zablokowanym stopie zasób może nadal działać.""",
    "{HOST.NAME}: zasoby niezarządzane poza trybem konserwacji": """\
Zasób ma `is-managed=false` (np. po `pcs resource unmanage`) — Pacemaker go nie przeniesie przy
awarii. Po pracach: `pcs resource manage <zasób>`.""",
    "{HOST.NAME}: łącze Corosync 0 (LAN) chwilowo się zerwało": """\
Licznik zerwań łącza LAN wzrósł — łącze zniknęło na chwilę krótszą niż okres zbieracza (np. przy
przebudowie drzewa RSTP po wpięciu kabla). Klaster działał na łączu 1. Powtarzające się zerwania:
sprawdź kabel, port przełącznika i `corosync-cmapctl -m stats | grep link0`.""",
    "{HOST.NAME}: łącze Corosync 1 (kabel 2,5G) chwilowo się zerwało": """\
Licznik zerwań kabla 2,5G wzrósł — krótka utrata łącza bezpośredniego (DRBD mogło się rozłączyć
i zsynchronizować). Powtarzające się zerwania: kabel i karty enp1s0 (`ethtool enp1s0`).""",
    "{HOST.NAME}: niepełna łączność LAN (pingd)": """\
Węzeł nie pinguje routera lub przełącznika (zasób ping_lan). Reguła pingd przenosi usługę na węzeł
z lepszą łącznością. Sprawdź `attrd_updater -Q -n pingd -A` i drogę do 192.168.0.1 i 192.168.0.3.""",
    # --- STONITH -------------------------------------------------------------------------------
    "{HOST.NAME}: nie wszystkie zasoby ogradzające działają": """\
Oba węzły są online, ale któryś zasób fence_nodeN jest zatrzymany — tego węzła nie da się teraz
ogrodzić, więc przy jego awarii usługa się nie przeniesie. `pcs status` (sekcja stonith), przyczyna
w `pcs status --full`; zwykle urządzenie ESP32 nie odpowiada na monitor. Po naprawie zasób
startuje sam po 2 min (`failure-timeout`); od razu: `pcs resource cleanup fence_nodeN`.""",
    "{HOST.NAME}: STONITH wyłączony": """\
stonith-enabled=false — klaster nie ogrodzi węzła przy awarii i może uruchomić usługę na dwóch
węzłach naraz. Przywróć: `pcs property set stonith-enabled=true`.""",
    "STONITH: ogrodzono węzeł (historia na {HOST.NAME})": """\
Klaster wyłączył węzeł przez ESP32 (opis w danych operacyjnych). Ustal przyczynę: `cluster/timeline.sh`
na ocalałym węźle dla okna zdarzenia, `stonith_admin --history '*' --verbose`. Włącz ogrodzony węzeł (panel
`on`), sprawdź resynchronizację DRBD i `pcs status`.""",
    # --- sieć ----------------------------------------------------------------------------------
    "{HOST.NAME}: awaria uplinku eno1 — ruch przez sąsiada (VLAN 100)": """\
Węzeł stracił własny uplink do przełącznika; ruch LAN idzie przez sąsiada kablem 2,5G (RSTP).
Usługa działa. Sprawdź kabel i port eno1 (`ip -br link show eno1`, `ovs-appctl rstp/show br0`).""",
    "{HOST.NAME}: zbieracz stanu klastra nie aktualizuje danych": """\
Migawka /run/cluster-state/metrics jest starsza niż 90 s — dane klastra z tego węzła są nieaktualne.
`systemctl status cluster-state`, `journalctl -u cluster-state -n 20`; restart: `systemctl restart
cluster-state`.""",
    "{HOST.NAME}: zapora węzła nie jest wczytana": """\
Tabela nftables `inet klaster` nie istnieje od 5 minut — węzeł przyjmuje ruch z całego LAN (pcsd,
SSH). `systemctl status nftables-klaster`; wczytanie: `systemctl restart nftables-klaster`.
Jeśli zapora została zdjęta celowo (np. awaryjne wycofanie po zmianie reguł), sprawdź
`/etc/nftables-klaster.nft` (`nft -c -f`) i wczytaj ją ponownie.""",
    # --- widok zbiorczy ------------------------------------------------------------------------
    "Klaster: usługa nie działa na żadnym węźle (brak VIP)": """\
Żaden węzeł nie ma adresu VIP — usługa niedostępna. `pcs status` na działającym węźle: czy DRBD jest
Promoted, czy DRBD_FS i ClusterVIP działają, czy nie ma nieudanych akcji lub braku kworum. Częsta
przyczyna po zmianach sieci: `netplan apply` usunął VIP — `pcs resource cleanup ClusterVIP`.""",
    "Klaster: żaden węzeł nie ma DRBD w roli Promoted": """\
Żaden węzeł nie jest Primary, więc system plików i usługa nie działają. Sprawdź `pcs status`,
`cat /proc/drbd` (Outdated/Inconsistent? StandAlone?) i ograniczenia fencingu DRBD
(`pcs constraint | grep drbd-fence`).""",
    "Klaster: brak świeżych danych z obu węzłów": """\
Zabbix nie dostaje migawek z żadnego węzła: oba węzły wyłączone, VM z Zabbixem odcięta od LAN
labu (PC, kabel do S1 `Gi1/0/8`, mostek `br0`) lub awaria agentów. Sprawdź ping 192.168.0.10/.11
z PC, `bridge link show` na PC i `systemctl status zabbix-agent2 cluster-state` na węzłach.""",
    "Klaster: węzły widzą różne DC (rozbieżny widok klastra)": """\
Węzły od minuty widzą innego koordynatora — możliwy podział klastra. Sprawdź `crm_mon -1` i
`corosync-quorumtool -s` na OBU węzłach; węzeł bez kworum powinien zostać ogrodzony. Nie wykonuj
ręcznie akcji na zasobach, dopóki stan się nie wyjaśni.""",
    "Klaster: węzły widzą różne położenie VIP (rozbieżny widok klastra)": """\
Węzły od minuty widzą adres VIP w różnych miejscach — możliwy podział klastra albo VIP na dwóch
węzłach. `ip -br addr show br0` na obu węzłach, `crm_mon -1`, `corosync-quorumtool -s`.""",
    "Klaster: węzły mają różne wersje jądra": """\
Węzły pracują na różnych jądrach (zwykle jeden nie został zrestartowany po aktualizacji —
`/var/run/reboot-required`). Restart kontrolowany: `pcs node standby nodeN` → `reboot` →
`pcs node unstandby nodeN`.""",
    "Klaster: węzły mają różne wersje modułu DRBD": """\
Różne wersje modułu DRBD mogą nie współpracować przy replikacji. Wyrównaj jądra/moduły (restart
kontrolowany węzła ze starszą wersją).""",
    # --- ESP32 ---------------------------------------------------------------------------------
    "ESP32: brak odpowiedzi API /status od 2 minut": """\
Urządzenie STONITH nie odpowiada — klaster nie zdoła ogrodzić węzła. Sprawdź zasilanie USB i kabel
sieciowy ESP32, ping 192.168.0.20, log na porcie szeregowym. Do czasu naprawy przełączenie usługi
po awarii węzła się nie odbędzie.""",
    "ESP32: brak linku Ethernet": """\
Moduł W5500 zgłasza brak linku — kabel lub port przełącznika (Gi1/0/6). Firmware sam próbuje
odzyskać połączenie.""",
    "ESP32: urządzenie zrestartowało się": """\
Czas pracy ESP32 spadł — restart (zasilanie, watchdog). Impuls w toku przy restarcie jest przerywany
(kierunek bezpieczny). Sprawdź log na porcie szeregowym, jeśli restarty się powtarzają.""",
    "ESP32: przekaźnik wciśnięty dłużej niż minutę (K1)": """\
Przekaźnik K1 (node1) jest załączony ponad minutę — przy działającym bezpieczniku (10 s) nie powinno
się to zdarzyć. Odłącz zasilanie ESP32 i sprawdź przekaźnik, zanim przycisk zasilania node1
zostanie uszkodzony lub węzeł wyłączony.""",
    "ESP32: przekaźnik wciśnięty dłużej niż minutę (K2)": """\
Przekaźnik K2 (node2) jest załączony ponad minutę — jak dla K1: odłącz zasilanie ESP32 i sprawdź
przekaźnik.""",
    "ESP32: wykonano impuls na kanale 1 (node1)": """\
Informacja: wykonano impuls dla node1 (panel, agent albo ogrodzenie). Przy ogrodzeniu pojawi się
też alarm „ogrodzono węzeł”.""",
    "ESP32: wykonano impuls na kanale 2 (node2)": """\
Informacja: wykonano impuls dla node2 (panel, agent albo ogrodzenie).""",
    # --- QDevice i usługi ----------------------------------------------------------------------
    "QNetd: port 5403 niedostępny od minuty": """\
Serwer Zabbix nie łączy się z QNetd na Raspberry Pi. Sprawdź zasilanie i sieć Pi; usługa
`corosync-qnetd` na Pi (dane logowania do Pi nie są znane — może być potrzebny reset przez kartę SD).""",
    "NAS: NFS niedostępny od minuty": """\
Port NFS na VIP nie odpowiada. `pcs status` (grupa g_nas), `showmount -e 192.168.0.50`,
`journalctl -u nfs-server` na węźle z VIP.""",
    "NAS: Samba niedostępna od minuty": """\
Port SMB na VIP nie odpowiada. `pcs status` (zasób nas_samba), `systemctl status smbd` na węźle z VIP.""",
    "NAS: serwer kopii restic niedostępny od minuty": """\
Serwer kopii restic na VIP:8000 nie odpowiada. `pcs status` (zasób nas_restic),
`journalctl -u restic-rest` na węźle z VIP.""",
    # --- usługa OT (cluster/services/ot/) --------------------------------------------------------
    "Usługa OT: broker MQTT (TCP 1883) niedostępny od minuty": """\
Port brokera Mosquitto na VIP nie odpowiada: urządzenia nie mogą wysyłać pomiarów (bufor
store-and-forward trzyma je do powrotu). `pcs status` (grupa g_ot, zasób ot_mosquitto),
`systemctl status mosquitto` i `journalctl -u mosquitto -n 30` na węźle z VIP; zapora węzła
(`nft list chain inet klaster input`) musi przepuszczać 1883 na VIP. W trakcie przełączenia alarm
jest oczekiwany i gaśnie sam.""",
    "Usługa OT: PostgreSQL (TCP 5432) niedostępny od minuty": """\
Port historiana na VIP nie odpowiada: kolektor nie zapisuje (wiadomości czekają w kolejce brokera),
sonda i Zabbix nie odczytają danych. `pcs status` (zasób ot_pgsql), `pg_lsclusters`,
`journalctl -u postgresql@18-main -n 30` na węźle z VIP; `listen_addresses` musi obejmować VIP.""",
    "Usługa OT: brak nowych pomiarów od 2 minut": """\
Przez 2 minuty historian nie dostał żadnego pomiaru (albo zapytanie Zabbixa do bazy nie działa).
Gdy symulator `tools/ot_sim.py` nie jest uruchomiony, to stan normalny — alarm nie wchodzi do SLA.
W trakcie serii: `pcs status` (ot_collector), `journalctl -u ot-collector -n 30` na węźle z VIP;
porty 1883/5432 (osobne alarmy); `psql -h 192.168.0.50 -U historian -c 'SELECT * FROM ot_tempo'`
ze stacji. Pozycja nieobsługiwana w Zabbixie = problem z ODBC lub hasłem roli historian
(/root/ot-historian-password na VM, `install-odbc.sh`).""",
    "Usługa OT: opóźnienie zapisu pomiarów powyżej 30 s": """\
Pomiary trafiają do bazy ponad 30 s po zmierzeniu: urządzenia dosyłają zaległości z buforów
(po przełączeniu lub przerwie sieci) albo kolektor nie nadąża. Po przełączeniu alarm powinien
zgasnąć w ciągu minut (czas opróżniania widać na wykresie strony „Usługa OT”). Jeśli opóźnienie
rośnie przy działającej usłudze: `journalctl -u ot-collector`, obciążenie węzła (strona „Węzły”),
`SELECT * FROM ot_tempo`.""",
}


def markdown():
    lines = ["# Co robić przy alarmach Zabbixa", "",
             "Wygenerowane z `cluster/zabbix/runbook.py` (ten sam tekst jest w opisie wyzwalaczy",
             "i w e-mailach jako „Co zrobić”). `{HOST.NAME}` to węzeł, którego dotyczy alarm.", ""]
    for name, text in RUNBOOK.items():
        lines += [f"## {name}", "", text, ""]
    return "\n".join(lines)


def latex():
    """Dodatek do dokumentacji LaTeX: tabela longtable; kod w `…` jako \\kod{…}."""
    import re

    def text(fragment):
        for char, repl in (("\\", r"\textbackslash{}"), ("&", r"\&"), ("%", r"\%"), ("$", r"\$"),
                           ("#", r"\#"), ("_", r"\_"), ("{", r"\{"), ("}", r"\}"), ("~", r"\textasciitilde{}"),
                           ("^", r"\textasciicircum{}"), ("→", r"$\rightarrow$"), ("…", r"\dots{}")):
            fragment = fragment.replace(char, repl)
        return fragment

    def cell(value):
        parts = re.split(r"`([^`]*)`", value.replace("\n", " "))
        return "".join(text(p) if i % 2 == 0 else r"\kod{" + p + "}" for i, p in enumerate(parts))

    rows = [r"\begin{longtable}{@{}P{4.3cm} P{11.4cm}@{}}",
            r"\caption{Instrukcje postępowania przy alarmach (\texttt{cluster/zabbix/runbook.py})}\label{tab:runbook}\\",
            r"\toprule \textbf{Alarm} & \textbf{Co zrobić}\\ \midrule \endfirsthead",
            r"\toprule \textbf{Alarm} & \textbf{Co zrobić}\\ \midrule \endhead",
            r"\bottomrule \endfoot"]
    for name, value in RUNBOOK.items():
        rows.append(f"{text(name.replace('{HOST.NAME}', 'nodeN'))} & {cell(value)}\\\\")
    rows.append(r"\end{longtable}")
    return "\n".join(rows)


if __name__ == "__main__":
    import sys
    print(latex() if "--latex" in sys.argv else markdown())
