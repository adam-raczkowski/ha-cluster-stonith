// API HTTP (port 80) — patrz README, sekcja „API”.
#pragma once

void httpBegin();
void httpLoop();
// Ponowne otwarcie gniazda nasłuchującego po reinicjalizacji W5500.
void httpRestart();
