// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The masteries a player fights with (FUN_00645830, the throw ones by FUN_00645720): the best of 342..344 whose
// type the weapon is, or of 345..347 with a throwable and a ranged `thro` skill in use. Fight::player_fighter
// against game.exe's answers (tools/emu/weapon_mastery.py); the item types and skills are made up.

#include <character.hpp>
#include <combat.hpp>
#include <d2s_items.hpp>
#include <fight.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <array>
#include <cassert>
#include <cstddef>
#include <cstdio>
#include <exception>
#include <string>
#include <vector>

using namespace d2d::game;

namespace {

struct Entry { int stat, type, value; };
struct Case { int throwable, weapon, range, itype; std::array<Entry, 6> entries; std::array<int, 3> mastery; };
constexpr Case kCases[] = {
#include "weapon_mastery_cases.inc"
};

constexpr int kSkill = 5;
constexpr std::array<const char*, 7> kTypes{ "weap", "thro", "swor", "spea", "jave", "knif", "tkni" };
constexpr std::array<const char*, 4> kRanges{ "", "h2h", "rng", "both" };

}  // namespace

int main() try {
    d2d::test::TestData test;
    auto& types = test.data.rules.types;
    types["weap"].equiv = { "", "" };
    types["thro"].equiv = { "weap", "" };
    types["swor"].equiv = { "weap", "" };
    types["spea"].equiv = { "weap", "" };
    types["jave"].equiv = { "thro", "spea" };
    types["knif"].equiv = { "weap", "" };
    types["tkni"].equiv = { "thro", "knif" };
    test.data.thrown["wpn"] = "throwknife";
    auto& info = test.data.rules.item_info["wpn"];
    info.kind = 2;
    test.data.rules.item_base["wpn"].mindam = 1;
    auto& skill = test.skill(kSkill, "Skill");
    World world(&test.data, -1, -1);
    auto& actor = *world.actor;
    actor.character.items.push_back({ .code = "wpn", .location = d2d::d2s::item_location::kEquipped, .slot = d2d::d2s::body_location::kRightArm });
    actor.attack_skill = kSkill;

    for (const auto& row : kCases) {
        info.type = kTypes[std::size_t(row.weapon)];
        test.data.rules.item_base["wpn"].stackable = row.throwable != 0;
        skill.range = kRanges[std::size_t(row.range)];
        skill.itypea1 = row.itype < 0 ? "" : kTypes[std::size_t(row.itype)];
        std::vector<d2d::rules::PassiveStat> passives;
        for (const auto& entry : row.entries)
            if (entry.stat != 0) passives.push_back({ entry.stat, entry.value, kTypes[std::size_t(entry.type)] });
        d2d::rules::StatSum sum{};
        static_cast<void>(world.fight.player_fighter(nullptr, nullptr, &passives, &sum));
        for (std::size_t which = 0; which < row.mastery.size(); ++which) {
            const auto got = sum[d2d::d2s::kPassiveMasteryMeleeToHit + which];
            if (got != row.mastery[which]) std::printf("row %td kind %zu: %lld, game.exe %d\n", &row - kCases, which, static_cast<long long>(got), row.mastery[which]);
            assert(got == row.mastery[which]);
        }
    }
    std::printf("OK: %zu rows of FUN_00645830\n", std::size(kCases));
    return 0;
} catch (const std::exception& error) {
    std::printf("test_weapon_mastery: %s\n", error.what());
    return 1;
}
