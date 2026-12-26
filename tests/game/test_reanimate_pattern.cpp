// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// An item's reanimate (FUN_005c07a0 as the death ends) sets the new unit's +0xc4 bit 31 (0x5c0900) and redoes its
// pattern (FUN_00649ca0 -> FUN_00648580): the risen unit's collision is a pet's, 1 -> 3 and 2 -> 4 (UnitShape::owned),
// not the MonStats row's own; an interact row keeps its own (FUN_00457490). The rise itself runs on made-up rows; a kill with a reanimate item needs the game data
// and SKIPs without it.

#include <ai.hpp>
#include <ai/units.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <cues.hpp>
#include <d2s.hpp>
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <loot.hpp>
#include <npc.hpp>
#include <rules.hpp>
#include <test_data.hpp>
#include <uniques.hpp>
#include <world.hpp>

#include <algorithm>
#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <memory>
#include <stdexcept>
#include <string>

namespace fs = std::filesystem;
using namespace d2d::game;

namespace {

// Fight::reanimate_rise on made-up rows: a dead zombie's row of SizeX `size` rises with a pet's pattern, its own if it's an interact row.
void rises(int size, bool interact, int pattern) {
    d2d::test::TestData fixture;
    fixture.monster(0, "zombie");
    fixture.monster(1, "skeleton");
    auto& risen_row = fixture.data.mon_npc[1];
    risen_row.shape = UnitShape::monster(size, false, false, false);
    risen_row.interact = interact;
    Level arena;
    arena.id = 2;
    arena.ds1 = d2d::ds1::Map(30, 30, 0, 1);
    arena.walk.resize(150 * 150);
    auto& room = arena.rooms.emplace_back();
    room.x = 0; room.y = 0; room.width = 30; room.height = 30;
    arena.room_flags.push_back(0);
    const Level* level = &arena;
    d2d::rules::Rng random{ 7 };
    Cues cues;
    cues.game_data = &fixture.data;
    Loot loot{ &fixture.data, level, random, cues };
    loot.ground_level = level;
    Fight fight{ &fixture.data, level, random, loot, cues };
    Fight::Hero hero;
    fight.heroes.push_back(&hero);
    fight.act_as(hero);
    auto& in_play = fight.spawning.levels[level];   // the room loaded, its seed drawn for the spot
    in_play.rooms_up.assign(1, true);
    in_play.room_seeds.assign(1, d2d::rules::Rng{ 1 });
    auto& corpse = fight.monsters.emplace_back();
    corpse.type = 0; corpse.mode = "DD"; corpse.hit_points = 0;
    corpse.unit.x = corpse.unit.y = 13;
    corpse.reanimate_row = 1;
    corpse.reanimate_for = hero.id;
    fight.reanimate_rise(1000, Crowd{});
    assert(fight.monsters[0].corpse_used && hero.pets.size() == 1 && hero.pets[0].unlisted);
    const auto& shape = hero.pets[0].monster.unit.shape;
    assert(shape.pattern == pattern && shape.mask == risen_row.shape.mask);
    assert(interact || shape.bit() == 0x2000);
}

}  // namespace

// FUN_005c07a0's rise: the risen unit's pattern is a pet's (FUN_00648580 after bit 31).
int main() try {
    for (const auto [size, plain, pets] : { std::array{ 1, 1, 3 }, std::array{ 3, 2, 4 } }) {
        Npc row;
        row.shape = UnitShape::monster(size, false, false, false);
        assert(row.shape.pattern == plain && row.owned_shape().pattern == pets);
        row.interact = true;
        assert(row.owned_shape().pattern == plain);
    }
    rises(1, false, 3);
    rises(3, false, 4);
    rises(1, true, 1);
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::puts("SKIP: no d2data.mpq (D2_MPQ_DIR)"); return D2D_TEST_SKIPPED; }
    auto loaded = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (!loaded || !loaded->patched) { std::puts("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)"); return D2D_TEST_SKIPPED; }
    const auto& data = *loaded;
    d2d::rules::Rng rng{ 7 };
    Character character;
    auto made = new_character(data, d2d::d2s::kNecromancer, "Reaver", true, true, rng);
    character.name = "Reaver";
    character.header = made.header;
    character.stats = made.stats;
    character.items = made.items;
    const int risen_row = data.monsters.row("skeleton1");
    // The starting wand, worn, also always reanimates as a skeleton.
    {
        const auto wand = std::ranges::find(character.items, std::string("wnd"), &d2d::d2s::Item::code);
        assert(wand != character.items.end());
        wand->props.push_back(d2d::d2s::ItemProp{ .stat = d2d::d2s::kReanimate, .param = risen_row, .value = 100 });
    }
    character.panel = panel_stats(data, character.header, character.items, character.stats);
    auto world = std::make_unique<World>(&data, -1, -1);
    world->enter(character);
    Level open = *data.level(d2d::rules::level_ids::kBloodMoor);
    std::ranges::fill(open.walk, std::uint16_t(0));
    world->level = &open;
    world->fight.enter(&open);
    {
        auto& rooms = world->fight.spawning.levels[&open];
        rooms.rooms_up.assign(open.rooms.size(), true);
        rooms.room_seeds.clear();
        for (std::size_t room = 0; room < open.rooms.size(); ++room) rooms.room_seeds.push_back(d2d::rules::Rng{ std::uint32_t(room + 1) });
    }
    auto& fight = world->fight;
    auto* actor = world->actor;
    std::uint32_t now = 100000;
    const auto kill = [&](d2d::rules::Boss boss, float off) {
        fight.monsters.clear();
        auto& victim = fight.monsters.emplace_back();
        victim.type = data.monsters.row("zombie1");
        if (victim.type < 0) throw std::invalid_argument("no MonStats row zombie1");
        victim.npc = data.mon_npc[std::size_t(victim.type)];
        victim.id = 9100;
        victim.boss = boss;
        victim.unit.x = actor->player.x + off; victim.unit.y = actor->player.y + off;
        victim.hit_points = 0;
        set_mode(data, victim, "DT", now);
        fight.killed(0, now, true);
        assert(boss != d2d::rules::Boss::none || fight.monsters[0].reanimate_row == risen_row);
        for (int frame = 0; frame < 200; ++frame) { world->tick({}, now + 40, now); now += 40; }
    };

    kill(d2d::rules::Boss::none, 2.f);
    const auto found = std::ranges::find_if(actor->pets, [](const Fight::Pet& owned) { return owned.unlisted; });
    assert(found != actor->pets.end());
    const auto& pet = *found;
    const auto& base = pet.monster.npc.shape;
    std::printf("row pattern %d, risen pattern %d (size %d)\n", int(base.pattern), int(pet.monster.unit.shape.pattern), int(base.size));
    assert(base.pattern == 1 || base.pattern == 2);              // a row whose pattern a pet's bit changes
    assert(pet.monster.unit.shape.pattern == base.pattern + 2);  // FUN_00648580 with bit 31 set: 1 -> 3, 2 -> 4
    assert(pet.monster.unit.shape.bit() == 0x2000 && pet.monster.unit.shape.mask == base.mask);
    std::puts("OK: a reanimated unit takes a pet's collision pattern (FUN_005c07a0 0x5c0900, FUN_00649ca0, FUN_00648580)");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_reanimate_pattern: %s\n", error.what());
    return 1;
}
