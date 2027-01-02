// SPDX-License-Identifier: GPL-3.0-or-later
// States.txt, and the states a potion ends or sets.
#pragma once

#include "animation_tables.hpp"

#include <skills.hpp>

#include <array>
#include <cstdint>
#include <string>
#include <unordered_map>
#include <utility>
#include <vector>

namespace d2d::game {

struct StateTables {
    // States.txt's look: the colour shift that wins by colorpri (PL2's
    // colour shift tables, +0x53500, colorshift - 1), overlays while it lasts
    // (overlay1..4) and once as it starts (castoverlay); the colour worn
    // items of itemtype take (itemtrans).
    struct StateInfo {
        int pri = 0, shift = -1, item_colour = -1;
        int group = 0;                     // States.txt group (+0x1e): states of one group switch each other off (FUN_0056c740)
        bool curse = false;                // States.txt curse (bit set 11, game +0xf8): its stat list is flagged 0x20, one such at a time (FUN_0056e970)
        bool remhit = false;               // States.txt remhit (+0xe4): a hit on a monster takes it off (FUN_005d6410; Cloak of Shadows alone)
        bool restrict_form = false;        // States.txt restrict (wolf, bear, delerium): a skill's restrict asks for it (FUN_0063a510, FUN_00644060)
        bool melee_only = false;           // States.txt meleeonly (bit 0x26): a disguised player swings at its weapon's rate (FUN_00623f50)
        int row = -1;                      // its States.txt row, the state id
        bool aura = false;                 // States.txt aura (bit 1, list +0xd0, FUN_0063a210): overlay1 / 2 rotate as kind 8 (FUN_004d9920)
        bool plr_stay_death = false, mon_stay_death = false, boss_stay_death = false;   // States.txt plrstaydeath / monstaydeath / bossstaydeath: kept at a death (data tables +0x100 / +0x104 / +0x108, FUN_00639fb0)
        std::string item_type;
        std::array<const AnimationTables::OverlayInfo*, 4> over{};
        const AnimationTables::OverlayInfo* cast = nullptr;
        std::array<int, 5> rows{ -1, -1, -1, -1, -1 };   // overlay1..4 and castoverlay as Overlay.txt rows, "null" files too (+2..+0xa)
        int gfx_type = 0, gfx_class = 0;   // gfxtype / gfxclass (+0x2d / +0x2e): 2 looks and moves as that player class (FUN_00645270)
        int on_sound = 0, off_sound = 0;   // onsound / offsound (+0x26 / +0x28): on the unit as it comes on (FUN_004d9b20) / goes (FUN_004d9c30)
        int set_func = 0, rem_func = 0;    // setfunc / remfunc: the client's as it comes on (table 0x72a690) / goes (0x72a710)
        // The char panel's colours (rules::PanelColour bits): armblue, rfblue,
        // rcblue, rlblue, rpblue, attblue, damblue and their reds.
        std::uint8_t panel_blue = 0, panel_red = 0;
    };
    std::unordered_map<std::string, StateInfo> states;
    std::vector<std::string> state_names;              // States.txt's names by row (a host's 0xa8 / 0xa9 state ids)
    std::vector<std::string> fade_states;              // the states that give stat 181 (Fade's)
    std::vector<int> disguise_rows;                    // States.txt rows with disguise set, in row order (data tables +0x17c: FUN_00645270's list)
    // misc.txt pSpell 6 by code (Fight::drink_state): the states it ends
    // (cstate1/2), the one it puts on (state) for `length` frames with
    // stat1..3 set to calc1..3, each an item calc run on the drinker.
    struct StateSpell {
        std::array<std::string, 2> ends;
        std::string state;
        d2d::rules::Calc length;
        std::vector<std::pair<int, d2d::rules::Calc>> stats;
    };
    std::unordered_map<std::string, StateSpell> state_spells;
};

}  // namespace d2d::game
