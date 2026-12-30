// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The player's own Bone Prison through World::apply. Its start (srvstfunc 19,
// LAB_005c3270) wants the path's target unit (FUN_00553540), which a cast at a
// spot clears (LAB_0057fe90), and that unit's room not a town's (FUN_0061ab00);
// refused, FUN_0056f640 pays nothing. At a unit it casts from where the player
// stands (range none), at a monster or a hostile player.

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
#include <player_relations.hpp>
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
#include <memory>
#include <utility>

using namespace d2d::game;

int main() try {
    namespace fs = std::filesystem;
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!fs::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str()); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    const auto data = load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data);
    if (!data->patched) { std::printf("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)\n"); return D2D_TEST_SKIPPED; }

    d2d::rules::Rng rng{ 7 };
    Character character;
    auto made = new_character(*data, d2d::d2s::kNecromancer, "Bones", false, true, rng);
    character.name = "Bones";
    character.header = made.header;
    character.stats = made.stats;
    character.items = made.items;
    character.panel = panel_stats(*data, character.header, character.items, character.stats);
    auto world = std::make_unique<World>(&*data, -1, -1);
    world->enter(character);
    Level open = *data->level(d2d::rules::level_ids::kBloodMoor);
    std::ranges::fill(open.walk, std::uint16_t(0));
    world->level = &open;
    world->fight.enter(&open);
    const int prison = data->skills.by_name.at("Bone Prison");
    world->fight.skill_level = [](int) { return 1; };
    world->fight.skill_base = world->fight.skill_level;
    std::uint32_t now = 100000;
    const auto run = [&](int ticks) {
        for (int tick = 0; tick < ticks; ++tick) {
            now += kTickMs;
            world->tick({}, now, now - kTickMs);
        }
    };
    run(1);   // a level's first tick fills in its rooms' walk flags
    auto* actor = world->actor;
    constexpr std::int64_t kFull = std::int64_t(500) << 8;
    const auto mana = [&] { return actor->character.stats.values[d2d::d2s::kMana]; };
    const auto ready = [&] {
        run(50);
        actor->pets.clear();
        actor->character.stats.values[d2d::d2s::kMaxMana] = actor->character.stats.values[d2d::d2s::kMana] = kFull;
    };
    d2d::rules::Rng make_rng{ 3 };
    const auto foe = [&](bool dead_one) {
        Monster made_foe = make_monster(*data, int(data->monsters.by_id.at("zombie1")), actor->player.x + 7.f, actor->player.y, make_rng, 0);
        if (dead_one) made_foe.hit_points = 0;
        world->fight.monsters.clear();
        world->fight.add_monster(std::move(made_foe));
        return world->fight.monsters.front().id;
    };
    const auto cast = [&](float x, float y, int unit, int unit_type = 1) {
        world->apply(cmd::UseSkill{ .skill = prison, .x = x, .y = y, .unit = unit, .unit_type = unit_type }, now);
    };

    ready();
    world->fight.monsters.clear();
    cast(actor->player.x + 7.f, actor->player.y, -1);
    assert(actor->pmode < 0 && mana() == kFull);
    run(30);
    assert(actor->pets.empty());
    std::puts("OK: at bare ground it isn't cast, and nothing is paid");

    ready();
    const int dead = foe(true);
    cast(actor->player.x + 7.f, actor->player.y, dead);
    assert(actor->pmode < 0 && mana() == kFull);
    std::puts("OK: a dead monster named is dropped, so it isn't cast");

    ready();
    const int live = foe(false);
    const float from_x = actor->player.x, from_y = actor->player.y;
    cast(actor->player.x + 7.f, actor->player.y, live);
    assert(actor->pmode >= 0 && mana() < kFull && !actor->player.walking && actor->attack_mon < 0);
    run(30);
    assert(actor->pets.size() == 12 && actor->player.x == from_x && actor->player.y == from_y);
    std::puts("OK: at a monster it casts from where the player stands");

    auto& rival = world->add_player();
    rival.own_screen = true;
    world->act_as(rival);
    world->take_character(character);
    world->act_as(*actor);
    rival.player.x = actor->player.x + 7.f;
    rival.player.y = actor->player.y;
    actor->relations.add(actor->id, rival.id, false);
    rival.relations.add(rival.id, actor->id, false);
    actor->relations.set(actor->id, rival.id, d2d::rules::kRelationHostile, true);
    ready();
    world->fight.monsters.clear();
    assert(world->fight.may_strike(rival));
    cast(rival.player.x, rival.player.y, rival.id, 0);
    assert(actor->pmode >= 0 && mana() < kFull);
    run(30);
    assert(!actor->pets.empty());
    std::puts("OK: at a hostile player it is cast");
    return 0;
} catch (const std::exception& error) {
    std::printf("FAIL: %s\n", error.what());
    return 1;
}
