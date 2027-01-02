// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// An Identify scroll or tome read through its skill (a hotkey, srvdofunc 113 FUN_005bf3d0) is used as a click on it
// (FUN_0055e170 -> FUN_005bf240): books.txt pSpell 1's first step, FUN_005be130, sends the item's use cursor
// (S->C 0x3f, ev::UseCursor), which goes through the view codec as its event 14. The real World::read_skill_item.
// The codec part needs no data; the World part SKIPs without it.

#include <character.hpp>
#include <character_store.hpp>
#include <d2s_items.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <item_gen.hpp>
#include <replication.hpp>
#include <rules.hpp>
#include <tome_count.hpp>
#include <world.hpp>
#include <world/events.hpp>
#include <world/view.hpp>

#include <algorithm>
#include <cassert>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <string>
#include <utility>
#include <variant>

using namespace d2d::game;
namespace fs = std::filesystem;

int main() try {
    {
        GameData empty_data;
        View sent;
        sent.level = &empty_data.town;
        sent.events = { ev::UseCursor{ 41 } };
        ViewEncoder encoder;
        View received;
        const bool applied = apply_view(empty_data, encode_view(empty_data, sent, encoder), received);
        assert(applied);
        assert(received.events.size() == 1 && std::get<ev::UseCursor>(received.events[0]).item == 41);
    }
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::printf("SKIP: the World's part, no d2data.mpq (D2_MPQ_DIR)\n"); return 0; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data);
    if (!data->patched) { std::printf("SKIP: the World's part needs the 1.14d data (D2_PATCH_INSTALLER)\n"); return 0; }
    const auto& tables = data->rules;
    d2d::rules::Rng rng(7);
    constexpr int kSorceress = 1;
    auto made = new_character(*data, kSorceress, "Reader", false, true, rng);
    Character character;
    character.character_class = kSorceress;
    character.name = "Reader";
    character.header = made.header;
    character.stats = made.stats;
    std::erase_if(made.items, [](const d2d::d2s::Item& item) { return item.location != d2d::d2s::item_location::kEquipped; });
    character.items = std::move(made.items);
    auto scroll = d2d::rules::generate_item(tables, "isc", 1, 2, rng);
    scroll.location = d2d::d2s::item_location::kStored;
    scroll.panel = d2d::d2s::item_panel::kInventory;
    character.items.push_back(std::move(scroll));
    character.panel = panel_stats(*data, character.header, character.items, character.stats);
    World world(&*data, -1, -1);
    world.enter(character);
    auto* actor = world.actor;
    const auto read = std::ranges::find(actor->character.items, std::string("isc"), &d2d::d2s::Item::code);
    assert(read != actor->character.items.end());
    const int skill = d2d::rules::tome_skill(tables, *read);
    assert(skill >= 0);
    actor->events.clear();
    world.read_skill_item(skill, 1000);
    const auto cursor = std::ranges::find_if(actor->events, [](const Event& event) { return std::holds_alternative<ev::UseCursor>(event); });
    assert(cursor != actor->events.end() && std::get<ev::UseCursor>(*cursor).item == read->id);
    assert(std::ranges::contains(actor->character.items, std::string("isc"), &d2d::d2s::Item::code));   // the scroll goes at the identify, not here
    std::printf("OK: an Identify scroll read by its skill sends its use cursor (S->C 0x3f)\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_identify_hotkey: %s\n", error.what());
    return 1;
}
