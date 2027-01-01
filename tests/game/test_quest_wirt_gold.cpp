// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Wirt's body's gold against game.exe's own FUN_00594630
// (tools/emu/quest_wirt_gold.py): how many piles, the quest seed, and that a
// pile with no floor ends them. No game data.
//   test_quest_wirt_gold CASES   d2d's answers, to diff with the oracle's
#include <level_ids.hpp>
#include <quest_case.hpp>
#include <quest_party.hpp>
#include <rules.hpp>
#include <world.hpp>

#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <span>
#include <stdexcept>
#include <string>
#include <utility>

using namespace d2d::game;
using d2d::test::Numbers;
namespace ids = d2d::rules::level_ids;

namespace {
constexpr d2d::test::OracleCase kCases[] = {
#include "../quest_wirt_gold_cases.inc"
};

// LOW HIGH NOFLOOR -> PILES LOW HIGH.
Numbers wirt(std::span<const int> fields) {
    d2d::test::QuestParty party(4, { ids::kTristram, ids::kTristram, ids::kTristram });
    auto& world = party.world;
    party.test.data.rules.item_info["gld"].flippy = "flp";   // none: it does not lie on the floor
    for (auto& level : party.levels) level.rooms.push_back({ .x = 0, .y = 0, .width = 20, .height = 20 });
    auto& body = party.levels[0].npcs.emplace_back();
    body.root = "objects";
    body.x = body.y = 10;
    world.fight.spawning.quests.low = std::uint32_t(fields[0]);
    world.fight.spawning.quests.high = std::uint32_t(fields[1]);
    std::uint32_t now_ms = 1000;
    world.wirt_gold.emplace(std::pair{ world.level, 0 }, World::WirtGold{ now_ms, 0, 1 });
    for (int pile = 0; !world.wirt_gold.empty(); ++pile) {
        if (pile == 40) throw std::logic_error("piles without end");
        body.x = body.y = pile == fields[2] ? -4000.f : 10.f;    // off every room: no floor, this once
        now_ms = world.wirt_gold.begin()->second.next_ms;
        world.drop_wirt_gold(now_ms);
    }
    const auto piles = std::ranges::count_if(world.loot.ground, [](const auto& drop) { return drop.item.code == "gld"; });
    return { piles, world.fight.spawning.quests.low, world.fight.spawning.quests.high };
}

Numbers answer(const std::string& kind, std::span<const int> fields) {
    if (kind != "wirt" || fields.size() != 3) throw std::invalid_argument("no such case: " + kind);
    return wirt(fields);
}
}  // namespace

int main(int argc, char** argv) try {
    return d2d::test::run_oracle_cases(kCases, answer, argc, argv);
} catch (const std::exception& error) {
    std::fprintf(stderr, "FAIL: %s\n", error.what());
    return 1;
}
