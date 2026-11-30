// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A revived monster runs its own MonStats think (FUN_005c55c0 swaps no AI: no FUN_005b0e00), past its owner step
// (FUN_005b0ff0): a revived Fallen Shaman (AI FallenShaman, Skill2 ShamanFire) shoots its fire at an evil monster
// in reach, the shot its own (owner the shaman, alignment 2), and it lands on that monster, not on its owner; a
// revived monster's kill is its owner's experience; with no monster about its think still runs (a stand). Needs the game data; SKIPs
// without it.

#include <ai.hpp>
#include <ai/units.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <d2s_items.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <rules.hpp>
#include <world.hpp>

#include <algorithm>
#include <cassert>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <memory>
#include <string>
#include <utility>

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
    const int revive_id = data.skills.by_name.at("Revive");
    const auto& revive_row = *data.skills.get(revive_id);
    world->fight.skill_level = [&](int skill) { return skill == revive_id ? 1 : 0; };
    world->fight.skill_base = world->fight.skill_level;
    auto* actor = world->actor;
    const int shaman = data.monsters.row("fallenshaman1"), zombie = data.monsters.row("zombie1");
    auto& fight = world->fight;
    fight.monsters.clear();
    actor->pets.clear();
    auto& corpse = fight.monsters.emplace_back();
    corpse.type = shaman;
    // The owner between them, on the fire's line: the shaman 1.2 cells west of it, an evil zombie 1.2 cells east (2.4
    // cells, 12 subtiles from the shaman: within its aip5 of 15, out of melee), the zombie frozen so only the fire acts.
    fight.summon_one(revive_row, shaman, 1, fight.calc_env(), actor->player.x - 1.2f, actor->player.y, 100000, 0);
    auto& pet = actor->pets.back();
    auto& foe = fight.monsters.emplace_back();
    foe.type = zombie; foe.id = 777; foe.stats.hit_points = foe.hit_points = 100000; foe.mode = "NU"; foe.aware = true;
    foe.unit.x = actor->player.x + 1.2f; foe.unit.y = pet.monster.unit.y;
    foe.frozen_until = 0xffffffffu;
    const int life = foe.hit_points;
    const auto owner_life = actor->character.stats.values[d2d::d2s::kLife];
    const Crowd crowd;
    bool shot = false;
    float shot_x = 0, shot_y = 0, way_x = 0, way_y = 0;
    std::uint32_t now = 200000;
    for (int frame = 0; frame < 1000 && !shot; ++frame, now += 40) {
        fight.pets_turn(now, 0.04f, crowd);
        for (const auto& missile : fight.missiles)
            if (missile.owner == pet.monster.id && missile.info && missile.info->name.starts_with("shafire") && !shot) {
                shot = true;
                shot_x = missile.x; shot_y = missile.y; way_x = missile.velocity_x; way_y = missile.velocity_y;
            }
    }
    std::printf("shot %d, mode %.*s\n", int(shot), int(pet.monster.mode.size()), pet.monster.mode.data());
    assert(shot);
    // Where it was shot from and its way: the owner lies on its line to the zombie, within half a cell of it and
    // between the two (the shot crosses its owner's spot).
    {
        const float span = std::hypot(way_x, way_y), along = ((actor->player.x - shot_x) * way_x + (actor->player.y - shot_y) * way_y) / span;
        const float off = std::abs((actor->player.x - shot_x) * way_y - (actor->player.y - shot_y) * way_x) / span;
        const float to_zombie = std::hypot(foe.unit.x - shot_x, foe.unit.y - shot_y);
        std::printf("the owner %.2f along the shot (the zombie %.2f), %.2f off its line\n", double(along), double(to_zombie), double(off));
        assert(span > 0 && along > 0 && along < to_zombie && off < 0.5f);
    }
    // Its shot alone: the shaman falls now, so no swing of its reaches the zombie; its fire flies on and lands.
    pet.monster.hit_points = 0;
    set_mode(data, pet.monster, "DT", now);
    // In flight it enters its owner's subtile (the subtiles a frame crossed are what its unit test asks:
    // missile_struck) and passes it: friends at alignment 2.
    const auto sub = [](float cells) { return int(std::floor(cells * 5)); };
    const std::pair<int, int> owner_at{ open.world_x * 5 + sub(actor->player.x), open.world_y * 5 + sub(actor->player.y) };
    bool crossed_owner = false;
    for (int frame = 0; frame < 100 && fight.monsters[1].hit_points == life; ++frame, now += 40) {
        world->tick({}, now, now - 40);
        for (const auto& missile : fight.missiles)
            if (missile.owner == pet.monster.id && std::ranges::contains(missile.flight.crossed, owner_at)) crossed_owner = true;
    }
    assert(crossed_owner);
    assert(fight.monsters[1].hit_points < life);
    assert(actor->character.stats.values[d2d::d2s::kLife] == owner_life);   // its fire passes its owner (alignment 2: friends)

    // A kill by its fire is its owner's too (FUN_0057e7b0): the same shot at a 1-life zombie worth experience.
    fight.monsters.clear();
    actor->pets.clear();
    auto& ash = fight.monsters.emplace_back();
    ash.type = shaman;
    fight.summon_one(revive_row, shaman, 1, fight.calc_env(), actor->player.x + 2.f, actor->player.y, now, 0);
    auto& firer = actor->pets.back();
    auto& mark = fight.monsters.emplace_back();
    mark.type = zombie; mark.id = 780; mark.stats.hit_points = mark.hit_points = 1; mark.mode = "NU"; mark.aware = true; mark.stats.exp = 1000;
    mark.unit.x = firer.monster.unit.x + 2.4f; mark.unit.y = firer.monster.unit.y;
    bool fired = false;
    for (int frame = 0; frame < 1000 && !fired; ++frame, now += 40) {
        fight.pets_turn(now, 0.04f, crowd);
        fired = std::ranges::any_of(fight.missiles, [&](const Missile& missile) { return missile.owner == firer.monster.id && missile.info && missile.info->name.starts_with("shafire"); });
    }
    assert(fired);
    firer.monster.hit_points = 0;                                                // its fire alone
    set_mode(data, firer.monster, "DT", now);
    const auto exp_fire = actor->character.stats.values[d2d::d2s::kExp];
    for (int frame = 0; frame < 100 && fight.monsters[1].alive(); ++frame, now += 40) world->tick({}, now, now - 40);
    assert(!fight.monsters[1].alive() && actor->character.stats.values[d2d::d2s::kExp] > exp_fire);

    // A kill by a revived monster is its owner's (FUN_0057e7b0): a revived zombie's swings take a 1-life zombie.
    fight.monsters.clear();
    actor->pets.clear();
    auto& body = fight.monsters.emplace_back();
    body.type = zombie;
    fight.summon_one(revive_row, zombie, 1, fight.calc_env(), actor->player.x + 2.f, actor->player.y, now, 0);
    auto& biter = actor->pets.back();
    auto& prey = fight.monsters.emplace_back();
    prey.type = zombie; prey.id = 779; prey.stats.hit_points = prey.hit_points = 1; prey.mode = "NU"; prey.aware = true; prey.stats.exp = 1000;
    prey.unit.x = biter.monster.unit.x + 0.4f; prey.unit.y = biter.monster.unit.y;
    const auto exp_before = actor->character.stats.values[d2d::d2s::kExp];
    for (int frame = 0; frame < 600 && fight.monsters[1].alive(); ++frame, now += 40) world->tick({}, now, now - 40);
    assert(!fight.monsters[1].alive() && actor->character.stats.values[d2d::d2s::kExp] > exp_before);

    // No monster about (a town, a cleared level): its think runs all the same, its search finds none, and its AI's
    // missed search goes on (the zombie's: it walks a little now and then), never further than its owner step lets it.
    fight.monsters.clear();
    int walked = 0, thinks = 0;
    std::uint32_t last_act = actor->pets.back().monster.next_act;
    for (int frame = 0; frame < 600; ++frame, now += 40) {
        fight.pets_turn(now, 0.04f, crowd);
        const auto& lone = actor->pets.back().monster;
        walked += lone.mode == "WL";
        if (lone.next_act != last_act) { ++thinks; last_act = lone.next_act; }
        assert(actor->pets.back().target < 0);
    }
    std::printf("no monster about: %d thinks, %d frames walking\n", thinks, walked);
    assert(thinks > 10 && walked == 0);   // the zombie's miss: a stand (think: 10 frames, then its AIDel)
    std::puts("OK: a revived Fallen Shaman shoots its own fire at a monster (its MonStats think, FUN_005c55c0)");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_revive_think: %s\n", error.what());
    return 1;
}
