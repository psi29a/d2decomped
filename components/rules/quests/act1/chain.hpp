// SPDX-License-Identifier: GPL-3.0-or-later
// docs/research/re/quests.md.
#pragma once

namespace d2d::rules {

struct AndyQuest;
struct BurialQuest;
struct CainQuest;
struct DenQuest;
struct ToolsQuest;
struct TowerQuest;

// The chain from `quest`: 1 → 2 → 4 → 3 → 6, 5 → 3.
void chain(int quest, DenQuest& den, BurialQuest& burial, CainQuest& cain, TowerQuest& tower, ToolsQuest& tools, AndyQuest& andy);

}  // namespace d2d::rules
