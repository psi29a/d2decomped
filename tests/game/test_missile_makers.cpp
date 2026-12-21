// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Two missiles that steer what comes after them, cast on the real tables:
// Wake of Fire's maker (missile do 31, FUN_005b01f0) lays two fires on each new subtile, one to each side of the
// line it was sent on; the Frozen Orb's last ring (do 16, FUN_005af170) curls: its bolts' ways turn an eighth on
// their first, third and fifth frames.

#include <ai/units.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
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
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_missile_makers: %s\n", error.what());
    return 1;
}
