// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A shrine's potions go off where they land as well as on a monster (both rows AlwaysExplode, hit functions 3 and
// 2): an Exploding Shrine's potion that strikes nothing still burns a monster within sHitPar1 subtiles of where its
// Range ran out; a Poison Shrine's makes a ring of chokinggascloud (FUN_005a9d80: 16 a potion with sHitPar1 and 2
// both 2), and a cloud poisons a monster it reaches, once. Needs the game data; SKIPs without it.

#include <ai/units.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <d2s.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <npc.hpp>
#include <object_ids.hpp>
#include <rules.hpp>
#include <shrines.hpp>
#include <uniques.hpp>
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
#include <stdexcept>

namespace fs = std::filesystem;
using namespace d2d::game;

namespace {

struct Run {
    std::unique_ptr<World> world;
    Level open;
};

std::unique_ptr<Run> start(const GameData& data, const Character& character) {
    auto run = std::make_unique<Run>();
    run->world = std::make_unique<World>(&data, -1, -1);
    run->world->enter(character);
    run->open = *data.level(d2d::rules::level_ids::kBloodMoor);
    std::ranges::fill(run->open.walk, std::uint16_t(0));
    run->world->level = &run->open;
    run->world->fight.enter(&run->open);
    run->world->fight.monsters.clear();
    return run;
}

constexpr int kZombieId = 9000;

// The test's zombie by its id: the level's rooms add their own monsters as they come up.
const Monster& zombie_of(const Fight& fight) {
    const auto found = std::ranges::find(fight.monsters, kZombieId, &Monster::id);
    if (found == fight.monsters.end()) throw std::runtime_error("the zombie is gone");
    return *found;
}

void zombie_at(const GameData& data, Fight& fight, float x, float y) {
    auto& zombie = fight.monsters.emplace_back();
    zombie.type = data.monsters.row("zombie1");
    zombie.id = kZombieId;
    zombie.stats.hit_points = zombie.hit_points = 100000;
    zombie.mode = "NU";
    zombie.unit.x = x; zombie.unit.y = y;
    zombie.frozen_until = 0xffffffffu;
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
    Character character;
    auto made = new_character(data, d2d::d2s::kSorceress, "Pilgrim", false, true, rng);
    character.name = "Pilgrim";
    character.header = made.header;
    character.stats = made.stats;
    character.items = made.items;
    character.panel = panel_stats(data, character.header, character.items, character.stats);
    const auto step = [](World& world, std::uint32_t& now) { world.tick({}, now + 40, now); now += 40; };

    // The Poison Shrine with no monster about: each potion lands and makes its ring.
    {
        auto run = start(data, character);
        auto& world = *run->world;
        const float at_x = world.actor->player.x, at_y = world.actor->player.y;
        std::uint32_t now = 100000;
        world.fight.shrine_missiles(22, at_x, at_y, 40, now);
        assert(world.fight.pending.size() == 6);
        for (const auto& potion : world.fight.pending) {
            assert(potion.aim_at);
            assert((potion.aim_at->second - at_y) * potion.velocity_y > 0);
            assert(potion.velocity_x == 0 || (potion.aim_at->first - at_x) * potion.velocity_x > 0);
        }
        std::size_t clouds = 0;
        for (int frame = 0; frame < 60; ++frame) {
            step(world, now);
            clouds = std::max<std::size_t>(clouds, std::size_t(std::ranges::count_if(world.fight.missiles, [](const Missile& missile) { return missile.row_cloud; })));
        }
        std::printf("the Poison Shrine's clouds: %zu\n", clouds);
        std::fflush(stdout);
        assert(clouds == 6 * 16);
        // A monster where a cloud drifts: poisoned once by it, not every frame.
        const auto cloud = std::ranges::find_if(world.fight.missiles, [](const Missile& missile) { return missile.row_cloud; });
        assert(cloud != world.fight.missiles.end());
        const float cloud_x = cloud->x, cloud_y = cloud->y;
        zombie_at(data, world.fight, cloud_x, cloud_y);
        for (int frame = 0; frame < 5; ++frame) step(world, now);
        std::printf("the zombie in it: poisoned till %u (now %u)\n", unsigned(zombie_of(world.fight).poison_until), unsigned(now));
        assert(zombie_of(world.fight).poison_until > now);
    }
    // The Exploding Shrine: where a potion lands, found with no monster about; then a monster a subtile off that
    // spot (off the potion's line, so it isn't struck in flight) is burnt when it lands there.
    float land_x = 0, land_y = 0;
    {
        auto run = start(data, character);
        auto& world = *run->world;
        std::uint32_t now = 100000;
        for (int frame = 0; frame < 2; ++frame) step(world, now);   // as the run below steps before its shrine
        world.fight.shrine_missiles(21, world.actor->player.x, world.actor->player.y, 40, now);
        step(world, now);
        const auto potion = std::ranges::find_if(world.fight.missiles, [](const Missile& missile) { return missile.row && !missile.row_cloud; });
        assert(potion != world.fight.missiles.end());
        const auto first_dies = potion->dies;
        const float velocity_x = potion->velocity_x, velocity_y = potion->velocity_y;
        bool burst = false;
        while (now < first_dies + 40 && !burst) {
            step(world, now);
            for (const auto& missile : world.fight.missiles)
                if (missile.row && missile.dies == first_dies && missile.velocity_x == velocity_x && missile.velocity_y == velocity_y && missile.frame >= 0) {
                    land_x = missile.x; land_y = missile.y; burst = true;   // where it went off
                }
        }
        assert(burst);
        std::printf("a potion lands at %.2f, %.2f\n", double(land_x), double(land_y));
    }
    {
        auto run = start(data, character);
        auto& world = *run->world;
        std::uint32_t now = 100000;
        const float start_x = world.actor->player.x, start_y = world.actor->player.y;
        const float along_x = land_x - start_x, along_y = land_y - start_y, span = std::max(std::hypot(along_x, along_y), 0.01f);
        zombie_at(data, world.fight, land_x - along_y / span * 0.2f, land_y + along_x / span * 0.2f);
        for (int frame = 0; frame < 2; ++frame) step(world, now);   // its life as its row makes it
        const int life = zombie_of(world.fight).hit_points;
        world.fight.shrine_missiles(21, start_x, start_y, 40, now);
        for (int frame = 0; frame < 60; ++frame) step(world, now);
        std::printf("the zombie by its landing: life %d of %d\n", zombie_of(world.fight).hit_points, life);
        assert(zombie_of(world.fight).hit_points < life);
    }
    std::puts("OK: a shrine's potions go off where they land, the gas potion's as clouds (FUN_005a9d80)");

    // The shrines' own draws (operate, FUN_00583c70's ctx {game, object, player}): the gem shrine's rand(6) on the
    // player's unit seed (FUN_00582c40: ctx +8, with no gem to raise), the exploding and poison shrines' count on
    // the shrine's (FUN_005830e0 / FUN_00583410: ctx +4); none on the fight's rng.
    {
        auto run = start(data, character);
        auto& world = *run->world;
        Npc shrine;
        shrine.root = "objects";
        shrine.operate_fn = d2d::rules::operate_fn::kShrine;
        shrine.x = world.actor->player.x + 0.4f; shrine.y = world.actor->player.y;
        shrine.seed = d2d::rules::Rng{ 0x77 };
        run->open.npcs.push_back(shrine);
        const int index = int(run->open.npcs.size()) - 1;
        const auto row_of = [&](int code) {
            const auto found = std::ranges::find(data.shrines, code, &d2d::rules::ShrineRow::code);
            if (found == data.shrines.end()) throw std::runtime_error("no shrine row of that code");
            return int(found - data.shrines.begin());
        };
        std::uint32_t now = 200000;
        const auto same = [](const d2d::rules::Rng& left, const d2d::rules::Rng& right) { return left.low == right.low && left.high == right.high; };
        auto fight_rng = world.fight.rng, player_seed = world.actor->seed, shrine_seed = run->open.npcs[std::size_t(index)].seed;
        world.operate(index, now, row_of(18));
        assert(!same(world.actor->seed, player_seed) && same(run->open.npcs[std::size_t(index)].seed, shrine_seed) && same(world.fight.rng, fight_rng));
        for (const int code : { 21, 22 }) {
            now += 40000;
            fight_rng = world.fight.rng; player_seed = world.actor->seed; shrine_seed = run->open.npcs[std::size_t(index)].seed;
            world.operate(index, now, row_of(code));
            assert(!same(run->open.npcs[std::size_t(index)].seed, shrine_seed) && same(world.actor->seed, player_seed) && same(world.fight.rng, fight_rng));
        }
        // Warping (FUN_00583050 -> FUN_005a4940): the nearest plain monster turns boss on its own seed.
        zombie_at(data, world.fight, world.actor->player.x + 1.f, world.actor->player.y);
        auto& zombie = world.fight.monsters.back();
        zombie.frozen_until = 0;
        zombie.seed = d2d::rules::Rng{ 0x99 };
        const auto zombie_seed = zombie.seed;
        fight_rng = world.fight.rng;
        now += 40000;
        world.operate(index, now, row_of(20));
        const auto& warped = zombie_of(world.fight);
        assert(warped.boss != d2d::rules::Boss::none && !same(warped.seed, zombie_seed) && same(world.fight.rng, fight_rng));
    }
    std::puts("OK: the gem shrine rolls on the player's seed, the exploding and poison shrines' counts on the shrine's, warping on the monster's");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_shrine_potions: %s\n", error.what());
    return 1;
}
