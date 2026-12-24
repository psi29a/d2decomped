// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A hotkey's or a hand's charged skill in the save (FUN_00568dc0, FUN_00569ec0, FUN_0056af80; tools/emu/
// golem_hotkey_save.py): the word's high half is the place of the item it comes from in the save's own list, from 1; the
// World keeps the item's id between, and a place names the same item whatever the order in the bags. Needs the game data.

#include <character.hpp>
#include <character_store.hpp>
#include <d2s.hpp>
#include <d2s_items.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <hotkey.hpp>
#include <rules.hpp>
#include <wear.hpp>
#include <world.hpp>

#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <utility>

using namespace d2d::game;
namespace fs = std::filesystem;

int main() try {
    {
        d2d::d2s::Header header;
        header.hotkeys.fill(0xffff);
        header.hotkeys[0] = 0x00038036;                     // game.exe's: skill 0x36, the left button, the third item's
        header.hotkeys[1] = 0xffffffff;
        header.left_skill = 0x00020001; header.right_skill = 54; header.left_swap = 0x00050003;
        const auto places = d2d::d2s::take_places(header);
        assert(places.hotkeys[0] == 3 && places.hotkeys[1] == 0 && places.hotkeys[2] == 0 && places.left == 2 && places.right == 0);
        assert(header.hotkeys[0] == 0x8036 && header.hotkeys[2] == 0xffff && header.left_skill == 1 && header.right_skill == 54 && header.left_swap == 3);
        d2d::d2s::put_places(header, places);
        assert(header.hotkeys[0] == 0x00038036 && (header.hotkeys[1] & 0xffff) == 0xffff && header.left_skill == 0x00020001 && header.right_skill == 54);
    }
    std::puts("OK: the words");

    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::puts("SKIP the rest: no d2data.mpq (D2_MPQ_DIR)"); return 0; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data && data->item_tables);
    if (!data->patched) { std::puts("SKIP the rest: needs the 1.14d data (D2_PATCH_INSTALLER)"); return 0; }
    d2d::rules::Rng rng{ 7 };
    auto made = new_character(*data, d2d::d2s::kBarbarian, "Zapper", false, true, rng);
    Character character;
    character.character_class = d2d::d2s::kBarbarian;
    character.name = "Zapper";
    character.expansion = true;
    character.header = std::move(made.header);
    character.stats = std::move(made.stats);
    character.items = std::move(made.items);
    character.panel = panel_stats(*data, character.header, character.items, character.stats);
    // The weapon in hand is written last whatever its place in the list: give it a key, and the last item another.
    const auto weapon = std::size_t(d2d::rules::hand_index(character.items, d2d::d2s::body_location::kRightArm));
    const std::size_t other = weapon == 0 ? 1 : 0;
    assert(weapon < character.items.size() && character.items.size() > 1);
    character.items[weapon].ilvl = 7; character.items[other].ilvl = 9;       // to know them by in the save
    character.header.hotkeys[0] = std::uint32_t(weapon + 1) << 16 | 54u;
    character.header.hotkeys[1] = std::uint32_t(other + 1) << 16 | 0x8000u | 36u;
    character.header.hotkeys[2] = 0x00630000u | 36u;                          // no such item
    character.header.right_skill = std::uint32_t(weapon + 1) << 16 | 54u;

    World world(&*data, -1, -1);
    world.enter(character);
    auto& hero = *world.actor;
    assert(hero.charged.hotkeys[0] == hero.character.items[weapon].id && hero.charged.hotkeys[1] == hero.character.items[other].id);
    assert(hero.charged.hotkeys[2] == -1 && hero.charged.right == hero.character.items[weapon].id && hero.charged.left == -1);
    assert(hero.character.header.hotkeys[0] == 54 && hero.character.header.hotkeys[1] == (0x8000u | 36u) && hero.character.header.right_skill == 54);
    const auto written = world.save_bytes({});
    assert(written);
    const auto header = d2d::d2s::parse_header(*written);
    const auto items = d2d::d2s::parse_items(*written, *data->item_tables);
    const auto named = [&](std::uint32_t word) { return items.at(std::size_t(word >> 16) - 1).ilvl; };
    assert(named(header.hotkeys[0]) == 7 && named(header.hotkeys[1]) == 9 && header.hotkeys[2] == 36 && named(header.right_skill) == 7);
    assert((header.hotkeys[1] & 0xffff) == (0x8000u | 36u) && header.left_skill >> 16 == 0);

    // The item gone, the key holds the bare skill.
    hero.character.items.erase(hero.character.items.begin() + std::ptrdiff_t(other));
    const auto later = world.save_bytes(*written);
    assert(later && d2d::d2s::parse_header(*later).hotkeys[1] == (0x8000u | 36u));
    std::puts("OK: a place names its item");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_hotkey_items: %s\n", error.what());
    return 1;
}
