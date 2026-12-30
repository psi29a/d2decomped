// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The item skill entries game.exe holds after a run of grants (FUN_00647320),
// against charged_skills over items carrying those charges, on frozen cases
// run by tools/emu/item_skill_grant.py. One grant per (item, skill): a
// repeat differs (docs/research/re/skills-core-verified.md). No game data
// needed at runtime.
#include <character.hpp>
#include <d2s_items.hpp>

#include <cassert>
#include <cstddef>
#include <cstdio>
#include <exception>
#include <vector>

namespace {

using d2d::game::charged_skills;

struct Grant { int item, skill, level, charges; };
struct Case { std::vector<Grant> grants, entries; };

const std::vector<Case> kCases = {
#include "item_skill_grant_cases.inc"
};

// An equipped item per id, its stat 204 props in grant order (param skill << 6 | level, value max << 8 | left).
std::vector<d2d::d2s::Item> worn(const std::vector<Grant>& grants) {
    std::vector<d2d::d2s::Item> items;
    for (const auto& grant : grants) {
        if (items.empty() || items.back().id != grant.item) {
            auto& item = items.emplace_back();
            item.id = grant.item;
            item.location = d2d::d2s::item_location::kEquipped;
            item.slot = d2d::d2s::body_location::kFirst + grant.item;
        }
        items.back().props.push_back({ .stat = d2d::d2s::kChargedSkill, .param = grant.skill << 6 | grant.level,
                                       .value = grant.charges << 8 | grant.charges });
    }
    return items;
}

}  // namespace

// Every frozen run of FUN_00647320 against charged_skills.
int main() try {
    for (const auto& [grants, entries] : kCases) {
        const auto ours = charged_skills(worn(grants));
        assert(ours.size() == entries.size());
        for (std::size_t i = 0; i < ours.size(); ++i)
            assert(ours[i].item == entries[i].item && ours[i].skill == entries[i].skill && ours[i].level == entries[i].level
                   && ours[i].left == entries[i].charges);
    }
    std::printf("OK: %zu runs of item skill grants as FUN_00647320\n", kCases.size());
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_item_skill_grant: %s\n", error.what());
    return 1;
}
