// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Through the real World, at an open store: a potion lifted out of the belt
// sells from the hand (FUN_00579510: the cursor's item, mode 4, leaves by
// FUN_0055eea0), with the sale's item_gold (S->C 0x2a result 1, FUN_004b53f0
// 0x4b5426: Sounds.txt 0xdd). A buy plays the stock item's dropsound
// (FUN_004b2650 0x4b27bf keeps FUN_004c1d60 of it; FUN_004b53f0 0x4b545c
// plays it on result 0).
// Made-up rows (test_data.hpp): the rule, not the game's numbers.

#include <cues.hpp>
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <protocol.hpp>
#include <rules.hpp>
#include <test_data.hpp>
#include <world.hpp>
#include <world/events.hpp>

#include <algorithm>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <string>
#include <variant>

using namespace d2d::game;

int main() try {
    d2d::test::TestData test;
    auto& data = test.data;
    constexpr int kGoldSound = 1, kPotionSound = 2;
    data.sound_index["item_gold"] = kGoldSound;
    data.sound_index["item_potion"] = kPotionSound;
    data.rules.item_info["hp1"].drop_sound = "item_potion";
    data.rules.item_base["hp1"].cost = 30;

    World world(&data, -1, -1);
    Level open;
    open.ds1 = d2d::ds1::Map(16, 16, 1, 1);
    open.walk.assign(80 * 80, 0);
    world.level = &open;
    world.fight.enter(&open);
    auto* actor = world.actor;
    auto& items = actor->character.items;
    const std::uint32_t now = 1000 * kTickMs;
    const auto heard = [&](int sound) { return std::ranges::count(world.cues.due, sound, &Cues::Cue::sound); };

    // A store open, one potion in stock.
    actor->store.npc = 0;
    actor->store.tabs[0].push_back({ .code = "hp1", .id = 900 });
    actor->store.perm.push_back("hp1");   // a perm item: buying it doesn't use it up

    // A potion out of the belt into the hand, then sold from there: paid, gone, the gold's jingle.
    d2d::d2s::Item potion;
    potion.code = "hp1";
    potion.id = 1;
    potion.location = d2d::d2s::item_location::kBelt;
    potion.column = 0;
    potion.identified = true;
    items.push_back(potion);
    world.apply(cmd::ToCursor{ potion.id }, now);
    assert(actor->held && actor->held->id == potion.id);
    actor->character.stats.values[d2d::d2s::kLevel] = 1;   // a purse that holds 10000
    actor->character.stats.values[d2d::d2s::kGold] = 0;
    world.cues.due.clear();
    world.apply(cmd::Sell{ potion.id }, now);
    assert(!actor->held);
    assert(std::ranges::find(items, potion.id, &d2d::d2s::Item::id) == items.end());
    assert(actor->character.stats.get(d2d::d2s::kGold) > 0);
    assert(heard(kGoldSound) == 1);
    std::printf("ok: a belt potion sells from the hand\n");

    // Bought: the stock potion's dropsound, as the buy's answer comes.
    actor->character.stats.values[d2d::d2s::kGold] = 100'000;
    world.cues.due.clear();
    world.apply(cmd::Buy{ 900, false }, now);
    assert(std::ranges::count(items, std::string("hp1"), &d2d::d2s::Item::code) == 1);
    assert(heard(kPotionSound) == 1);
    // Refused (no gold): no sound.
    actor->character.stats.values[d2d::d2s::kGold] = 0;
    world.cues.due.clear();
    actor->events.clear();
    world.apply(cmd::Buy{ 900, false }, now);
    assert(std::ranges::any_of(actor->events, [](const auto& event) {
        const auto* trade = std::get_if<ev::TradeResult>(&event);
        return trade != nullptr && trade->result == d2d::rules::Trade::no_gold;
    }));
    assert(heard(kPotionSound) == 0);
    std::printf("ok: a bought potion plays its dropsound\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_store_hand_trade: %s\n", error.what());
    return 1;
}
