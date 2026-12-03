// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// An armor and a shield slow their wearer's walk by their armor.txt speed: the
// player's and the merc's (FUN_00557ab0's stat 67, tools/emu/item_speed.py).
// Needs the data.

#include <ai/units.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <d2s_items.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <rules.hpp>
#include <world.hpp>

#include <algorithm>
#include <cassert>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <string_view>
#include <utility>

namespace fs = std::filesystem;
using namespace d2d::game;

namespace {

d2d::d2s::Item worn(const char* code, int slot) {
    d2d::d2s::Item item;
    item.code = code;
    item.location = d2d::d2s::item_location::kEquipped;
    item.slot = std::uint8_t(slot);
    item.max_durability = item.durability = 50;
    item.identified = true;
    return item;
}

}  // namespace

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::puts("SKIP: no d2data.mpq (D2_MPQ_DIR)"); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data);
    if (!data->patched) { std::puts("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)"); return D2D_TEST_SKIPPED; }
    namespace slots = d2d::d2s::body_location;

    d2d::rules::Rng rng(7);
    auto made = new_character(*data, 0, "Archer", false, true, rng);
    Character character;
    character.character_class = 0;
    character.name = "Archer";
    character.header = made.header;
    character.stats = made.stats;
    character.items = made.items;
    character.panel = panel_stats(*data, character.header, character.items, character.stats);
    World world(&*data, -1, -1);
    world.enter(character);
    auto& fight = world.fight;
    auto& actor = *world.actor;

    // The player: plate mail 10, a tower shield 10, leather 0, a weapon's speed no part of it.
    const auto walk = [&](auto&&... items) {
        actor.character.items.clear();
        (actor.character.items.push_back(std::forward<decltype(items)>(items)), ...);
        fight.update_fighters(40000);
        return actor.player_combat.velocity_pct;
    };
    const auto bare = walk();
    assert(bare == 0);
    const auto leather = walk(worn("lea", slots::kTorso));
    assert(leather == 0);
    const auto ring_mail = walk(worn("rng", slots::kTorso));
    assert(ring_mail == -5);
    const auto plate = walk(worn("plt", slots::kTorso));
    assert(plate == -10);
    const auto plate_and_tower = walk(worn("plt", slots::kTorso), worn("tow", slots::kLeftArm));
    assert(plate_and_tower == -20);
    const auto sword = walk(worn("ssd", slots::kRightArm));
    assert(sword == 0);
    auto carried = worn("plt", slots::kTorso);
    carried.location = d2d::d2s::item_location::kStored;
    const auto with_carried = walk(std::move(carried));
    assert(with_carried == 0);
    actor.character.items.clear();
    fight.update_fighters(40000);
    std::puts("OK: worn armor and shields slow the player's walk by their speed");

    // A merc's walk: a frame along x, the armor's share of its base 75 %.
    const auto* moor = data->level(d2d::rules::level_ids::kBloodMoor);
    assert(moor);
    Level open = *moor;
    std::ranges::fill(open.walk, std::uint16_t(0));
    world.level = &open;
    const Crowd crowd;
    const auto hire = [&](std::string_view id) {
        for (const auto& [row, merc] : data->mercs)
            if (merc.npc.id == id) {
                actor.character.header.merc_type = std::uint16_t(row);
                actor.character.header.merc_seed = 7;
                actor.character.header.merc_dead = false;
                world.spawn_merc();
                return actor.merc.has_value();
            }
        return false;
    };
    const auto merc_step = [&](const char* armor) {
        actor.character.merc_items.clear();
        if (armor) actor.character.merc_items.push_back(worn(armor, slots::kTorso));
        const bool hired = hire("roguehire");
        assert(hired);
        auto& merc = *actor.merc;
        merc.unit.x = merc.unit.y = 10.5f;
        merc.mode = "WL"; merc.unit.walking = true; merc.unit.mode_ms = 40000 - 40; merc.mode_until = 0; merc.next_act = 140000;
        merc.unit.path = { { merc.unit.x + 40, merc.unit.y } };
        merc.move_pct = 0;
        actor.merc_chase = false; actor.merc_target = -1;
        fight.merc_turn(40000, 0.04f, crowd, false);
        return std::lround(double(merc.unit.x - 10.5f) * 5 * 4096);
    };
    const auto rogue = data->monsters.by_id.at("roguehire");
    const auto expected = [&](int percent) { return std::lround(double(path_velocity(data->monsters.types[std::size_t(rogue)].velocity, percent))); };
    const auto bare_step = merc_step(nullptr), plate_step = merc_step("plt");
    assert(bare_step == expected(75));
    assert(plate_step == expected(65));
    std::puts("OK: a merc in plate mail walks 10 points slower");

    return 0;
} catch (const std::exception& error) {
    std::printf("test_armor_speed: %s\n", error.what());
    return 1;
}
