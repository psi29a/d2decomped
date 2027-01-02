// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <cstdint>

namespace d2d::client {

/** The portrait held so long: a potion for the mercenary. A bag's item: worn, sold or in the belt; its marks show a little after the touch. */
inline constexpr std::uint32_t kPortraitMs = 450, kBagHoldMs = 650, kBagHoldShownMs = 150;

/** How much of a hold of `whole` is over, 0 to 1. */
[[nodiscard]] float touch_hold_share(std::uint32_t since, std::uint32_t now, std::uint32_t whole);

}  // namespace d2d::client
