// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The Hellforge's last blow against game.exe's own FUN_005b5c10 with its
// share (FUN_005b5b00) and the others' mark (LAB_005b5bb0),
// tools/emu/quest_forge_share.py: three players in a World, the first
// strikes. No game data.
//   test_quest_forge_share CASES   d2d's answers, to diff with the oracle's
#include <act4/hellforge.hpp>
#include <d2s_items.hpp>
#include <level_ids.hpp>
#include <object_ids.hpp>
#include <quest_case.hpp>
#include <quest_party.hpp>
#include <world.hpp>

#include <algorithm>
#include <cstddef>
#include <cstdio>
#include <exception>
#include <span>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>

using namespace d2d::game;
using Forge = d2d::rules::HellforgeQuest;
using d2d::test::Numbers;
namespace ids = d2d::rules::level_ids;

namespace {
constexpr d2d::test::OracleCase kCases[] = {
#include "../quest_forge_share_cases.inc"
};

// The oracle's ITEMS: the hammer, then the soulstone.
constexpr const char* kCodes[] = { Forge::kHammer, Forge::kStone };

// One `code` in the player's pack.
void carry(World::Player& player, const char* code) {
    d2d::d2s::Item item;
    item.code = code;
    player.character.items.push_back(std::move(item));
}

// PARTY (FLAGS ITEMS LEVEL PARTY)x2 -> STRIKER_FLAGS (FLAGS HAMMER_TAKEN STONE_TAKEN)x2 SHARES.
Numbers strike(std::span<const int> fields) {
    d2d::test::QuestParty party(Forge::kQuest, { ids::kRiverOfFlame, fields[3], fields[7] });
    auto& world = party.world;
    party.players[0]->party = fields[0];
    for (std::size_t index = 1; index < 3; ++index) {
        const auto player = fields.subspan(1 + 4 * (index - 1), 4);
        party.set(index, player[0], player[3]);
        for (std::size_t part = 0; part < std::size(kCodes); ++part)
            if ((player[1] >> part & 1) != 0) carry(*party.players[index], kCodes[part]);
    }
    carry(*party.players[0], Forge::kHammer);
    auto& hammer = party.players[0]->character.items.back();
    hammer.location = d2d::d2s::item_location::kEquipped;
    hammer.slot = d2d::d2s::body_location::kRightArm;
    auto& forge = party.levels[0].npcs.emplace_back();
    forge.root = "objects";
    forge.operate_fn = d2d::rules::operate_fn::kHellforge;
    world.hellforge.forge_mode = 2;                  // the soulstone set, one blow left
    world.hellforge.blows = Forge::kBlows - 1;
    world.operate(0, 1000);
    if (world.hellforge.forge_mode != 3) throw std::logic_error("the last blow did not land");
    Numbers out{ party.word(0) };
    for (std::size_t index = 1; index < 3; ++index) {
        const auto had = fields[1 + 4 * (index - 1) + 1];
        out.push_back(party.word(index));
        for (std::size_t part = 0; part < std::size(kCodes); ++part) {
            const auto left = std::ranges::count(party.players[index]->character.items, std::string_view(kCodes[part]),
                                                 [](const auto& item) { return std::string_view(item.code); });
            out.push_back((had >> part & 1) - left);
        }
    }
    out.push_back(world.gem_shares);
    return out;
}

// d2d's answer to one case line.
Numbers answer(const std::string& kind, std::span<const int> fields) {
    if (kind != "strike" || fields.size() != 9) throw std::invalid_argument("no such case: " + kind);
    return strike(fields);
}
}  // namespace

// The frozen cases against d2d, or a case file's answers.
int main(int argc, char** argv) try {
    return d2d::test::run_oracle_cases(kCases, answer, argc, argv);
} catch (const std::exception& error) {
    std::fprintf(stderr, "FAIL: %s\n", error.what());
    return 1;
}
