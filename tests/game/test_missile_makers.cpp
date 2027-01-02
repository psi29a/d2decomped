// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Missiles that steer, or steer what comes after them, on the real tables:
// Wake of Fire's maker (missile do 31, FUN_005b01f0) lays two fires on each new subtile, one to each side of the
// line it was sent on; the Frozen Orb's last ring (do 16, FUN_005af170) curls: its bolts' ways turn an eighth on
// their first, third and fifth frames. Then a monster's: MonBlizzard's centre (do 8, FUN_005ae8a0) drops its shards
// round it, the Finger Mages' bolt (do 11, FUN_005aeb60) closes in on its target; and Royal Strike's chaos ice (do 35,
// FUN_005b0640) swerves.

#include <ai.hpp>
#include <ai/units.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <fight.hpp>
#include <fs.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <missile_hits.hpp>
#include <missiles.hpp>
#include <rules.hpp>
#include <spawning.hpp>
#include <world.hpp>

#include <algorithm>
#include <cassert>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <utility>
#include <vector>

using namespace d2d::game;

namespace {

constexpr std::uint32_t kFrame = 40;
int subtile(float cells) { return int(std::floor(cells * 5)); }

}  // namespace

int main() try {
    const char* mpqs = std::getenv("D2_MPQ_DIR");
    if (!mpqs || !fs::exists(fs::path(mpqs) / "d2data.mpq")) { std::puts("SKIP: set D2_MPQ_DIR"); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(mpqs, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data);
    if (!data->patched) { std::puts("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)"); return D2D_TEST_SKIPPED; }
    d2d::rules::Rng rng(7);
    constexpr int kSorceress = 1;
    const auto made = new_character(*data, kSorceress, "Headless", false, true, rng);
    Character character;
    character.character_class = kSorceress;
    character.name = "Headless";
    character.header = made.header;
    character.stats = made.stats;
    character.items = made.items;
    character.panel = panel_stats(*data, character.header, character.items, character.stats);
    World world(&*data, -1, -1);
    world.enter(character);
    Level open = *data->level(d2d::rules::level_ids::kBloodMoor);
    std::ranges::fill(open.walk, std::uint16_t(0));
    world.level = &open;
    world.fight.enter(&open);
    auto& fight = world.fight;
    const Crowd crowd;
    std::uint32_t now = 1000 * kFrame;
    fight.monsters.clear();
    // A room with others round it.
    float from = 0;
    for (int cell = 20; cell < 60 && from == 0; ++cell)
        if (missile_rooms(*data, open, float(cell) + 0.5f, float(cell) + 0.5f).size() > 4) from = float(cell) + 0.5f;
    assert(from > 0);
    world.actor->player.x = world.actor->player.y = from;
    const auto cast = [&](const char* name) {
        const auto found = data->skills.by_name.find(name);
        assert(found != data->skills.by_name.end());
        fight.missiles.clear(); fight.pending.clear();
        fight.missile_frame = -1;
        Fight::Caster caster;
        caster.x = caster.y = from; caster.level = 1;
        caster.to_x = from + 3; caster.to_y = from;                                  // 15 subtiles across
        fight.fire(*data->skills.get(found->second), now, caster);
    };
    const auto tick = [&] {
        now += kFrame;
        fight.monsters.clear();
        fight.world(true, now, 0.04f, crowd);
    };

    const auto* maker = &data->missiles.at("wake of destruction maker");
    const auto& wake = *data->skills.get(data->skills.by_name.at("Wake of Fire Sentry"));
    assert(maker->srv_do == 31);
    fight.missile_frame = -1;
    static_cast<void>(fight.launch(*maker, wake, 1, from, from, 3, 0, maker->range + maker->lev_range, now));   // 15 subtiles across
    const auto* fire = &data->missiles.at("wake of destruction");
    int pairs = 0;
    std::vector<int> columns;
    for (int frame = 0; frame < 24; ++frame) {
        tick();
        std::vector<const Missile*> laid;
        for (const auto& missile : fight.missiles)
            if (missile.info == fire && missile.born == now) laid.push_back(&missile);
        assert(laid.empty() || laid.size() == 2);
        if (laid.empty()) continue;
        ++pairs;
        assert(laid[0]->velocity_y * laid[1]->velocity_y < 0);                    // one each way
        for (const auto* one : laid) assert(std::abs(one->velocity_x) < std::abs(one->velocity_y) / 4);   // across its line
        columns.push_back(subtile(laid[0]->x));
    }
    const auto flown = std::ranges::find(fight.missiles, maker, &Missile::info);
    assert(flown != fight.missiles.end() && flown->way_x == 0 && flown->way_y == 15);
    assert(pairs >= 5 && std::ranges::adjacent_find(columns) == columns.end());   // a pair a subtile, never two on one
    std::printf("OK: Wake of Fire: %d pairs of fires, one a subtile, across its line\n", pairs);

    cast("Frozen Orb");
    const auto* nova = &data->missiles.at("frozenorbnova");
    std::vector<std::pair<int, int>> ways;                                       // the ring's, as they stand at this age
    int seen_turned = 0;
    for (int frame = 0; frame < 80; ++frame) {
        tick();
        std::vector<const Missile*> bolts;
        for (const auto& missile : fight.missiles)
            if (missile.info == nova) bolts.push_back(&missile);
        if (bolts.empty()) {
            if (!ways.empty()) break;
            continue;
        }
        if (ways.empty()) {
            assert(bolts.size() == 16);                                          // sHitPar1 4: every fourth of 64
            for (std::size_t k = 0; k < d2d::rules::kNovaRing.size(); k += 4) ways.emplace_back(d2d::rules::kNovaRing[k][0], d2d::rules::kNovaRing[k][1]);
            assert(ways.front() == std::pair(30, 0));
        }
        const int age = int(now - bolts[0]->born) / int(kFrame);
        if (age == 1 || age == 3 || age == 5)
            for (auto& way : ways) way = d2d::rules::curled_way(way.first, way.second);
        for (const auto* bolt : bolts) {
            const std::pair way{ bolt->way_x, bolt->way_y };
            assert(std::ranges::contains(ways, way));
            if (age < 7) continue;
            ++seen_turned;                                                       // it flies the way it was last turned
            const float along = bolt->velocity_x * float(way.first) + bolt->velocity_y * float(way.second);
            assert(along > 0.99f * std::hypot(bolt->velocity_x, bolt->velocity_y) * std::hypot(float(way.first), float(way.second)));
        }
    }
    assert(seen_turned > 0 && ways.front() == std::pair(-7, 7));                 // sent straight across, three eighths round
    std::printf("OK: the Frozen Orb's ring curls three eighths round\n");

    // Shards: every 8 - level / 4 frames, at least 3, under 5 + max(level / 4, 2) subtiles off (0x5ae8f0..0x5ae92a).
    using d2d::rules::monster_shards;
    assert(monster_shards(1, 5, 8, 4).every == 8 && monster_shards(1, 5, 8, 4).radius == 7);
    assert(monster_shards(12, 5, 8, 4).every == 5 && monster_shards(12, 5, 8, 4).radius == 8);
    assert(monster_shards(40, 5, 8, 4).every == 3 && monster_shards(40, 5, 8, 4).radius == 15 && monster_shards(9, 5, 8, 0).radius == 14);
    const auto monsters_own = [&](const char* row, float at_x, float speed_x, int level_of) {
        fight.missiles.clear(); fight.pending.clear();
        Missile from_it;
        from_it.level = level_of; from_it.owner = 9100;
        auto& missile = fight.missiles.emplace_back(missile_from(from_it, data->missiles.at(row), at_x, from, speed_x, 0, now));
        missile.seed.emplace(5u);
        return &missile;
    };
    static_cast<void>(monsters_own("monblizcenter", from, 0, 1));
    world.actor->player.x = from + 8;                                             // out of the shards' way
    const auto* shard_row = &data->missiles.at("monbliz1");
    int shards = 0;
    for (int frame = 0; frame < 39; ++frame) {
        tick();
        for (const auto& missile : fight.missiles) {
            if (missile.info != shard_row || missile.born != now || missile.visual_only) continue;   // the client's are its own
            ++shards;
            assert(std::abs(subtile(missile.x) - subtile(from)) <= 6 && std::abs(subtile(missile.y) - subtile(from)) <= 6);
        }
    }
    assert(shards == 4);                                                          // ages 8, 16, 24 and 32 of 40
    std::printf("OK: MonBlizzard's centre drops %d shards\n", shards);

    // Off its line by 6 subtiles, the bolt comes down on the player as it nears.
    world.actor->player.x = from; world.actor->player.y = from + 1.2f;
    const float bolt_speed = missile_speed(data->missiles.at("fingermagespider"), 1);
    monsters_own("fingermagespider", from - 2, bolt_speed, 1)->target = 0;
    float closest = 9;
    for (int frame = 0; frame < 60 && !fight.missiles.empty(); ++frame) {
        for (const auto& missile : fight.missiles) closest = std::min(closest, std::abs(missile.y - world.actor->player.y));
        tick();
    }
    assert(closest < 0.7f);
    std::printf("OK: the Finger Mages' bolt homes\n");

    d2d::rules::Rng turn{ 1 };                                                    // 1 x 0x6ac690c5 + 666 is odd: the other side
    assert(d2d::rules::swerved_way({ 20, 0 }, turn) == std::pair(20, 5));
    d2d::rules::Rng even{ 2 };
    assert(d2d::rules::swerved_way({ 20, 0 }, even) == std::pair(20, -5));
    const auto* ice = &data->missiles.at("royalstrikechaosice");
    fight.missiles.clear();
    world.actor->player.x = world.actor->player.y = from;
    {
        auto& sent = fight.launch(*ice, *data->skills.get(280), 1, from, from, 4, 0, ice->range, now);
        sent.way_x = 20; sent.way_seed = 77;
    }
    for (auto& sent : std::exchange(fight.pending, {})) fight.missiles.push_back(std::move(sent));
    d2d::rules::Rng expected_seed{ 77 };
    std::pair expected{ 20, 0 };
    int swerves = 0;
    for (int frame = 0; frame < 12; ++frame) {
        tick();
        const auto flying = std::ranges::find(fight.missiles, ice, &Missile::info);
        assert(flying != fight.missiles.end());
        if (frame % 3 == 0) {
            expected_seed = d2d::rules::Rng{ expected_seed.low };
            expected = d2d::rules::swerved_way(expected, expected_seed);
            ++swerves;
        }
        assert(std::pair(flying->way_x, flying->way_y) == expected);
        assert(flying->velocity_x * float(expected.second) - flying->velocity_y * float(expected.first) < 0.01f);
    }
    assert(swerves == 4);
    std::printf("OK: Royal Strike's chaos ice swerves every third frame\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_missile_makers: %s\n", error.what());
    return 1;
}
