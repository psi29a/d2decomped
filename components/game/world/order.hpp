// SPDX-License-Identifier: GPL-3.0-or-later
// IWYU pragma: always_keep (World::tick takes one from a braced list)
#pragma once

#include "../protocol.hpp"

namespace d2d::game {

// A command and the player who sent it (Fight::Hero::id).
struct Order { int player = 0; Command command; };

}  // namespace d2d::game
