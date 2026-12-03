// Szablon pliku z tokenem uwierzytelniającym API urządzenia STONITH.
//
// 1. Skopiuj ten plik jako include/secrets.h (jest w .gitignore).
// 2. Wygeneruj losowy token, np.:  openssl rand -hex 32
// 3. Wpisz go poniżej. Ten sam token trafi na węzły do /etc/fence_esp32/token.
//
// Wymagania (sprawdzane podczas kompilacji): co najmniej 32 znaki,
// wyłącznie drukowalne znaki ASCII bez spacji.
#pragma once

#define STONITH_AUTH_TOKEN "ZMIEN_MNIE_wygeneruj_przez_openssl_rand_hex_32"
