#include "relay_fuse.h"

namespace stonith {

RelayFuse::RelayFuse(uint32_t trip_after_ms) : trip_after_ms_(trip_after_ms) {}

bool RelayFuse::update(bool output_high, uint32_t now_ms) {
  if (!output_high) {
    // pin w stanie bezpiecznym — zerujemy pomiar i nakaz
    tracking_ = false;
    tripped_ = false;
    return false;
  }
  if (!tracking_) {
    tracking_ = true;
    high_since_ms_ = now_ms;
  }
  if (!tripped_ && now_ms - high_since_ms_ >= trip_after_ms_) {
    tripped_ = true;
    ++trip_count_;
  }
  return tripped_;
}

}  // namespace stonith
