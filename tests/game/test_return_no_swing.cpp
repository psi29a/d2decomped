// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Monsters caught mid-swing as the hero takes a portal are standing when the hero comes back, not all landing their blows
// on the first tick: past 132 frames game.exe has freed the room (FUN_0052d240) and remakes them in mode 1, or 0xc for
// the dead (FUN_005424f0, 0x542584 and 0x54258c). Gone for less, a swing that ran out struck at no one.

#include <ai.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <d2s.hpp>
#include <d2s_items.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <rules.hpp>
#include <world.hpp>

#include <algorithm>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <string>
#include <utility>

namespace fs = std::filesystem;
using namespace d2d::game;

int main() try {
    const char* root = std::getenv("D2_MPQ_DIR");
    if (!root || !fs::exists(fs::path(root) / "d2data.mpq")) {
        std::printf("SKIP: no d2data.mpq in D2_MPQ_DIR\n");
        return D2D_TEST_SKIPPED;
    }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    constexpr int seed = 4660;
    auto data = load_game_data(root, patch ? fs::path(patch) : fs::path{}, seed);
    assert(data);
    if (!data->patched) {
        std::printf("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)\n");
        return D2D_TEST_SKIPPED;
    }
    d2d::rules::Rng rng(seed);
    auto fresh = new_character(*data, d2d::d2s::kAmazon, "Leader", false, true, rng);
    Character character;
    character.name = "Leader";
    character.character_class = d2d::d2s::kAmazon;
    character.header = std::move(fresh.header);
    character.stats = fresh.stats;
    character.items = std::move(fresh.items);
    character.stats.values[d2d::d2s::kMaxLife] = character.stats.values[d2d::d2s::kLife] = 5000 << 8;
    character.panel = panel_stats(*data, character.header, character.items, character.stats);
    character.fresh = true;
    character.expansion = true;

    set_map_seed(*data, seed, 0);
    World world(&*data, -1, -1);
    world.enter(character);
    auto& hero = world.lead();
    world.act_as(hero);
    const auto* moor = data->level(d2d::rules::level_ids::kBloodMoor);
    const auto* town = data->level(d2d::rules::level_ids::kRogueEncampment);
    assert(moor && town);
    const auto [spot_x, spot_y] = moor->nearest_free(float(moor->ds1.width()) / 2, float(moor->ds1.height()) / 2);
    std::uint32_t now = 3000 * kTickMs;
    const auto run = [&](int ticks) { for (int tick = 0; tick < ticks; ++tick, now += kTickMs) world.tick({}, now + kTickMs, now); };
    const auto life = [&] { return hero.character.stats.values[d2d::d2s::kLife]; };

    // Eight Fallen round the hero, all of them mid-swing as the hero leaves. Returns the life lost on the first two ticks back.
    const auto lost_after = [&](int away) {
        world.arrive(moor, spot_x, spot_y, "a portal");
        run(1);
        world.fight.monsters.clear();
        const auto fallen = data->monsters.by_id.find("fallen1");
        assert(fallen != data->monsters.by_id.end());
        for (int index = 0; index < 8; ++index) {
            auto& foe = world.fight.monsters.emplace_back();
            foe.id = 1000 + index;
            foe.type = fallen->second;
            foe.npc = data->mon_npc[std::size_t(foe.type)];
            foe.stats.hit_points = foe.hit_points = 10000;
            foe.stats.a1_min = foe.stats.a1_max = foe.stats.a2_min = foe.stats.a2_max = 20;
            foe.stats.to_hit = foe.stats.to_hit2 = 100000;
            foe.unit.x = hero.player.x + float(index % 3 - 1) * 0.4f;
            foe.unit.y = hero.player.y + float(index / 3 - 1) * 0.4f;
            foe.aware = foe.sighted = true;
        }
        const auto swinging = [&] { return std::ranges::count_if(world.fight.monsters, [](const Monster& foe) { return (foe.mode == "A1" || foe.mode == "A2") && !foe.struck; }); };
        for (int tick = 0; tick < 400 && swinging() < 3; ++tick) run(1);
        assert(swinging() >= 3);
        world.fight.monsters.back().hit_points = 0;            // and one dead: it stays so
        set_mode(*data, world.fight.monsters.back(), "DD", now);
        world.arrive(town, town->start.first, town->start.second, "town");
        run(away);
        world.arrive(moor, spot_x, spot_y, "a portal");
        const auto before = life();
        run(2);
        const auto lost = (before - life()) >> 8;
        std::printf("away %d ticks: %lld life lost at once, mode %s\n", away, static_cast<long long>(lost), std::string(world.fight.monsters.back().mode).c_str());
        std::fflush(stdout);
        assert(world.fight.monsters.back().mode == "DD");
        return lost;
    };
    const auto lost_freed = lost_after(500);
    assert(lost_freed <= 0);
    const auto lost_up = lost_after(60);
    assert(lost_up <= 0);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_return_no_swing: %s\n", error.what());
    return 1;
}
