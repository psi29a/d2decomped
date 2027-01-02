// SPDX-License-Identifier: GPL-3.0-or-later
// docs/research/re/quests.md.
#pragma once

namespace d2d::rules {

struct ArcaneQuest;
struct RadamentQuest;
struct SevenTombsQuest;
struct TaintedSunQuest;

// Act 2's: Radament's 9 → the Seven Tombs' 14 → the Tainted Sun's 11 → the Arcane Sanctuary's 12, → 14 as it opens.
void act2_chain(int quest, const RadamentQuest& radament, SevenTombsQuest& tombs, const TaintedSunQuest& tainted, ArcaneQuest& arcane);

}  // namespace d2d::rules
