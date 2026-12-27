// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Impale's price on the weapon (FUN_005daa40) against game.exe's rows (tools/emu/ama_impale_wear.py): the roll on
// the player's seed only for a throwing weapon with some left or another with durability, under calc2 %, then one
// thrown, calc3 durability off, or the weapon broken at 0 or under. Fight::impale_wear over a made-up weapon; no
// game data. Not covered: a charged or socketed weapon, and FUN_0056c3f0's own refills and messages.

#include <d2s_items.hpp>
#include <skill_scene.hpp>
#include <skills.hpp>
#include <test_data.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <string>

using namespace d2d::game;

namespace {

constexpr int kImpale = 19;
constexpr int kNothing = 0, kWorn = 1, kBroken = 2, kThrown = 3;
constexpr std::uint32_t kBrokenFlag = 0x100;

struct Row {
    int throwing, quantity, has, durability, chance, loss;
    std::uint32_t low, high;
    int outcome, left;
    std::uint32_t low_after, high_after;
};
constexpr Row kRows[] = {
#include <ama_impale_wear_cases.inc>
};

// The made-up rows the casts read.
d2d::test::TestData rows() {
    d2d::test::TestData test;
    test.skill(kImpale, "Impale");
    test.data.rules.item_info["jav"].kind = 2;
    test.data.rules.item_info["spr"].kind = 2;
    test.data.rules.item_base["jav"].stackable = true;
    test.data.rules.item_base["spr"];
    return test;
}

}  // namespace

// Each frozen game.exe row against d2d's own function.
int main() try {
    d2d::test::SkillScene scene(rows());
    auto& fight = scene.world.fight;
    auto& actor = *scene.world.actor;
    fight.skill_level = [](int) { return 1; };
    int checked = 0;
    for (const auto& row : kRows) {
        auto& skill = scene.test.data.skills.rows[std::size_t(kImpale)];
        skill.calc[1] = d2d::rules::compile_calc(std::to_string(row.chance), scene.test.data.skills.names);
        skill.calc[2] = d2d::rules::compile_calc(std::to_string(row.loss), scene.test.data.skills.names);
        actor.character.items.clear();
        auto& weapon = actor.character.items.emplace_back();
        weapon.code = row.throwing ? "jav" : "spr";
        weapon.location = d2d::d2s::item_location::kEquipped;
        weapon.slot = d2d::d2s::body_location::kRightArm;
        weapon.quantity = row.quantity;
        weapon.max_durability = row.has ? 60 : 0;
        weapon.durability = row.durability;
        actor.seed.low = row.low;
        actor.seed.high = row.high;
        fight.impale_wear(skill, scene.now);
        const auto& after = actor.character.items[0];
        assert(actor.seed.low == row.low_after && actor.seed.high == row.high_after);
        assert(after.quantity == (row.outcome == kThrown ? row.quantity - 1 : row.quantity));
        assert(((after.flags & kBrokenFlag) != 0) == (row.outcome == kBroken));
        if (row.outcome == kNothing) assert(after.durability == row.durability);
        if (row.outcome == kWorn) assert(after.durability == row.left);
        if (row.outcome == kBroken) assert(after.durability == 0);
        ++checked;
    }
    std::printf("OK: %d Impale wear cases as game.exe's (FUN_005daa40)\n", checked);
    return 0;
} catch (const std::exception& error) {
    std::printf("test_ama_impale_wear: %s\n", error.what());
    return 1;
}
