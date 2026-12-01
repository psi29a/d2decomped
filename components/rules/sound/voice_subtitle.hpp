// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <optional>

namespace d2d::rules {

// The string id a voice sound shows over its unit in languages 6, 7 and 9
// (FUN_004a0200): a player's class line by its class (0..6), or one of a
// few monster lines; none for any other sound, unit or language.
std::optional<int> voice_subtitle(int language, int unit_type, int player_class, int sound);

}  // namespace d2d::rules
