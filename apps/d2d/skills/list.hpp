// SPDX-License-Identifier: GPL-3.0-or-later
// Which skills FUN_004aa3a0 puts on the picker.
// The left list is the first stack word 1 (EDX 0x50 at 0x4aa820); the right
// list is 0 (EDX screen width - 0x80 at 0x4aa847). A SkillDesc index
// (+0x194) below 0 is skipped. Rows 0..3 take a non-item node whose ListRow
// (SkillDesc +5, sign-extended at 0x4aa513) equals the row, so ListRow -1
// is absent. Row 4 takes an item node. On the right list a base node whose
// count (FUN_006450f0, +0x30) is above 0 and whose record +8 has the mask
// at 0x6ce278 (0x10: scroll, bit 0x24) becomes an item node. In 1.14d those
// rows are ListRow 4: the identify and town-portal scrolls and tomes
// (books.txt +8 / +0xc: isc/ibk, tsc/tbk). usable() already keeps a scroll
// off the left list (leftskill is clear). The count is the entry's own
// (+0x30), as the server's S->C 0x22s set it (FUN_0045ddb0): the World
// keeps it as the items move (rules/items/tome_count.hpp), and the View
// brings it (View::tome_counts). An entry not listed counts 0.
// FUN_006446a0 (+0xc) bit 8 skips the node: FUN_004c6140 sets it on a
// node a skill start adds to the local player. d2d's starts add none, so
// there is nothing to skip (skills.md, FUN_004aa3a0).
#pragma once

#include <skills.hpp>

#include <algorithm>
#include <utility>
#include <vector>

namespace d2d::client {

// The client's count of a skill: 0x22 carries one byte of it (0x45ddfb), so 256 scrolls read 0.
[[nodiscard]] inline int tome_count(const d2d::rules::Skill& skill, const std::vector<std::pair<int, int>>& counts) {
    const auto found = std::ranges::find(counts, skill.id, &std::pair<int, int>::first);
    return found != counts.end() ? found->second & 0xff : 0;
}

// True when FUN_004aa3a0 will draw the skill. The left list's leftskill
// test and the level live in SkillBar::usable.
[[nodiscard]] inline bool picker_lists(const d2d::rules::Skill& skill, const std::vector<std::pair<int, int>>& counts) {
    if (skill.desc.empty() || skill.list_row < 0) return false;
    if (skill.list_row == 4) return tome_count(skill, counts) > 0;
    return true;
}

}  // namespace d2d::client
