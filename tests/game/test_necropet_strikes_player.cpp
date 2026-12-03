// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A NecroPet (a Clay Golem) goes at a player its owner is hostile to: its mode 5 search (FUN_005dd0b0, enemy test
// FUN_005dca70 -> FUN_00554200) takes the players among the monsters (Fight::pet_nears). Its swing lands in that
// player's frame (Hero::pet_hits), the golem the striker: item_slow's domeleedamage (FUN_005c0310) slows a player
// at most 50 (0x5c034d) for 0x2ee frames, the player's thorns come back on the golem, and the death names the
// owner (FUN_0058f0d0). A pet's shot on a player is the pet's too (Missile::pet): no leech for the owner, no melee
// event. Not hostile, it leaves the player be. Needs the game data; SKIPs without it.

#include <ai/units.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <d2s_items.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <player_relations.hpp>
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
#include <utility>

namespace fs = std::filesystem;
using namespace d2d::game;

namespace {

auto made_character(const GameData& data, int character_class, const char* name, d2d::rules::Rng& rng) -> Character {
    auto made = new_character(data, character_class, name, false, true, rng);
    Character character;
    character.character_class = character_class;
    character.name = name;
    character.header = std::move(made.header);
    character.stats = std::move(made.stats);
    character.items = std::move(made.items);
    character.panel = panel_stats(data, character.header, character.items, character.stats);
    return character;
}

}  // namespace

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::puts("SKIP: no d2data.mpq (D2_MPQ_DIR)"); return D2D_TEST_SKIPPED; }
    auto loaded = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (!loaded || !loaded->patched) { std::puts("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)"); return D2D_TEST_SKIPPED; }
    const auto& data = *loaded;
    d2d::rules::Rng rng{ 7 };
    auto world = std::make_unique<World>(&data, -1, -1);
    world->enter(made_character(data, 2, "Potter", rng));
    auto& owner = world->lead();
    auto& struck = world->add_player();
    struck.own_screen = true;
    world->act_as(struck);
    world->take_character(made_character(data, 4, "Struck", rng));
    Level open = *data.level(d2d::rules::level_ids::kBloodMoor);
    std::ranges::fill(open.walk, std::uint16_t(0));
    world->level = &open;
    world->fight.enter(&open);
    {   // every room up, each with a seed
        auto& rooms = world->fight.spawning.levels[&open];
        rooms.rooms_up.assign(open.rooms.size(), true);
        rooms.room_seeds.clear();
        for (std::size_t room = 0; room < open.rooms.size(); ++room) rooms.room_seeds.push_back(d2d::rules::Rng{ std::uint32_t(room + 1) });
    }
    auto& fight = world->fight;
    world->act_as(owner);
    const int clay_id = data.skills.by_name.at("Clay Golem");
    const auto& clay_row = *data.skills.get(clay_id);
    fight.skill_level = [&](int skill) { return skill == clay_id ? 20 : 0; };
    fight.skill_base = fight.skill_level;
    fight.monsters.clear();
    owner.pets.clear();
    fight.summon_one(clay_row, data.monsters.row(clay_row.summon), 20, fight.calc_env(), owner.player.x + 1.f, owner.player.y, 100000);
    assert(owner.pets.size() == 1);
    auto& golem = owner.pets.back();
    assert(golem.slow > 50);                                            // its item_slow at 20 (test_clay_slow)
    struck.player.x = golem.monster.unit.x + 1.f;
    struck.player.y = golem.monster.unit.y;
    struck.character.stats.values[d2d::d2s::kLife] = struck.character.stats.values[d2d::d2s::kMaxLife];

    const Crowd crowd;
    std::uint32_t now = 100000;
    const auto run = [&](int frames) {
        for (int frame = 0; frame < frames && struck.pet_hits.empty(); ++frame, now += 40) {
            world->act_as(owner);
            fight.pets_turn(now, 0.04f, crowd);
        }
    };
    // Not hostile: no swing at them.
    run(300);
    assert(struck.pet_hits.empty() && golem.target_hero < 0);

    // Hostile (the owner's bit 8 toward them): the golem swings, its hits in their frame, the golem the striker.
    owner.relations.add(owner.id, struck.id, false);
    struck.relations.add(struck.id, owner.id, false);
    owner.relations.set(owner.id, struck.id, d2d::rules::kRelationHostile, true);
    struck.player_combat.thorns = 7;                                   // their thorns come back on the golem
    int landed = 0;
    int golem_life = golem.monster.hit_points;
    for (int round = 0; round < 40 && landed == 0; ++round) {
        golem_life = golem.monster.hit_points;
        run(400);
        for (const auto& hits : struck.pet_hits) landed += hits.hits;
        if (landed == 0) struck.pet_hits.clear();
    }
    assert(landed > 0 && golem.target_hero == struck.id);
    assert(struck.pet_hits.front().striker_id == golem.monster.id);
    assert(struck.slow_speed == 50 && struck.slow_rate == 50 && struck.slow_until > now - 40);
    assert(golem.monster.hit_points < golem_life);
    {   // the slow takes 50 off their walk %
        const auto before = struck.slow_until;
        struck.slow_until = 0;
        const int unslowed = world->walk_percent(struck, now);
        struck.slow_until = before;
        assert(world->walk_percent(struck, now) == std::max(unslowed - 50, 25));
    }
    // The frame takes it: under a point of life the struck player dies, the golem the killer, named for its owner.
    world->act_as(struck);
    struck.character.stats.values[d2d::d2s::kLife] = 1;
    std::array<Foe, 2> side{};
    fight.hurt_side(side, now);
    assert(fight.dead());
    assert(struck.killer.kind == 1 && struck.killer.id == golem.monster.id);
    assert(world->killer_name(struck.killer) == "Potter");
    std::puts("OK: a Clay Golem strikes a player its owner is hostile to: their frame, its slow, their thorns, the owner's kill");

    // A pet's shot that reaches them: the pet's blow (no owner leech, no melee slow), not the owner's.
    struck.character.stats.values[d2d::d2s::kLife] = struck.character.stats.values[d2d::d2s::kMaxLife];
    struck.pmode = -1;
    struck.pet_hits.clear(); struck.player_blows.clear(); struck.slow_until = 0;
    world->act_as(owner);
    const auto arrow = data.missiles.find("arrow");
    assert(arrow != data.missiles.end());
    Missile shot{ &arrow->second, struck.player.x, struck.player.y, 0, 0, 0, now, now + 400, {} };
    shot.friendly = true; shot.caster = owner.id; shot.min = shot.max = 5; shot.attack_rating = 100000; shot.pet = golem.monster.id;
    fight.seed_made(shot);
    bool any = false;
    for (int tries = 0; tries < 50 && !any; ++tries) {
        shot.struck->clear(); shot.last_hit = -1;
        fight.player_missile_hits(shot, struck, now);
        any = !struck.pet_hits.empty() && struck.pet_hits.back().hits > 0;
    }
    assert(any && struck.player_blows.empty() && struck.pet_hits.back().striker_id == golem.monster.id && struck.slow_until == 0);
    std::puts("OK: a pet's shot on a player is the pet's blow");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_necropet_strikes_player: %s\n", error.what());
    return 1;
}
