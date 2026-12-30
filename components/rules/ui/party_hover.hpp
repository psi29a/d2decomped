// SPDX-License-Identifier: GPL-3.0-or-later
// The Party screen's words on how two players stand (tools/emu/party_name_hover.py).
#pragma once

#include <array>
#include <cstddef>

namespace d2d::rules {

// The box over a row's name (FUN_0049b030): string ids and text colours, the second line in a hardcore game alone. `ours` our
// relation flags toward the player (FUN_0047a5e0 8 hostile, FUN_0047a640 1 may loot), `theirs` theirs toward us (FUN_0047a5b0 8,
// FUN_0047a610 1); FUN_0047a670 picks the woman's words. A string takes the player's name but for the ones both share.
struct PartyHover { int first = 0, first_colour = 0, second = -1, second_colour = 0; };
[[nodiscard]] constexpr PartyHover party_hover(int save_class, int ours, int theirs, bool hardcore) {
    const bool female = save_class == 0 || save_class == 1 || save_class == 6;
    const auto pick = [&](int flag, std::array<int, 4> his, std::array<int, 4> hers) {
        return (female ? hers : his)[std::size_t(((theirs & flag) != 0 ? 1 : 0) + ((ours & flag) != 0 ? 2 : 0))];
    };
    PartyHover hover;
    hover.first = pick(8, { 0x2783, 0x277f, 0x2781, 0x277e }, { 0x2783, 0x2780, 0x2782, 0x277e });
    hover.first_colour = (theirs & 8) != 0 ? 1 : (ours & 8) != 0 ? 8 : 0;
    if (!hardcore) return hover;
    hover.second = pick(1, { 0x2789, 0x2787, 0x2785, 0x2784 }, { 0x2789, 0x2788, 0x2786, 0x2784 });
    hover.second_colour = (theirs & 1) != 0 ? 4 : (ours & 1) != 0 ? 9 : 0;
    return hover;
}

// A click on a row's box (FUN_0049b990), `flag` its relation: C->S 0x5d's type byte and its on byte (type 0: nothing sent).
// `ours` our flags toward the player before it (tools/emu/party_box_click.py). A softcore game has no loot box to click.
// FUN_00479e20 also files a squelched player's name on the ignore list (ignore_list.hpp), so a rejoin stays silenced.
// ponytail: only the client of a game.exe host keeps it (NetGame::ignored). A d2d LAN game's screens, host's and joiners',
// have the flag alone, so there a rejoin is heard.
struct PartyBoxClick { int type = 0; bool enable = false; };
[[nodiscard]] constexpr PartyBoxClick party_box_click(int flag, int ours, int their_level) {
    const bool turn_on = (ours & flag) == 0;                                  // FUN_00479d30
    switch (flag) {
        case 1: return { 1, turn_on };                                        // FUN_00479da0
        case 2: return { 2, turn_on };                                        // FUN_00479de0
        case 4: return { 3, turn_on };
        case 8: return turn_on && their_level < 9 ? PartyBoxClick{} : PartyBoxClick{ 4, turn_on };   // FUN_00479fe0; the host takes us out of a shared party
        default: return {};
    }
}

// The word where a row's button is (FUN_0049a460), centred in 0x35 from `left`; string 0 none. State 1 has no button.
struct PartyWord { int string = 0, colour = 0, left = 0xbe; };
[[nodiscard]] constexpr PartyWord party_button_word(int state, bool in_a_party, bool in_ours) {
    switch (state) {
        case 0: return { 0x1036 };
        case 1: return !in_a_party ? PartyWord{} : in_ours ? PartyWord{ 0x1034, 2, 0x9b } : PartyWord{ 0x1035, 8, 0xaf };
        case 2: return { 0x1037 };
        case 3: return { 0x1038 };
        case 4: return { 0x13ef };
        default: return {};
    }
}

}  // namespace d2d::rules
