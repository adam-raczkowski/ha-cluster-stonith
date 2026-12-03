// Sieć przez W5500 z wbudowaną biblioteką ETH rdzenia arduino-esp32 3.x.
//
// Pin INT W5500 nie jest podłączony: ETH.begin() dostaje irq = -1, a sterownik
// ESP-IDF odpytuje układ co W5500_POLL_PERIOD_MS (ETH_SPI_SUPPORTS_NO_IRQ).
// Transmisję SPI prowadzi Arduino SPIClass (ścieżka „custom SPI” biblioteki ETH),
// dzięki czemu nadzór może bezpiecznie odczytywać rejestry W5500 — dostęp do
// magistrali serializuje blokada SPIClass::beginTransaction().
//
// Nadzór (co NET_CHECK_PERIOD_MS):
//  * VERSIONR musi wynosić 0x04 — inaczej W5500 nie odpowiada po SPI,
//  * przy aktywnym linku gniazdo 0 musi być w trybie MACRAW (Sn_SR = 0x42) —
//    inaczej układ zrestartował się samoczynnie (np. zakłócenie zasilania)
//    i nie przyjmuje ramek, choć link fizyczny działa,
//  * link nieaktywny dłużej niż NET_LINK_DOWN_RESET_MS.
// Reakcja: reset sprzętowy przez GPIO4 i ponowna inicjalizacja. Przekaźniki są
// obsługiwane przez osobne zadanie i bezpiecznik — odzyskiwanie sieci ich nie dotyka.
#include "net.h"

#include <Arduino.h>
#include <ETH.h>
#include <SPI.h>
#include <esp_task_wdt.h>

#include "config.h"
#include "log.h"

namespace {

// Rejestry W5500 (nota katalogowa W5500 v1.1, rozdz. 4; WIZnet ioLibrary w5500.h).
// Ramka SPI: adres 16 bitów, bajt sterujący (BSB[4:0] << 3 | RWB << 2 | OM), dane.
constexpr uint16_t W5500_REG_VERSIONR = 0x0039;  // blok rejestrów wspólnych
constexpr uint8_t W5500_BSB_COMMON = 0x00;
constexpr uint8_t W5500_CHIP_VERSION = 0x04;
constexpr uint16_t W5500_REG_SN_SR = 0x0003;  // status gniazda
constexpr uint8_t W5500_BSB_SOCKET0 = 0x01;   // blok rejestrów gniazda 0
constexpr uint8_t W5500_SOCK_MACRAW = 0x42;

bool g_eth_ready = false;  // ETH.begin() i ETH.config() zakończone powodzeniem
uint32_t g_last_check_ms = 0;
uint8_t g_fail_count = 0;
bool g_link_down = false;
uint32_t g_link_down_since_ms = 0;

IPAddress toIp(const uint8_t (&a)[4]) { return IPAddress(a[0], a[1], a[2], a[3]); }

void w5500HardwareReset() {
  digitalWrite(PIN_W5500_RST, LOW);
  delayMicroseconds(W5500_RESET_LOW_US);
  digitalWrite(PIN_W5500_RST, HIGH);
  delay(W5500_RESET_SETTLE_MS);
}

// Odczyt jednego bajtu rejestru W5500. Wolno wołać tylko przy g_eth_ready
// (pin CS jest wtedy skonfigurowany przez bibliotekę ETH).
uint8_t w5500ReadByte(uint16_t address, uint8_t block) {
  SPI.beginTransaction(SPISettings(W5500_SPI_MHZ * 1000000UL, MSBFIRST, SPI_MODE0));
  digitalWrite(PIN_W5500_CS, LOW);
  SPI.write16(address);
  SPI.write(static_cast<uint8_t>(block << 3));  // RWB = 0 (odczyt), OM = 00 (VDM)
  const uint8_t value = SPI.transfer(0x00);
  digitalWrite(PIN_W5500_CS, HIGH);
  SPI.endTransaction();
  return value;
}

bool ethStart() {
  w5500HardwareReset();
  ETH.setPollPeriod(W5500_POLL_PERIOD_MS);  // tryb bez przerwań — musi być przed begin()
  // irq = -1: INT niepodłączony; rst = -1: reset wykonujemy sami (w5500HardwareReset)
  if (!ETH.begin(ETH_PHY_W5500, 1, PIN_W5500_CS, -1, -1, SPI, W5500_SPI_MHZ)) {
    logMsg("SIEĆ: BŁĄD inicjalizacji W5500 (ETH.begin)");
    return false;
  }
  if (!ETH.config(toIp(NET_IP), toIp(NET_GATEWAY), toIp(NET_SUBNET), toIp(NET_DNS))) {
    logMsg("SIEĆ: BŁĄD ustawienia adresu statycznego");
    return false;
  }
  return true;
}

bool recover(const char* reason) {
  logMsg("SIEĆ: ODZYSKIWANIE (%s): reset sprzętowy W5500 przez GPIO%d i ponowna inicjalizacja; "
         "przekaźniki bez zmian",
         reason, PIN_W5500_RST);
  ETH.end();
  esp_task_wdt_reset();
  g_eth_ready = ethStart();
  esp_task_wdt_reset();
  g_fail_count = 0;
  g_link_down = false;  // pomiar czasu bez linku zaczyna się od nowa
  g_last_check_ms = millis();
  if (g_eth_ready) {
    logMsg("SIEĆ: W5500 zainicjalizowany ponownie");
  } else {
    logMsg("SIEĆ: ponowna inicjalizacja nieudana — kolejna próba za %lu ms",
           static_cast<unsigned long>(NET_CHECK_PERIOD_MS));
  }
  return true;
}

void onNetworkEvent(arduino_event_id_t event, arduino_event_info_t) {
  switch (event) {
    case ARDUINO_EVENT_ETH_START:
      logMsg("SIEĆ: W5500 uruchomiony, MAC %s", ETH.macAddress().c_str());
      break;
    case ARDUINO_EVENT_ETH_CONNECTED:
      logMsg("SIEĆ: link aktywny (%u Mb/s, %s)", ETH.linkSpeed(),
             ETH.fullDuplex() ? "full duplex" : "half duplex");
      break;
    case ARDUINO_EVENT_ETH_GOT_IP:
      logMsg("SIEĆ: adres IP %s", ETH.localIP().toString().c_str());
      break;
    case ARDUINO_EVENT_ETH_DISCONNECTED:
      logMsg("SIEĆ: UTRATA LINKU");
      break;
    case ARDUINO_EVENT_ETH_LOST_IP:
      logMsg("SIEĆ: utrata adresu IP");
      break;
    case ARDUINO_EVENT_ETH_STOP:
      logMsg("SIEĆ: W5500 zatrzymany");
      break;
    default:
      break;
  }
}

}  // namespace

