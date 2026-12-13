// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Through the real World, at Akara's store: a potion lifted out of the belt
// sells from the hand (FUN_00579510: the cursor's item, mode 4, leaves by
// FUN_0055eea0), with the sale's item_gold (S->C 0x2a result 1, FUN_004b53f0
// 0x4b5426: Sounds.txt 0xdd). A buy plays the stock item's dropsound
// (FUN_004b2650 0x4b27bf keeps FUN_004c1d60 of it; FUN_004b53f0 0x4b545c
// plays it on result 0). Needs the data; SKIPs without it.

#include <character.hpp>
#include <character_store.hpp>
#include <cues.hpp>
#include <d2s_items.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <item_text.hpp>
#include <level.hpp>
#include <monster_ids.hpp>
#include <npc.hpp>
#include <protocol.hpp>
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
#include <vector>

using namespace d2d::game;
namespace fs = std::filesystem;

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq (D2_MPQ_DIR)\n"); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data && !data->town.walk.empty());

    d2d::rules::Rng rng(7);
    constexpr int kSorceress = 1;
    auto made = new_character(*data, kSorceress, "Trader", false, true, rng);
    Character character;
    character.character_class = kSorceress;
    character.name = "Trader";
    character.header = made.header;
    character.stats = made.stats;
    character.items = made.items;
    character.panel = panel_stats(*data, character.header, character.items, character.stats);
    World world(&*data, -1, -1);
    world.enter(character);
    auto* actor = world.actor;
    auto& items = actor->character.items;
    const std::uint32_t now = 1000 * kTickMs;
    const auto heard = [&](const std::string& name) {
        const auto found = data->sound_index.find(name);
        assert(found != data->sound_index.end());
        return std::ranges::count(world.cues.due, found->second, &Cues::Cue::sound);
    };

    const auto& npcs = world.level->npcs;
    const auto akara = std::ranges::find(npcs, d2d::rules::monster_ids::kAkara, &Npc::hc_idx);
    assert(akara != npcs.end());
    world.apply(cmd::OpenTrade{ int(akara - npcs.begin()), false }, now);
    assert(actor->store.npc >= 0);

    // A potion out of the belt into the hand, then sold from there: paid, gone, the gold's jingle.
    std::erase_if(items, [](const d2d::d2s::Item& item) { return item.location == d2d::d2s::item_location::kBelt; });
    d2d::d2s::Item potion;
    potion.code = "hp1";
    potion.id = world.loot.next_id++;
    potion.location = d2d::d2s::item_location::kBelt;
    potion.column = 0;
    potion.identified = true;
    items.push_back(potion);
    world.apply(cmd::ToCursor{ potion.id }, now);
    assert(actor->held && actor->held->id == potion.id);
    const auto purse = actor->character.stats.get(d2d::d2s::kGold);
    world.cues.due.clear();
    world.apply(cmd::Sell{ potion.id }, now);
    assert(!actor->held);
    assert(std::ranges::find(items, potion.id, &d2d::d2s::Item::id) == items.end());
    assert(actor->character.stats.get(d2d::d2s::kGold) > purse);
    assert(heard("item_gold") == 1);
    std::printf("ok: a belt potion sells from the hand\n");

    // Bought: the stock potion's dropsound, as the buy's answer comes.
    actor->character.stats.values[d2d::d2s::kGold] = 100'000;
    int stock_id = -1;
    std::string sound;
    for (const auto& tab : actor->store.tabs)
        for (const auto& stocked : tab)
            if (stock_id < 0 && stocked.code == "hp1") { stock_id = stocked.id; sound = item_sound(*data, stocked, false); }
    assert(stock_id >= 0 && !sound.empty());
    world.cues.due.clear();
    world.apply(cmd::Buy{ stock_id, false }, now);
    assert(heard(sound) == 1);
    // Refused (no gold): no sound.
    actor->character.stats.values[d2d::d2s::kGold] = 0;
    world.cues.due.clear();
    world.apply(cmd::Buy{ stock_id, false }, now);
    assert(heard(sound) == 0);
    std::printf("ok: a bought potion plays its dropsound\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_store_hand_trade: %s\n", error.what());
    return 1;
}
