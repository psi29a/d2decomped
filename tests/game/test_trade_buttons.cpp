// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The trade's buttons on d2d's World against game.exe's FUN_00568060, press by press: both states, both gold offers
// and whether the exchange was reached. The table is tools/emu/trade_buttons.py's (--cases). Made-up data.
#include "../test_data.hpp"

#include <character.hpp>
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <protocol.hpp>
#include <world.hpp>

#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <sstream>

using namespace d2d::game;
using Button = cmd::TradeButton;

namespace {

struct Case {
    std::array<int, 2> purse, level;
    const char* steps;    // each: who (0 the asker), the button, its value, an item in hand
    const char* after;    // each: the asker's state, the other's, their gold offers, the exchange reached
};

constexpr Case kCases[] = {
#include "../trade_buttons_cases.inc"
};

// A living character with that purse and level.
Character character_with(const char* name, int gold, int level) {
    Character character;
    character.name = name;
    character.stats.values[d2d::d2s::kLevel] = level;
    character.stats.values[d2d::d2s::kGold] = gold;
    character.stats.values[d2d::d2s::kLife] = character.stats.values[d2d::d2s::kMaxLife] = 100 << 8;
    return character;
}

// One case's presses; false at the first that leaves other than game.exe's.
bool same(const GameData& data, const Case& given) {
    World world(&data, -1, -1);
    world.now = 100000;
    world.enter(character_with("One", given.purse[0], given.level[0]));
    auto& other = world.join(character_with("Two", given.purse[1], given.level[1]), true);
    auto& asker = world.lead();
    other.player.x = asker.player.x; other.player.y = asker.player.y;
    world.act_as(asker);
    world.apply(cmd::TradeWith{ other.id }, world.now);
    std::istringstream steps(given.steps), after(given.after);
    int who = 0, button = 0, value = 0, hand = 0;
    while (steps >> who >> button >> value >> hand) {
        auto& player = who == 0 ? asker : other;
        if (hand) player.held.emplace().id = 9000;
        world.act_as(player);
        world.apply(Button{ Button::Kind(button), button == Button::accept ? player.trade.revision : std::uint32_t(value) }, world.now);
        if (hand) player.held.reset();
        std::array<int, 5> game{};
        for (int& field : game) after >> field;
        const std::array<int, 5> ours{ int(asker.trade.state), int(other.trade.state), asker.trade.gold, other.trade.gold, world.trades_done };
        if (!after || ours != game) {
            std::fprintf(stderr, "\"%s\", at %d %d %d: %d %d %d %d %d, game.exe %d %d %d %d %d\n", given.steps, who, button, value,
                         ours[0], ours[1], ours[2], ours[3], ours[4], game[0], game[1], game[2], game[3], game[4]);
            return false;
        }
    }
    return true;
}

}  // namespace

// Every case of the table.
int main() try {
    d2d::test::TestData made;
    auto& town = made.data.town;
    town.id = d2d::rules::level_ids::kRogueEncampment;
    town.ds1 = d2d::ds1::Map(16, 16, 1, 1);
    town.walk.assign(80 * 80, 0);
    town.start = { 8.f, 8.f };
    int failed = 0;
    for (const auto& given : kCases) failed += !same(made.data, given);
    assert(failed == 0);
    std::puts("OK: the trade's buttons as game.exe's");
    return failed == 0 ? 0 : 1;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_trade_buttons: %s\n", error.what());
    return 1;
}
