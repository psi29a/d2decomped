// SPDX-License-Identifier: GPL-3.0-or-later
// Definitions for disguise.hpp.
#include "disguise.hpp"

#include <array>
#include <cstddef>
#include <cstdint>
#include <optional>
#include <span>

namespace d2d::rules {

namespace {

// 0x6eb348: a PlrMode's MonMode twin (TN NU, TW WL, TH A1, KK S4), read
// up to index 20 as FUN_00645190 can.
constexpr std::array<int, 21> kMonsterTwin{ 0, 1, 2, 15, 3, 1, 2, 4, 5, 6, 7, 4, 11, 8, 9, 10, 11, 12, 14, 13, 1 };
// 0x6eb308: a MonMode's PlrMode twin (xx, 14, is SQ 18; RN 3).
constexpr std::array<int, 16> kPlayerTwin{ 0, 1, 2, 4, 7, 8, 9, 10, 13, 14, 15, 16, 17, 19, 18, 3 };

constexpr int kModeNU = 1;
constexpr int kMonsterA1 = 4, kPlayerKK = 12, kAssassin = 6;

}  // namespace

// FUN_00645190 (stdcall, 2 args, the mode in EAX: Ghidra's void misses
// it). Each step tests the MonStats2 row's +0xf0 bit for the mode (byte
// mode >> 3, mask 0x6ce268[mode & 7]); a class without a row tests none.
// A miss steps by the jump table at 0x645248 (index bytes 0x645260):
// A2 / SC to A1, BL to GH, S2..S4 to S1, RN to WL, any other to NU, and
// NU ends the walk unchecked. DT is below the table's range (the
// unsigned JA at 0x645204), so it goes to NU too.
int disguise_monster_mode(int player_mode, std::optional<std::uint32_t> modes) {
    int mode = player_mode >= 0 && std::size_t(player_mode) < kMonsterTwin.size() ? kMonsterTwin[std::size_t(player_mode)] : kModeNU;
    while (!(modes && mode >= 0 && mode < 32 && (*modes >> mode & 1))) {
        switch (mode) {
        case kModeNU: return mode;
        case 5: case 7: mode = 4; break;
        case 6: mode = 3; break;
        case 9: case 10: case 11: mode = 8; break;
        case 15: mode = 2; break;
        default: mode = kModeNU; break;
        }
    }
    return mode;
}

// FUN_00645270's gfxtype 2 on a monster (0x645328..0x645345).
int disguise_player_mode(int monster_mode, int gfx_class) {
    if (gfx_class == kAssassin && monster_mode == kMonsterA1) return kPlayerKK;
    return monster_mode >= 0 && std::size_t(monster_mode) < kPlayerTwin.size() ? kPlayerTwin[std::size_t(monster_mode)] : monster_mode;
}

// FUN_00645270 (stdcall, 6 args, `ret 0x18`; the 5th and 6th unread):
// the unit, then where its type, class and mode go. A null unit or one
// without +0xc8 bit 3 keeps all three. The list walk (count, a short at
// +0x180) takes the first state that the unit has, that is a row (id <
// +0xc4) and whose gfxtype is 1 or 2: gfxtype 1 makes the unit a monster
// (type 1) of class gfxclass, and a player's mode its monster twin
// (FUN_00645190); gfxtype 2 a player of class gfxclass, and a monster's
// mode its player twin. Either keeps a unit already of that type in its
// own mode. A held state of another gfxtype doesn't end the walk.
DisguiseLook disguise_look(DisguiseLook look, bool flagged, std::span<const DisguiseState> states,
                           std::span<const std::optional<std::uint32_t>> class_modes) {
    if (!flagged) return look;
    for (const auto& state : states) {
        if (!state.held || !state.row || (state.gfx_type != 1 && state.gfx_type != 2)) continue;
        const int unit_type = look.type;
        look.cls = state.gfx_class;
        if (state.gfx_type == 1) {
            look.type = 1;
            if (unit_type == 0) {
                const bool known = state.gfx_class >= 0 && std::size_t(state.gfx_class) < class_modes.size();
                look.mode = disguise_monster_mode(look.mode, known ? class_modes[std::size_t(state.gfx_class)] : std::nullopt);
            }
        } else {
            look.type = 0;
            if (unit_type == 1) look.mode = disguise_player_mode(look.mode, state.gfx_class);
        }
        return look;
    }
    return look;
}

}  // namespace d2d::rules
