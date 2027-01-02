// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game d2s
// A new game's own seed (FUN_0052c280: off the clock for each game; FUN_0056a090 takes only the map, +0x7c, from the
// save). Games on one save's kept map, started as the client starts them and played the same way, lie on the same map
// but don't share their rolls: Andariel's drops differ. With a forced seed they're the same twice. Needs the game data.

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
#include <new_game.hpp>
#include <rules.hpp>
#include <spawning.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <format>
#include <optional>
#include <string>
#include <utility>

using namespace d2d::game;
namespace fs = std::filesystem;

namespace {

struct Run {
    std::uint32_t map = 0;
    d2d::rules::Rng game, objects, rolls;      // as the game starts
    std::string rooms, drops;                  // the boss's level, and what she left
};

// One game from character select: its seeds, the World entered, down to Andariel, her death and its drop.
Run play(GameData& data, World& world, d2d::d2s::MapSeeds& seeds, const Character& character) {
    constexpr int kNormal = 0;
    const auto map = seeds.start(character.header, kNormal, true);
    set_map_seed(data, map, kNormal, seeds.game_seed());
    world.enter(character);
    Run run;
    run.map = data.map_seed;
    run.game = world.fight.spawning.game;
    run.objects = world.fight.spawning.objects;
    run.rolls = world.rng;

    const Level* lair = data.level(d2d::rules::level_ids::kCatacombsLevel4);
    assert(lair);
    for (const auto& room : lair->rooms) run.rooms += std::format("{},{} ", room.x, room.y);
    std::uint32_t now = 1000 * kTickMs;
    const auto tick = [&] { now += kTickMs; world.tick({}, now, now - kTickMs); };
    const auto type = data.monsters.by_id.at("andariel");
    const auto boss = [&] {
        std::size_t index = 0;
        while (index < world.fight.monsters.size() && world.fight.monsters[index].type != type) ++index;
        return index;
    };
    // Room to room, till hers has come up.
    for (const auto& room : lair->rooms) {
        const auto [spot_x, spot_y] = lair->nearest_free(float(room.x) + float(room.width) / 2, float(room.y) + float(room.height) / 2);
        world.arrive(lair, spot_x, spot_y, "test");
        tick();
        if (boss() < world.fight.monsters.size()) break;
    }
    const auto index = boss();
    assert(index < world.fight.monsters.size());
    world.loot.ground.clear();
    auto& andariel = world.fight.monsters[index];
    const bool dead = hurt(data, andariel, andariel.hit_points, now);
    assert(dead);
    world.fight.killed(index, now);
    for (int frame = 0; frame < 200; ++frame) {
        world.actor->character.stats.values[d2d::d2s::kLife] = world.actor->character.stats.get(d2d::d2s::kMaxLife);
        tick();
    }
    for (const auto& lying : world.loot.ground)
        run.drops += std::format("{}/{}/{}/{}/{:x} ", lying.item.code, lying.item.quality, lying.item.unique_id, lying.gold, lying.item.uid);
    assert(!run.drops.empty());
    return run;
}

bool same(const d2d::rules::Rng& one, const d2d::rules::Rng& other) { return one.low == other.low && one.high == other.high; }

}  // namespace

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq (D2_MPQ_DIR)\n"); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (!data || !data->patched) { std::printf("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)\n"); return D2D_TEST_SKIPPED; }

    d2d::rules::Rng rng{ 7 };
    auto made = new_character(*data, d2d::d2s::kSorceress, "Again", false, true, rng);
    Character character;
    character.character_class = d2d::d2s::kSorceress;
    character.name = "Again";
    character.header = std::move(made.header);
    character.stats = std::move(made.stats);
    character.items = std::move(made.items);
    character.panel = panel_stats(*data, character.header, character.items, character.stats);
    character.header.difficulty = { 0x80, 0, 0 };            // last played on Normal: its map is kept
    character.header.map_id = 0x1234;

    static std::uint32_t clock = 0x1000;                     // each call another number, as the clock's
    d2d::d2s::MapSeeds seeds({}, [] { return clock += 0x1357; });
    World world(&*data, -1, -1);
    const auto first = play(*data, world, seeds, character);
    const auto second = play(*data, world, seeds, character);
    std::printf("first:  %s\nsecond: %s\n", first.drops.c_str(), second.drops.c_str());
    std::fflush(stdout);
    assert(first.map == 0x1234 && second.map == first.map && second.rooms == first.rooms && !first.rooms.empty());
    assert(!same(first.game, second.game) && !same(first.objects, second.objects) && !same(first.rolls, second.rolls));
    assert(first.drops != second.drops);

    // --seed: {the seed, 666} with the four steps of the game's making and the player's, twice over.
    d2d::d2s::MapSeeds forced(0x1234, [] { return clock += 0x1357; });
    World fixed(&*data, -1, -1), again(&*data, -1, -1);
    const auto one = play(*data, fixed, forced, character), two = play(*data, again, forced, character);
    std::printf("forced: %s\n", one.drops.c_str());
    assert(!data->game_seed && one.map == 0x1234 && same(one.game, two.game) && same(one.rolls, two.rolls) && one.drops == two.drops);
    assert(same(start_spawning(*data, 0).objects, object_seed(0x1234U)));
    std::printf("OK: a kept map's games roll their own drops, a forced seed's the same\n");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_game_seed: %s\n", error.what());
    return 1;
}
