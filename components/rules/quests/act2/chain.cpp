// SPDX-License-Identifier: GPL-3.0-or-later
// The bodies of chain.hpp's functions; their notes are in the header.
#include "chain.hpp"

#include <act2/arcane.hpp>
#include <act2/radament.hpp>
#include <act2/seven_tombs.hpp>
#include <act2/tainted_sun.hpp>

namespace d2d::rules {

// Act 2's +0xf0s: FUN_005991c0 and FUN_0059a480 pass on once their quest is done (state 5) or shut, FUN_0059d450 always,
// LAB_0059b500 only as it opens (FUN_0059b4a0: back round to the Seven Tombs', to stop here).
void act2_chain(int quest, const RadamentQuest& radament, SevenTombsQuest& tombs, const TaintedSunQuest& tainted, ArcaneQuest& arcane) {
    for (;;) {
        switch (quest) {
        case RadamentQuest::kQuest: if (radament.open && radament.state != 5) return; quest = SevenTombsQuest::kQuest; break;
        case SevenTombsQuest::kQuest: tombs.chain(); quest = TaintedSunQuest::kQuest; break;
        case TaintedSunQuest::kQuest: if (tainted.open && tainted.state != 5) return; quest = ArcaneQuest::kQuest; break;
        default: if (!arcane.open || arcane.state != 0) return; arcane.chain(); quest = SevenTombsQuest::kQuest; break;
        }
    }
}

}  // namespace d2d::rules
