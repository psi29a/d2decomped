// SPDX-License-Identifier: GPL-3.0-or-later
// What a touch may feel like in the hand, where glass has no button of its own.
#pragma once

#include <cstdint>

namespace d2d::client::touch {

enum class Feel : std::uint8_t {
    Tick,                             // light: a menu's button, a new enemy under a drag, a place that would take what's carried
    Click,                            // something was picked up, put down, spent, or opened by a hold
    Refused,                          // two: it can't be done
};

} // namespace d2d::client::touch
