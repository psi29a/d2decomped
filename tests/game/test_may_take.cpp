// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// "May it be taken" (FUN_0055cc90), asked by both pick-ups (FUN_00563560, FUN_0055cf50): a carry1 unique the
// picker carries one of (UniqueItems +0x2c & 4: Annihilus) stays on the ground; a quest item by its Items +0x12a
// byte and code against the picker's quest flags (xyz wants quest 20 bit 5; byte 4, the malus, none once quest 3
// is done; byte 5, the scroll, none once quest 4 is), and none while one like it (the same code or a pair:
// bks / bkd) is carried or lies in the picker's corpse (FUN_0055ca40). Page 1 (the save's panel 2) doesn't count.
// Needs the game data.

#include <character.hpp>
#include <character_store.hpp>
#include <d2s.hpp>
#include <d2s_items.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <quests.hpp>
#include <rules.hpp>
#include <world.hpp>

#include <algorithm>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <string>
#include <utility>

using namespace d2d::game;
namespace fs = std::filesystem;

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::puts("SKIP: no d2data.mpq (D2_MPQ_DIR)"); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data);
    if (!data->patched) { std::puts("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)"); return D2D_TEST_SKIPPED; }
    d2d::rules::Rng rng{ 7 };
    auto made = new_character(*data, d2d::d2s::kPaladin, "Taker", false, true, rng);
    Character character;
    character.character_class = d2d::d2s::kPaladin;
    character.name = "Taker";
    character.header = std::move(made.header);
    character.stats = std::move(made.stats);
    character.items = std::move(made.items);
    character.panel = panel_stats(*data, character.header, character.items, character.stats);
    World world(&*data, -1, -1);
    world.enter(character);
    auto& actor = *world.actor;
    auto& loot = world.loot;
    auto& bits = world.quests();
    const auto quest_of = [&](const char* code) { return data->rules.item_base.at(code).quest; };
    std::fprintf(stderr, "quest bytes: xyz %d hdm %d bks %d bkd %d leg %d\n", quest_of("xyz"), quest_of("hdm"), quest_of("bks"), quest_of("bkd"), quest_of("leg"));
    assert(quest_of("hdm") == 4 && quest_of("bks") == 5 && quest_of("bkd") == 5 && quest_of("leg") == 1 && quest_of("xyz") != 0);
    const auto item = [](const char* code) {
        d2d::d2s::Item made_item;
        made_item.code = code;
        made_item.location = d2d::d2s::item_location::kStored;
        made_item.panel = 1;
        return made_item;
    };

    // Annihilus (carry1): once, wherever it's carried but page 1.
    const auto annihilus_row = std::ranges::find(data->rules.uniques, std::string("Annihilus"), &d2d::rules::Special::index);
    assert(annihilus_row != data->rules.uniques.end() && annihilus_row->carry1);
    auto annihilus = item(annihilus_row->code.c_str());
    annihilus.quality = 7;
    annihilus.unique_id = int(annihilus_row - data->rules.uniques.begin());
    assert(loot.may_take(annihilus));
    for (const int panel : { 1, 5 }) {
        auto had = annihilus;
        had.panel = panel;
        actor.character.items.push_back(std::move(had));
        assert(!loot.may_take(annihilus));
        actor.character.items.pop_back();
    }
    auto paged = annihilus;
    paged.panel = 2;
    actor.character.items.push_back(std::move(paged));
    assert(loot.may_take(annihilus));
    actor.character.items.pop_back();
    const auto torch_row = std::ranges::find(data->rules.uniques, std::string("Hellfire Torch"), &d2d::rules::Special::index);
    assert(torch_row != data->rules.uniques.end());
    auto torch = item(torch_row->code.c_str());
    torch.quality = 7;
    torch.unique_id = int(torch_row - data->rules.uniques.begin());
    actor.character.items.push_back(torch);
    assert(loot.may_take(annihilus));                                    // another row
    actor.character.items.pop_back();

    // The Potion of Life wants quest 20 bit 5.
    d2d::rules::quest::set(bits, 20, 5, false);
    assert(!loot.may_take(item("xyz")));
    d2d::rules::quest::set(bits, 20, 5);
    assert(loot.may_take(item("xyz")));

    // The malus (byte 4): none once quest 3 is done, none with one carried or in the corpse.
    d2d::rules::quest::set(bits, 3, 0, false);
    assert(loot.may_take(item("hdm")));
    d2d::rules::quest::set(bits, 3, 0);
    assert(!loot.may_take(item("hdm")));
    d2d::rules::quest::set(bits, 3, 0, false);
    actor.character.items.push_back(item("hdm"));
    assert(!loot.may_take(item("hdm")));
    actor.character.items.pop_back();
    auto& corpse = actor.corpses.emplace_back();
    corpse.items.push_back(item("hdm"));
    assert(!loot.may_take(item("hdm")));
    actor.corpses.clear();
    assert(loot.may_take(item("hdm")));

    // Byte 5: once quest 4 is done, the scroll no (game.exe spares a leg there, but the leg's byte is 1); its pair (bkd) carried, no.
    d2d::rules::quest::set(bits, 4, 0);
    assert(!loot.may_take(item("bks")) && loot.may_take(item("leg")));
    d2d::rules::quest::set(bits, 4, 0, false);
    actor.character.items.push_back(item("bkd"));
    assert(!loot.may_take(item("bks")));
    actor.character.items.pop_back();
    assert(loot.may_take(item("bks")));

    // A refused pick-up leaves it lying, the bags' and the hand's alike.
    d2d::rules::quest::set(bits, 3, 0);
    const std::uint32_t now = 1000;
    loot.place(item("hdm"), actor.player.x, actor.player.y, now);
    const auto lying = loot.ground.size();
    const auto carried = actor.character.items.size();
    loot.take(lying - 1, now);
    assert(loot.ground.size() == lying && actor.character.items.size() == carried);
    loot.take_to_cursor(lying - 1, actor.held, now);
    assert(loot.ground.size() == lying && !actor.held);
    d2d::rules::quest::set(bits, 3, 0, false);
    loot.take_to_cursor(lying - 1, actor.held, now);
    assert(loot.ground.size() == lying - 1 && actor.held && actor.held->code == "hdm");
    std::puts("may take ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_may_take: %s\n", error.what());
    return 1;
}
