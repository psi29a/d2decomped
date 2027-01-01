// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Khalim's chests against game.exe's own functions (tools/emu/
// quest_khalim_chests.py): three players in a World open the heart's, the
// eye's and the brain's (FUN_005b8860, FUN_005b8940, FUN_005b8a20): who gets
// a part, the gold and the quest seed. No game data.
//   test_quest_khalim_chests CASES   d2d's answers, to diff with the oracle's
#include <d2s_items.hpp>
#include <level_ids.hpp>
#include <object_ids.hpp>
#include <quest_case.hpp>
#include <quest_party.hpp>
#include <quests_act3.hpp>
#include <rules.hpp>
#include <world.hpp>

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <span>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>

using namespace d2d::game;
using Khalim = d2d::rules::KhalimQuest;
using d2d::test::Numbers;
namespace ids = d2d::rules::level_ids;

namespace {
constexpr d2d::test::OracleCase kCases[] = {
#include "../quest_khalim_chests_cases.inc"
};

// OperateFn MODE ITEMS ITEMS ITEMS LOW HIGH.
Numbers chest(std::span<const int> fields) {
    d2d::test::QuestParty party(Khalim::kQuest, { ids::kSpiderCavern, ids::kSpiderCavern, ids::kSpiderCavern });
    auto& world = party.world;
    const std::string_view part = fields[0] == d2d::rules::operate_fn::kKhalimHeart ? Khalim::kHeartCode
                                : fields[0] == d2d::rules::operate_fn::kKhalimEye ? Khalim::kEyeCode : Khalim::kBrainCode;
    party.test.data.rules.item_info[std::string(part)].flippy = "flp";   // none: it does not lie on the floor
    party.test.data.rules.item_info["gld"].flippy = "flp";
    for (auto& level : party.levels) level.rooms.push_back({ .x = 0, .y = 0, .width = 20, .height = 20 });
    for (std::size_t index = 0; index < 3; ++index) {
        for (const auto& [bit, code] : { std::pair<int, std::string_view>{ 1, part }, std::pair<int, std::string_view>{ 2, Khalim::kWillCode } })
            if ((fields[2 + index] & bit) != 0) {
                d2d::d2s::Item item;
                item.code = code;
                party.players[index]->character.items.push_back(std::move(item));
            }
        party.players[index]->player.x = party.players[index]->player.y = 10;
    }
    auto& object = party.levels[0].npcs.emplace_back();
    object.root = "objects";
    object.operate_fn = fields[0];
    object.x = object.y = 10;
    world.fight.spawning.quests.low = std::uint32_t(fields[5]);
    world.fight.spawning.quests.high = std::uint32_t(fields[6]);
    const bool shut = fields[1] == 0;
    if (!shut) world.operated[{ world.level, 0 }] = 500;
    world.operate(0, 1000);
    // How many of `code` lie on the floor.
    const auto dropped = [&](std::string_view code) {
        return std::ranges::count_if(world.loot.ground, [&](const auto& drop) { return drop.item.code == code; });
    };
    return { shut && world.operated.contains({ world.level, 0 }), dropped(part), dropped("gld"), world.fight.spawning.quests.low,
             world.fight.spawning.quests.high };
}

// d2d's answer to one case line.
Numbers answer(const std::string& kind, std::span<const int> fields) {
    if (kind != "chest" || fields.size() != 7) throw std::invalid_argument("no such case: " + kind);
    return chest(fields);
}
}  // namespace

// The frozen cases against d2d, or a case file's answers.
int main(int argc, char** argv) try {
    return d2d::test::run_oracle_cases(kCases, answer, argc, argv);
} catch (const std::exception& error) {
    std::fprintf(stderr, "FAIL: %s\n", error.what());
    return 1;
}
