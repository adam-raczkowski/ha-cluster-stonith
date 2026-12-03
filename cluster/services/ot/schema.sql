-- Schemat historiana usługi OT (baza „historian”, właściciel: rola historian).
-- Uruchamia init-data.sh jako postgres: psql -d historian -f schema.sql (idempotentny).
SET ROLE historian;

-- Każda odebrana wiadomość to osobny wiersz: BEZ unikalności (urzadzenie, seq), bo powtórzenia
-- (wysłane ponownie po wznowieniu połączenia, flaga DUP) mają być policzalne (ot_probe.py).
CREATE TABLE IF NOT EXISTS pomiary (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    seria       text        NOT NULL,   -- identyfikator uruchomienia symulatora
    urzadzenie  text        NOT NULL,   -- np. plc0001
    seq         bigint      NOT NULL,   -- numer sekwencyjny pomiaru w urządzeniu
    czas        timestamptz NOT NULL,   -- czas pomiaru (zegar urządzenia)
    odebrano    timestamptz NOT NULL DEFAULT now(),  -- czas zapisu w historianie
    temperatura real,
    cisnienie   real,
    przeplyw    real
);
CREATE INDEX IF NOT EXISTS pomiary_seria_urzadzenie_seq ON pomiary (seria, urzadzenie, seq);
CREATE INDEX IF NOT EXISTS pomiary_odebrano ON pomiary (odebrano);
CREATE INDEX IF NOT EXISTS pomiary_urzadzenie_odebrano ON pomiary (urzadzenie, odebrano DESC);

-- Widoki dla Zabbixa (zapytania ODBC z serwera przez VIP, cluster/zabbix/provision.py) i do podglądu.
-- Tempo i opóźnienie z ostatniej minuty: po przełączeniu opóźnienie rośnie (zaległości
-- w buforach urządzeń i w kolejce brokera), a potem wraca do zera — czas opróżniania.
CREATE OR REPLACE VIEW ot_tempo AS
SELECT count(*)                                              AS pomiarow_na_minute,
       count(DISTINCT urzadzenie)                            AS urzadzen,
       coalesce(extract(epoch FROM max(odebrano - czas)), 0) AS max_opoznienie_s,
       coalesce(extract(epoch FROM avg(odebrano - czas)), 0) AS srednie_opoznienie_s
FROM pomiary
WHERE odebrano > now() - interval '1 minute';

-- Ostatni pomiar każdego urządzenia (wykresy procesu).
CREATE OR REPLACE VIEW ot_ostatnie AS
SELECT DISTINCT ON (urzadzenie) urzadzenie, czas, odebrano, temperatura, cisnienie, przeplyw
FROM pomiary
ORDER BY urzadzenie, odebrano DESC;

-- Podsumowanie serii: liczba wierszy, pomiarów różnych i powtórzeń.
CREATE OR REPLACE VIEW ot_serie AS
SELECT seria,
       count(*)                                   AS wierszy,
       count(DISTINCT (urzadzenie, seq))          AS pomiarow,
       count(*) - count(DISTINCT (urzadzenie, seq)) AS powtorzen,
       count(DISTINCT urzadzenie)                 AS urzadzen,
       min(odebrano)                              AS od,
       max(odebrano)                              AS "do"
FROM pomiary
GROUP BY seria
ORDER BY min(odebrano);
