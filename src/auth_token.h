// Token uwierzytelniający API (nagłówek X-Auth-Token) z include/secrets.h.
// Jego poprawność sprawdzamy już podczas kompilacji.
#pragma once

#include <stddef.h>

#if __has_include("secrets.h")
#include "secrets.h"
#else
#error "Brak include/secrets.h: skopiuj include/secrets.example.h jako include/secrets.h i ustaw token (README)."
#endif

#ifndef STONITH_AUTH_TOKEN
#error "include/secrets.h musi definiować STONITH_AUTH_TOKEN"
#endif

namespace auth_token_check {

constexpr bool printableWithoutSpaces(const char* s) {
  for (; *s != '\0'; ++s) {
    if (*s <= 0x20 || *s >= 0x7F) return false;
  }
  return true;
}

constexpr bool startsWith(const char* s, const char* prefix) {
  for (; *prefix != '\0'; ++s, ++prefix) {
    if (*s != *prefix) return false;
  }
  return true;
}

}  // namespace auth_token_check

constexpr char kAuthToken[] = STONITH_AUTH_TOKEN;
constexpr size_t kAuthTokenLen = sizeof(kAuthToken) - 1;

static_assert(kAuthTokenLen >= 32, "Token w include/secrets.h musi mieć co najmniej 32 znaki");
static_assert(kAuthTokenLen <= 128, "Token w include/secrets.h może mieć najwyżej 128 znaków");
static_assert(auth_token_check::printableWithoutSpaces(kAuthToken),
              "Token: wyłącznie drukowalne znaki ASCII bez spacji");
static_assert(!auth_token_check::startsWith(kAuthToken, "ZMIEN_MNIE"),
              "Ustaw własny token w include/secrets.h (np. openssl rand -hex 32)");