void netBegin() {
  pinMode(PIN_W5500_RST, OUTPUT);
  digitalWrite(PIN_W5500_RST, HIGH);
  Network.onEvent(onNetworkEvent);
  // bez SS — linią CS steruje biblioteka ETH
  SPI.begin(PIN_W5500_SCLK, PIN_W5500_MISO, PIN_W5500_MOSI);
  logMsg("SIEĆ: W5500 (SPI %u MHz, odpytywanie co %lu ms, bez INT), adres %u.%u.%u.%u/24, "
         "brama %u.%u.%u.%u, DNS %u.%u.%u.%u",
         W5500_SPI_MHZ, static_cast<unsigned long>(W5500_POLL_PERIOD_MS), NET_IP[0], NET_IP[1],
         NET_IP[2], NET_IP[3], NET_GATEWAY[0], NET_GATEWAY[1], NET_GATEWAY[2], NET_GATEWAY[3],
         NET_DNS[0], NET_DNS[1], NET_DNS[2], NET_DNS[3]);
  g_eth_ready = ethStart();
  g_last_check_ms = millis();
}

bool netLoop() {
  const uint32_t now = millis();
  if (now - g_last_check_ms < NET_CHECK_PERIOD_MS) {
    return false;
  }
  g_last_check_ms = now;

  if (!g_eth_ready) {
    return recover("W5500 niezainicjalizowany");
  }

  // 1. Czy W5500 poprawnie odpowiada po SPI?
  const bool link = ETH.linkUp();
  const char* problem = nullptr;
  uint8_t value = w5500ReadByte(W5500_REG_VERSIONR, W5500_BSB_COMMON);
  if (value != W5500_CHIP_VERSION) {
    problem = "VERSIONR";
  } else if (link) {
    value = w5500ReadByte(W5500_REG_SN_SR, W5500_BSB_SOCKET0);
    if (value != W5500_SOCK_MACRAW) {
      problem = "Sn_SR gniazda 0";
    }
  }
  if (problem == nullptr) {
    g_fail_count = 0;
  } else {
    ++g_fail_count;
    logMsg("SIEĆ: kontrola W5500 nieudana (%s = 0x%02X), %u/%u", problem, value, g_fail_count,
           NET_CHECK_FAIL_LIMIT);
    if (g_fail_count >= NET_CHECK_FAIL_LIMIT) {
      return recover("W5500 nie odpowiada poprawnie po SPI");
    }
  }

  // 2. Czy link jest aktywny?
  if (link) {
    g_link_down = false;
  } else if (!g_link_down) {
    g_link_down = true;
    g_link_down_since_ms = now;
  } else if (now - g_link_down_since_ms >= NET_LINK_DOWN_RESET_MS) {
    char reason[48];
    snprintf(reason, sizeof(reason), "brak linku dłużej niż %lu ms",
             static_cast<unsigned long>(NET_LINK_DOWN_RESET_MS));
    return recover(reason);
  }
  return false;
}

bool netLinkUp() { return g_eth_ready && ETH.linkUp(); }
