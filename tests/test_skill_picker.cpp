// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// test-includes: apps/d2d
// FUN_004aa3a0: ListRow -1 is absent, and a scroll skill (record +8 & the
// mask at 0x6ce278) is listed only when its entry's count (+0x30,
// FUN_006450f0) is above 0: the count the server's S->C 0x22s set
// (FUN_0045ddb0, one byte of it), not the items the player carries.
// SkillBar::listed calls picker_lists; SkillBar::usable adds the level and
// the left list's leftskill bit.

#include "skills/list.hpp"

#include <skills.hpp>

#include <cassert>
#include <cstdio>
#include <exception>
#include <utility>
#include <vector>

namespace {

d2d::rules::Skill skill_row(const char* name, int list_row, int id = -1) {
    d2d::rules::Skill skill;
    skill.id = id;
    skill.name = name;
    skill.desc = name;
    skill.list_row = list_row;
    return skill;
}

}  // namespace

int main() try {
    using d2d::client::picker_lists;
    using d2d::client::tome_count;
    const std::vector<std::pair<int, int>> none;
    const auto attack = skill_row("Attack", 0);
    const auto kick = skill_row("Kick", -1);
    const auto thrown = skill_row("Throw", 0);
    const auto unsummon = skill_row("Unsummon", 0);
    const auto left_throw = skill_row("Left Hand Throw", 0);
    const auto left_swing = skill_row("Left Hand Swing", -1);
    const auto bolt = skill_row("Fire Bolt", 1);
    const auto scroll = skill_row("Scroll of Townportal", 4, 219);
    const auto book = skill_row("Book of Identify", 4, 218);
    auto blank = attack;
    blank.desc.clear();

    assert(picker_lists(attack, none));
    assert(picker_lists(thrown, none));
    assert(picker_lists(unsummon, none));
    assert(picker_lists(left_throw, none));
    assert(picker_lists(bolt, none));
    assert(!picker_lists(kick, none));
    assert(!picker_lists(left_swing, none));
    assert(!picker_lists(blank, none));
    assert(!picker_lists(scroll, none));
    assert(!picker_lists(book, none));

    const std::vector<std::pair<int, int>> counts = { { 219, 1 }, { 218, 0 }, { 220, 256 } };
    assert(picker_lists(scroll, counts));
    assert(tome_count(scroll, counts) == 1);
    assert(!picker_lists(book, counts));                                        // an entry at 0
    assert(tome_count(skill_row("Book of Townportal", 4, 220), counts) == 0);   // 0x22's byte: 256 reads 0
    assert(!picker_lists(skill_row("Book of Townportal", 4, 220), counts));
    assert(!picker_lists(skill_row("Scroll of Identify", 4, 217), counts));     // no entry
    return 0;
} catch (const std::exception& error) {
    std::printf("test_skill_picker: %s\n", error.what());
    return 1;
}
