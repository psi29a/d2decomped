// SPDX-License-Identifier: GPL-3.0-or-later
// The bodies of chain.hpp's functions; their notes are in the header.
#include "chain.hpp"

#include <act1/andariel.hpp>
#include <act1/burial_grounds.hpp>
#include <act1/cain.hpp>
#include <act1/den.hpp>
#include <act1/tools.hpp>
#include <act1/tower.hpp>

namespace d2d::rules {

// The chain from `quest` (its +0xf0, on through +0x10 while one passes
// on): 1 → 2 → 4 → 3 → 6, 5 → 3 (the records' +0x10).

// The first join runs it from quest 1 (FUN_00546270).
void chain(int quest, DenQuest& den, BurialQuest& burial, CainQuest& cain, TowerQuest& tower, ToolsQuest& tools, AndyQuest& andy) {
    for (;;) {
        switch (quest) {
        case 1: if (!den.chain()) return; quest = 2; break;
        case 2: if (!burial.chain()) return; quest = 4; break;
        case 4: if (!cain.open()) return; quest = 3; break;
        case 5: if (!tower.chain()) return; quest = 3; break;
        case 3: if (!tools.open()) return; quest = 6; break;
        default: andy.chain(); return;
        }
    }
}

}  // namespace d2d::rules
