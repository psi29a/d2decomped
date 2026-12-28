// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
#include <d2s_items.hpp>
#include <player_trade.hpp>
#include <rules.hpp>

#include <algorithm>
#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <string>
#include <string_view>
#include <tuple>
#include <vector>

using d2d::d2s::Item;
using d2d::rules::TradeFailure;
using d2d::rules::TradeResult;
using d2d::rules::TradeSide;

namespace {

struct Scenario {
    std::string_view name;
    std::array<std::string_view, 2> packs, offers, initial;
    std::array<int, 2> gold, level, amounts;
    int refuse;
    TradeFailure failure;
    int side;
    std::array<int, 2> balance;
    std::array<std::string_view, 2> moved;
};

// FUN_00567c70, FUN_0063e370 and FUN_00567b00. The fixture uses stock fit
// and player-grid placement, then feeds those results into stock acceptance.
constexpr Scenario kCases[] = {
#include "trade_rules_cases.inc"
};

// FUN_005672d0 as FUN_00567c70 calls it: whose items the pickup gates are
// asked about, in what order, and what they come to.
struct GateCase {
    std::array<std::string_view, 2> items;   // each item's page, then y or n (may be taken)
    bool passes;
    std::string_view asked;                  // each question's giver, then the item's place in the list
};

constexpr GateCase kGateCases[] = {
#include "trade_takeable_cases.inc"
};

// FUN_00567070: what a traded ear or personalized item carries over.
struct NamedCase {
    std::string_view kind, name;
    int level;
    bool own_flag, hardcore;                      // the ear's 0x8000, and its giver's mode
    std::string_view arrives;
    int arrives_level;
    bool arrives_hardcore;
};

constexpr NamedCase kNamedCases[] = {
#include "trade_ear_cases.inc"
};

constexpr int kColumns = 4;
constexpr int kRows = 4;

Item placed(char shape, int cell, int id) {
    Item item;
    item.id = id;
    item.code = std::string(1, shape);
    item.panel = d2d::d2s::item_panel::kInventory;
    item.column = cell % kColumns;
    item.row = cell / kColumns;
    item.identified = true;
    item.flags = 0x10;
    if (shape == 'b') {
        item.socketed = true;
        item.socketed_items.push_back(Item{ .code = "gem", .location = d2d::d2s::item_location::kSocketed });
    }
    return item;
}

int cell_of(char token) {
    return token <= '9' ? token - '0' : token - 'a' + 10;
}

auto item_state(const std::vector<Item>& inventory) {
    using Snapshot = std::tuple<int, std::string, int, int, int, int, bool, std::uint32_t, bool, std::string>;
    std::vector<Snapshot> items;
    for (const auto& item : inventory)
        items.emplace_back(item.id, item.code, item.location, item.panel, item.column, item.row, item.identified, item.flags,
                           item.socketed, item.socketed_items.empty() ? "" : item.socketed_items.front().code);
    return items;
}

void run(const d2d::rules::Tables& tables, const Scenario& scenario) {
    std::array<std::vector<Item>, 2> packs, expected, originals;
    std::array<std::vector<int>, 2> ids;
    auto gold = scenario.gold;
    for (std::size_t side = 0; side < packs.size(); ++side) {
        const int base = static_cast<int>(side) * 100;
        for (std::size_t cell = 0; cell < scenario.packs[side].size(); ++cell)
            if (scenario.packs[side][cell] == '#') packs[side].push_back(placed('s', static_cast<int>(cell), base + static_cast<int>(cell)));
        Item stash = placed('b', 0, base + 50);
        stash.panel = d2d::d2s::item_panel::kStash;
        packs[side].push_back(stash);
        expected[side] = packs[side];
        for (std::size_t i = 0; i < scenario.offers[side].size(); ++i) {
            const int id = base + 60 + static_cast<int>(i);
            packs[side].push_back(placed(scenario.offers[side][i], cell_of(scenario.initial[side][i]), id));
            ids[side].push_back(id);
        }
        // The inventory list orders the moves. The selection's order is immaterial.
        std::ranges::reverse(ids[side]);
    }
    originals = packs;
    std::array checks{ 0, 0 };
    const auto may_receive = [&](int side) {
        return [&, side](const Item&) {
            ++checks[std::size_t(side)];
            return scenario.refuse != side;
        };
    };
    const auto result = d2d::rules::accept_player_trade(tables,
        TradeSide{ packs[0], gold[0], scenario.level[0], kColumns, kRows, scenario.amounts[0], ids[0], may_receive(0) },
        TradeSide{ packs[1], gold[1], scenario.level[1], kColumns, kRows, scenario.amounts[1], ids[1], may_receive(1) });
    if (result != TradeResult{ scenario.failure, scenario.side })
        std::fprintf(stderr, "%.*s: got trade failure %d for side %d\n", static_cast<int>(scenario.name.size()), scenario.name.data(),
                     static_cast<int>(result.failure), result.side);
    assert((result == TradeResult{ scenario.failure, scenario.side }));
    assert(gold == scenario.balance);
    if (scenario.failure == TradeFailure::none) {
        for (std::size_t side = 0; side < packs.size(); ++side)
            for (std::size_t i = 0; i < scenario.moved[side].size(); ++i)
                expected[side].push_back(placed(scenario.offers[1 - side][i], cell_of(scenario.moved[side][i]),
                                                static_cast<int>(1 - side) * 100 + 60 + static_cast<int>(i)));
    } else {
        expected = originals;
    }
    if (scenario.failure == TradeFailure::no_room || scenario.failure == TradeFailure::insufficient_gold || scenario.failure == TradeFailure::gold_cap)
        assert((checks == std::array{ 0, 0 }));
    if (scenario.failure == TradeFailure::move_failed)
        assert(checks[0] + checks[1] == static_cast<int>(ids[0].size() + ids[1].size()));
    for (std::size_t side = 0; side < packs.size(); ++side)
        assert(item_state(packs[side]) == item_state(expected[side]));
}

void gates(const d2d::rules::Tables& tables, const GateCase& scenario) {
    constexpr char kTradePage = '2';
    std::array<std::vector<Item>, 2> packs;
    std::array<std::vector<int>, 2> ids;
    std::array gold{ 0, 0 };
    for (std::size_t side = 0; side < packs.size(); ++side)
        for (std::size_t at = 0; at + 1 < scenario.items[side].size(); at += 2) {
            const int place = static_cast<int>(at / 2);
            const char page = scenario.items[side][at];
            auto& item = packs[side].emplace_back(placed('s', place, static_cast<int>(side) * 10 + place));
            if (page == '3') item.panel = d2d::d2s::item_panel::kCube;
            if (page == '4') item.panel = d2d::d2s::item_panel::kStash;
            if (page == kTradePage) ids[side].push_back(item.id);
        }
    std::string asked;
    const auto may_receive = [&](std::size_t taker) {
        return [&, giver = 1 - taker](const Item& item) {
            const int place = item.id % 10;
            asked += static_cast<char>('0' + giver);
            asked += static_cast<char>('0' + place);
            return scenario.items[giver][static_cast<std::size_t>(place) * 2 + 1] == 'y';
        };
    };
    const auto result = d2d::rules::accept_player_trade(tables, TradeSide{ packs[0], gold[0], 1, kColumns, kRows, 0, ids[0], may_receive(0) },
                                                        TradeSide{ packs[1], gold[1], 1, kColumns, kRows, 0, ids[1], may_receive(1) });
    assert((result.failure == TradeFailure::none) == scenario.passes);
    assert(scenario.passes || result.failure == TradeFailure::item_refused);
    assert(asked == scenario.asked);
}

void keeps_names(const d2d::rules::Tables& tables, const NamedCase& scenario) {
    constexpr std::uint32_t kHardcoreEar = 0x8000;
    constexpr std::uint32_t kPersonalized = 0x1000000;
    std::vector<Item> giver{ placed('s', 0, 1) };
    std::vector<Item> taker;
    auto& given = giver.front();
    if (scenario.kind == "ear") {
        given.code = "ear";
        given.ear_level = scenario.level;
        // game.exe takes the giver's; an ear in play has the same (item_copy_ear_fields.py), so the copy keeps it.
        assert(scenario.own_flag == scenario.hardcore);
        if (scenario.own_flag) given.flags |= kHardcoreEar;
    }
    if (scenario.kind == "personal") {
        given.personalized = true;
        given.flags |= kPersonalized;
    }
    given.owner = scenario.name;
    int giver_gold = 0;
    int taker_gold = 0;
    const std::array offer{ 1 };
    const auto allow = [](const Item&) { return true; };
    const auto result = d2d::rules::accept_player_trade(tables, TradeSide{ giver, giver_gold, 1, kColumns, kRows, 0, offer, allow },
                                                        TradeSide{ taker, taker_gold, 1, kColumns, kRows, 0, {}, allow });
    assert(result.failure == TradeFailure::none);
    assert(giver.empty() && taker.size() == 1);
    const auto& arrived = taker.front();
    assert(arrived.owner == scenario.arrives);
    assert(arrived.ear_level == scenario.arrives_level);
    assert(((arrived.flags & kHardcoreEar) != 0) == scenario.arrives_hardcore);
    assert(arrived.personalized == (scenario.kind == "personal"));
}

void invalid_offers(const d2d::rules::Tables& tables) {
    std::vector<Item> first_pack{ placed('s', 0, 10), placed('s', 2, 20) };
    first_pack[1].panel = d2d::d2s::item_panel::kStash;
    std::vector<Item> second_pack{ placed('s', 1, 30) };
    int gold_a = 20;
    int gold_b = 30;
    const auto before_a = item_state(first_pack);
    const auto before_b = item_state(second_pack);
    const auto allow = [](const Item&) { return true; };
    const TradeSide second{ second_pack, gold_b, 1, kColumns, kRows, 10, {}, allow };
    for (const auto& ids : { std::vector{ 99 }, std::vector{ 10, 10 }, std::vector{ 20 } }) {
        const TradeSide first{ first_pack, gold_a, 1, kColumns, kRows, 10, ids, allow };
        assert((d2d::rules::accept_player_trade(tables, first, second) == TradeResult{ TradeFailure::invalid, 0 }));
        assert(item_state(first_pack) == before_a && item_state(second_pack) == before_b);
        assert(gold_a == 20 && gold_b == 30);
    }
}

}  // namespace

int main() try {
    d2d::rules::Tables tables;
    tables.item_info["s"].width = 1;
    tables.item_info["s"].height = 1;
    tables.item_info["w"].width = 2;
    tables.item_info["w"].height = 1;
    tables.item_info["t"].width = 1;
    tables.item_info["t"].height = 2;
    tables.item_info["b"].width = 2;
    tables.item_info["b"].height = 2;
    tables.item_info["ear"].width = 1;
    tables.item_info["ear"].height = 1;
    for (const auto& scenario : kCases) run(tables, scenario);
    for (const auto& scenario : kGateCases) gates(tables, scenario);
    for (const auto& scenario : kNamedCases) keeps_names(tables, scenario);
    invalid_offers(tables);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_player_trade: %s\n", error.what());
    return 1;
}
