// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// What a player's gear adds to a skill (FUN_00644180, with the skill shrine's 2 from FUN_00644150, which d2d
// wears as item_allskills): rules::item_skill_bonus against game.exe's answers (tools/emu/item_skill_bonus.py).

#include <d2s_items.hpp>
#include <skills.hpp>

#include <array>
#include <cassert>
#include <cstddef>
#include <cstdio>
#include <exception>
#include <string>
#include <vector>

namespace {

struct Prop { int stat, param, value; };
struct Case { int skill_class, page, etype, unit_class, shrine; std::array<Prop, 8> props; int bonus; };
constexpr Case kCases[] = {
#include "item_skill_bonus_cases.inc"
};

constexpr int kSkill = 36, kShrineLevels = 2;
constexpr std::array<const char*, 7> kClasses{ "ama", "sor", "nec", "pal", "bar", "dru", "ass" };
// Skill::etype (ElemTypes.txt's id: none -1, fire, lightning, magic 4, cold 2, poison 3) for game.exe's EType 0..5.
constexpr int kElement[] = { -1, 0, 1, 4, 2, 3 };

}  // namespace

int main() try {
    for (const auto& row : kCases) {
        d2d::rules::Skill skill;
        skill.id = kSkill;
        if (row.skill_class >= 0) skill.cls = kClasses[std::size_t(row.skill_class)];
        skill.page = row.page;
        skill.etype = kElement[row.etype];
        std::vector<d2d::d2s::ItemProp> props;
        for (const auto& prop : row.props)
            if (prop.stat != 0) props.push_back({ .stat = prop.stat, .param = prop.param, .value = prop.value });
        if (row.shrine != 0) props.push_back({ .stat = d2d::d2s::kAllSkills, .value = kShrineLevels });
        const int got = d2d::rules::item_skill_bonus(skill, row.unit_class, props);
        if (got != row.bonus)
            std::printf("row %td: %d, game.exe %d\n", &row - kCases, got, row.bonus);
        assert(got == row.bonus);
    }
    std::printf("OK: %zu rows of FUN_00644180\n", std::size(kCases));
    return 0;
} catch (const std::exception& error) {
    std::printf("test_item_skill_bonus: %s\n", error.what());
    return 1;
}
