// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A traced pet goes at a player its owner is hostile to: its think's mode 5 search (FUN_005dd0b0, enemy test
// FUN_005dca70 -> FUN_00554200) takes the players among the monsters (Fight::pet_nears), and a sentry's mode 6
// (FUN_005ddc30 -> FUN_005dc970) too (Fight::pet_second_foe). A Spirit Wolf's bite lands in that player's frame
// (Hero::pet_hits), the wolf the striker; a Charged Bolt Sentry's bolts go at the player's spot, the trap's
// (Missile::pet). Not hostile, they leave the player be. Needs the game data; SKIPs without it.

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
#include <cmath>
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
    const auto run_case = [&](int character_class, const char* skill_name, int skill_at, auto&& check) {
        d2d::rules::Rng rng{ 7 };
        auto world = std::make_unique<World>(&data, -1, -1);
        world->enter(made_character(data, character_class, "Keeper", rng));
        auto& owner = world->lead();
        auto& struck = world->add_player();
        struck.own_screen = true;
        world->act_as(struck);
        world->take_character(made_character(data, 4, "Struck", rng));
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
        world->act_as(owner);
        const int skill_id = data.skills.by_name.at(skill_name);
        const auto& row = *data.skills.get(skill_id);
        fight.skill_level = [&](int skill) { return skill == skill_id ? skill_at : 0; };
        fight.skill_base = fight.skill_level;
        fight.monsters.clear();
        owner.pets.clear();
        fight.summon_one(row, data.monsters.row(row.summon), skill_at, fight.calc_env(), owner.player.x + 1.f, owner.player.y, 100000);
        assert(!owner.pets.empty());
        auto& pet = owner.pets.back();
        struck.player.x = pet.monster.unit.x + 1.f;
        struck.player.y = pet.monster.unit.y;
        struck.character.stats.values[d2d::d2s::kLife] = 1000 << 8;
        struck.character.stats.values[d2d::d2s::kMaxLife] = 1000 << 8;
        const Crowd crowd;
        std::uint32_t now = 100000;
        const auto run = [&](int frames, auto&& done) {
            for (int frame = 0; frame < frames && !done(); ++frame, now += 40) {
                world->act_as(owner);
                fight.pets_turn(now, 0.04f, crowd);
            }
        };
        check(*world, owner, struck, pet, run);
    };

    // A Spirit Wolf (DruidWolf, class 0x1a4): its bite at a hostile player only.
    run_case(5, "Summon Spirit Wolf", 10, [&](World& world, auto& owner, auto& struck, auto& wolf, auto&& run) {
        run(300, [&] { return !struck.pet_hits.empty(); });
        assert(struck.pet_hits.empty() && wolf.target_hero < 0);
        owner.relations.add(owner.id, struck.id, false);
        struck.relations.add(struck.id, owner.id, false);
        owner.relations.set(owner.id, struck.id, d2d::rules::kRelationHostile, true);
        int landed = 0;
        for (int round = 0; round < 40 && landed == 0; ++round) {
            run(400, [&] { return !struck.pet_hits.empty(); });
            for (const auto& hits : struck.pet_hits) landed += hits.hits;
            if (landed == 0) struck.pet_hits.clear();
        }
        assert(landed > 0 && wolf.target_hero == struck.id && struck.pet_hits.front().striker_id == wolf.monster.id);
        static_cast<void>(world);
    });
    std::puts("OK: a Spirit Wolf bites a player its owner is hostile to");

    // A Charged Bolt Sentry: its bolts at a hostile player's spot, each the trap's.
    run_case(6, "Charged Bolt Sentry", 10, [&](World& world, auto& owner, auto& struck, auto& trap, auto&& run) {
        const auto bolts_at_player = [&] {
            return std::ranges::any_of(world.fight.missiles, [&](const Missile& bolt) { return bolt.pet == trap.monster.id && bolt.aim_at
                                                                   && std::abs(bolt.aim_at->first - struck.player.x) < 0.01f && std::abs(bolt.aim_at->second - struck.player.y) < 0.01f; });
        };
        run(300, bolts_at_player);
        assert(!bolts_at_player() && trap.target_hero < 0);
        owner.relations.add(owner.id, struck.id, false);
        struck.relations.add(struck.id, owner.id, false);
        owner.relations.set(owner.id, struck.id, d2d::rules::kRelationHostile, true);
        run(600, bolts_at_player);
        assert(bolts_at_player() && trap.target_hero == struck.id);
    });
    std::puts("OK: a Charged Bolt Sentry shoots at a player its owner is hostile to");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_traced_pet_strikes_player: %s\n", error.what());
    return 1;
}
