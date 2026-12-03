// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// An item's reanimate (stat 155, FUN_005c09e0 on a kill, FUN_005c07a0 as the death ends): a monster the player kills
// rises at its corpse as its stat's MonStats row, the player's (alignment 2), in no PetType list, its end 1500 frames
// on; the corpse is used. A champion never rises, and a warp leaves the risen one behind (FUN_005754b0 walks the
// lists). Needs the game data; SKIPs without it.

#include <ai.hpp>
#include <ai/units.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <d2s.hpp>
#include <d2s_items.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <rules.hpp>
#include <uniques.hpp>
#include <world.hpp>

#include <algorithm>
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

int main() try {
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
    const auto risen = [&] { return std::ranges::count_if(actor->pets, [](const Fight::Pet& pet) { return pet.unlisted; }); };

    kill(d2d::rules::Boss::champion, 2.f);
    assert(risen() == 0);                                        // a champion: no roll

    kill(d2d::rules::Boss::none, 2.f);
    std::printf("risen %td, corpse used %d\n", risen(), int(std::ranges::any_of(fight.monsters, [](const Monster& monster) { return monster.id == 9100 && monster.corpse_used; })));
    assert(risen() == 1);
    const auto& pet = *std::ranges::find_if(actor->pets, [](const Fight::Pet& owned) { return owned.unlisted; });
    assert(pet.monster.type == risen_row && pet.monster.align == 2 && pet.killself && pet.skill == -1);
    assert(pet.until > now && pet.until - now <= 1500u * 40);
    assert(std::ranges::any_of(fight.monsters, [](const Monster& monster) { return monster.id == 9100 && monster.corpse_used; }));

    // A warp: the listed pets follow by their PetType; this one, in no list, stays on the level it was on.
    const auto* plains = data.level(d2d::rules::level_ids::kColdPlains);
    world->arrive(plains, float(plains->ds1.width()) / 2, float(plains->ds1.height()) / 2, "a test");
    assert(std::ranges::find_if(actor->pets, [](const Fight::Pet& owned) { return owned.unlisted; })->where == &open);
    std::puts("OK: an item's reanimate raises the kill as the player's, unlisted, for 1500 frames (FUN_005c09e0, FUN_005c07a0)");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_item_reanimate: %s\n", error.what());
    return 1;
}
