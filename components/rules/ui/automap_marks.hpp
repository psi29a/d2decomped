// SPDX-License-Identifier: GPL-3.0-or-later
// Which player units the automap marks, and whose names it writes
// (FUN_0045a860). Checked against game.exe in tools/emu/automap_marks.py.
#pragma once

#include <cstdint>

namespace d2d::rules {

// A player unit: the screen's own, one of its party, another, or a corpse.
enum class AutomapPlayer : std::uint8_t { self, mate, stranger, corpse };

// Whether it's marked, and its name's text colour (1 red, 2 green; 0: no name).
struct AutomapPlayerMark { bool shown = false; int name_colour = 0; };

// `dead`: dying or dead (FUN_00464820); `party` / `names` the options.
constexpr AutomapPlayerMark automap_player_mark(AutomapPlayer who, bool dead, bool party, bool names) {
    if (dead && who != AutomapPlayer::corpse) return {};           // a corpse (state 7) alone shows dead
    const bool shown = party || who != AutomapPlayer::mate;        // Party off hides the green
    if (!names || !party || who == AutomapPlayer::self) return { shown, 0 };
    return { shown, who == AutomapPlayer::mate ? 2 : 1 };
}

}  // namespace d2d::rules
