// SPDX-License-Identifier: GPL-3.0-or-later
// A unit's disguise: the look a States.txt disguise state gives it (a
// Druid's wolf or bear, a Shadow's Assassin) — game.exe 1.14d,
// D2Common's FUN_00645270 / FUN_00645190 (docs/research/re/compcode.md
// "Disguise").
#pragma once

#include <cstdint>
#include <optional>
#include <span>

namespace d2d::rules {

// The mode a player shows as monster `class` (FUN_00645190): its own
// MonMode twin, or the next in the fallback chain that the monster's
// MonStats2 mode bits (mDT..mRN as bits 0..15) have, ending at NU.
// `modes` is nullopt when the class has no MonStats2 row. `player_mode`
// is a PlrMode index, 0..20.
int disguise_monster_mode(int player_mode, std::optional<std::uint32_t> modes);

// The mode a monster shows as player class `gfx_class` (FUN_00645270's
// gfxtype 2 branch, table 0x6eb308): A1 as an Assassin is KK.
// `monster_mode` is a MonMode index, 0..15.
int disguise_player_mode(int monster_mode, int gfx_class);

// One entry of the disguise state list (data tables +0x17c, States.txt
// rows with disguise set, in row order) as the unit has it.
struct DisguiseState {
    bool held = false;       // the unit has the state (FUN_00639df0)
    bool row = true;         // its id is a States.txt row
    int gfx_type = 0;        // gfxtype (+0x2d): 1 a monster's look, 2 a player's
    int gfx_class = 0;       // gfxclass (+0x2e, signed)
};

struct DisguiseLook {
    int type = 0, cls = 0, mode = 0;
    bool operator==(const DisguiseLook&) const = default;
};

// FUN_00645270: with the transform flag (unit +0xc8 bit 3) set, the first
// held state of the list with gfxtype 1 or 2 gives the look; else `look`
// as it is. `class_modes[c]` is monster class c's MonStats2 mode bits.
DisguiseLook disguise_look(DisguiseLook look, bool flagged, std::span<const DisguiseState> states,
                           std::span<const std::optional<std::uint32_t>> class_modes);

}  // namespace d2d::rules
