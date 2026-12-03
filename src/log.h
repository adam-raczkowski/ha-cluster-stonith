// Log na porcie szeregowym (115200 bd) ze znacznikiem czasu od startu w ms.
#pragma once

#include <stdint.h>

void logInit();

// Czas od startu w ms (64 bity — bez przepełnienia).
uint64_t uptimeMs();

// Jedna linia logu z bieżącym znacznikiem czasu.
void logMsg(const char* fmt, ...) __attribute__((format(printf, 1, 2)));

// Jedna linia logu z podanym znacznikiem czasu (np. chwilą zmiany stanu pinu).
void logAt(uint64_t at_ms, const char* fmt, ...) __attribute__((format(printf, 2, 3)));
