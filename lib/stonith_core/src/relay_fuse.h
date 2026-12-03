// Bezpiecznik przekaźnika — niezależny od maszyny stanów impulsów.
//
// Nie wie nic o akcjach: dostaje tylko fizyczny stan pinu (odczytany z pada)
// i bieżący czas. Gdy pin jest HIGH nieprzerwanie przez trip_after_ms,
// każe wymusić LOW i trzyma ten nakaz, dopóki pin faktycznie nie spadnie.
#pragma once

#include <stdint.h>

namespace stonith {

class RelayFuse {
 public:
  explicit RelayFuse(uint32_t trip_after_ms);

  // Wywoływać okresowo. Zwraca true → należy natychmiast wymusić LOW.
  bool update(bool output_high, uint32_t now_ms);

  bool tripped() const { return tripped_; }
  // Liczba zadziałań (każdy nieprzerwany okres HIGH liczy się raz).
  uint32_t tripCount() const { return trip_count_; }

 private:
  uint32_t trip_after_ms_;
  bool tracking_ = false;
  uint32_t high_since_ms_ = 0;
  bool tripped_ = false;
  uint32_t trip_count_ = 0;
};

}  // namespace stonith
