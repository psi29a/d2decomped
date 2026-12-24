// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// What a client shows of a cast, where a unit other than a level's monster casts it or it goes elsewhere than its foe:
// a revived Death Mauler's maul (cltdo 76, FUN_004f0830) lays its trail, and an Imp Teleport (cltdo 74, FUN_004f0430)
// shows where the imp is sent or on its mount. Needs the 1.14d data.

#include <ai.hpp>
#include <ai/units.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <monsters.hpp>
#include <rules.hpp>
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
#include <vector>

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
    auto made = new_character(data, 2, "Gravedigger", false, true, rng);
    character.name = "Gravedigger";
    character.header = made.header;
    character.stats = made.stats;
    character.items = made.items;
    character.panel = panel_stats(data, character.header, character.items, character.stats);
    auto world = std::make_unique<World>(&data, -1, -1);
    world->enter(character);
    Level open = *data.level(d2d::rules::level_ids::kBloodMoor);
    std::ranges::fill(open.walk, std::uint16_t(0));
    world->level = &open;
    world->fight.enter(&open);
    {   // every room up, each with a seed: a unit made in play takes a spot in one (spawn_spot)
        auto& rooms = world->fight.spawning.levels[&open];
        rooms.rooms_up.assign(open.rooms.size(), true);
        rooms.room_seeds.clear();
        for (std::size_t room = 0; room < open.rooms.size(); ++room) rooms.room_seeds.push_back(d2d::rules::Rng{ std::uint32_t(room + 1) });
    }
    const int revive_id = data.skills.by_name.at("Revive");
    const auto& revive_row = *data.skills.get(revive_id);
    world->fight.skill_level = [&](int skill) { return skill == revive_id ? 1 : 0; };
    world->fight.skill_base = world->fight.skill_level;
    auto* actor = world->actor;
    auto& fight = world->fight;
    const Crowd crowd;

    const int mauler = data.monsters.row("deathmauler1");
    const_cast<d2d::rules::MonType&>(data.monsters.types[std::size_t(mauler)]).diff[0].aip = { 100, 100, 100, 100, 100, 100, 100, 100 };
    fight.monsters.clear();
    actor->pets.clear();
    fight.monsters.emplace_back().type = mauler;
    fight.summon_one(revive_row, mauler, 1, fight.calc_env(), actor->player.x + 1.f, actor->player.y, 100000, 0);
    fight.monsters.clear();
    {
        auto& foe = fight.monsters.emplace_back();
        foe.type = data.monsters.row("zombie1"); foe.id = 900; foe.stats.hit_points = foe.hit_points = 100000; foe.mode = "NU"; foe.aware = true;
        foe.unit.x = actor->pets.back().monster.unit.x + 3.f; foe.unit.y = actor->pets.back().monster.unit.y;
        foe.frozen_until = 0xffffffffu;
    }
    const auto laid = [&](const char* name) { return std::ranges::count_if(fight.missiles, [&](const Missile& missile) { return missile.info->name == name && !missile.unseen; }); };
    std::uint32_t now = 100000;
    for (int frame = 0; frame < 3000 && laid("death mauler trail") == 0; ++frame, now += 40) fight.pets_turn(now, 0.04f, crowd);
    std::printf("revived: %d trail pieces, %d eruptions shown\n", int(laid("death mauler trail")), int(laid("death mauler")));
    assert(laid("death mauler trail") > 0 && laid("death mauler") == 1);
    assert(actor->pets.back().monster.skill_sound == -1);        // its start's shown once

    {   // A cast cut short (FUN_004aff60): its light stays through the next modes, till a skill's do.
        auto& raised = actor->pets.back().monster;
        raised.unit.cast_light = 5;
        const auto was = raised.mode;
        for (int frame = 0; frame < 3000 && raised.mode == was; ++frame, now += 40) fight.pets_turn(now, 0.04f, crowd);
        const int kept = raised.unit.cast_light;
        for (int frame = 0; frame < 3000 && raised.unit.cast_light > 0; ++frame, now += 40) fight.pets_turn(now, 0.04f, crowd);
        std::printf("light after %s: %d, after its next maul: %d\n", std::string(was).c_str(), kept, raised.unit.cast_light);
        assert(kept == 5 && raised.unit.cast_light == 0 && raised.skill == data.skills.by_name.at("DeathMaul"));
    }

    const int imp = data.monsters.row("imp1"), tower = data.monsters.row("barricadetower"), hop = data.skills.by_name.at("Imp Teleport");
    assert(imp >= 0 && tower >= 0);
    for (const bool mounts : { false, true }) {
        std::vector<Monster> pack;
        pack.push_back(make_monster(data, imp, 20.f, 20.f, rng, 0));
        pack.push_back(make_monster(data, tower, 23.f, 21.f, rng, 0));
        auto& rider = pack[0];
        rider.aware = true;
        rider.skill = hop;
        rider.skill_unit = mounts ? 1 : -1;
        rider.skill_x = 92; rider.skill_y = 88;
        set_mode(data, rider, "S1", now);
        std::array<Foe, 1> foes{};
        foes[0].x = 26; foes[0].y = 20;
        std::vector<Missile> missiles;
        for (int frame = 1; frame < 60 && rider.landed.skill < 0; ++frame) monster_update(data, open, rider, foes, rng, now + std::uint32_t(frame) * 40, 0.04f, crowd, missiles, pack);
        std::printf("imp: skill %d at %d,%d\n", rider.landed.skill, rider.landed.to_x, rider.landed.to_y);
        assert(rider.landed.skill == hop);
        assert(rider.landed.to_x == (mounts ? pack[1].unit.x.subtile() : 92) && rider.landed.to_y == (mounts ? pack[1].unit.y.subtile() : 88));
    }

    {   // Andariel's bolt cut short leaves her lit; her spray's first do puts it out (LAB_004c67f9).
        std::vector<Monster> pack;
        pack.push_back(make_monster(data, data.monsters.row("andariel"), 20.f, 20.f, rng, 0));
        auto& andariel = pack[0];
        andariel.aware = true;
        andariel.unit.cast_light = 5;
        andariel.skill = d2d::rules::kAndrialSpray;
        andariel.skill_frame = 0;
        andariel.skill_x = 120; andariel.skill_y = 100;
        set_mode(data, andariel, "SC", now);
        std::array<Foe, 1> foes{};
        foes[0].x = 24; foes[0].y = 20;
        std::vector<Missile> missiles;
        for (int frame = 1; frame < 60 && missiles.empty(); ++frame) {
            assert(andariel.unit.cast_light == 5);
            monster_update(data, open, andariel, foes, rng, now + std::uint32_t(frame) * 40, 0.04f, crowd, missiles, pack);
        }
        std::printf("andariel: %d sprays, light %d\n", int(missiles.size()), andariel.unit.cast_light);
        assert(!missiles.empty() && andariel.unit.cast_light == 0);
    }
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_shows_elsewhere: %s\n", error.what());
    return 1;
}
