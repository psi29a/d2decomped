// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Where a quest's boss and its minions stand (World::seal_boss: FUN_005a09e0, then FUN_005a0c00's FUN_005b23c0 at 3
// of it): each off the walls, the players and the units there already, by its own shape, so nobody of Baal's waves, a
// seal's or Nihlathak's shares a spot. (A size-3 boss ringed at 3 subtiles is counted only: its minions walk off.)
// Needs the game data; SKIPs without it.
#include <ai/units.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <d2s.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <npc.hpp>
#include <object_ids.hpp>
#include <rules.hpp>
#include <world.hpp>

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <memory>
#include <utility>
#include <vector>

namespace fs = std::filesystem;
using namespace d2d::game;

namespace {
// Units of `made` standing in one made before them, and those no neighbouring subtile takes.
struct Packed { int overlaps = 0, same_spot = 0, walled_in = 0; };
Packed packed(const Level& level, const std::vector<Monster>& made) {
    Packed out;
    Crowd before, all;
    for (const auto& monster : made) all.units.push_back(&monster.unit);
    for (const auto& monster : made) {
        const auto& unit = monster.unit;
        out.overlaps += before.at(unit.x, unit.y, unit.shape, nullptr);
        for (const auto* other : before.units) out.same_spot += other->x.subtile() == unit.x.subtile() && other->y.subtile() == unit.y.subtile();
        before.units.push_back(&unit);
        bool way_out = false;
        for (int row = -1; row <= 1; ++row)
            for (int column = -1; column <= 1; ++column) {
                const float to_x = unit.x + float(column) * 0.2f, to_y = unit.y + float(row) * 0.2f;
                way_out |= (row || column) && !level.unit_blocked(to_x, to_y, unit.shape) && !all.at(to_x, to_y, &unit);
            }
        out.walled_in += !way_out;
    }
    return out;
}
}  // namespace

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::puts("SKIP: no d2data.mpq (D2_MPQ_DIR)"); return D2D_TEST_SKIPPED; }
    auto data = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (!data || !data->patched) { std::puts("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)"); return D2D_TEST_SKIPPED; }
    d2d::rules::Rng rng{ 7 };
    Character character;
    auto fresh = new_character(*data, d2d::d2s::kSorceress, "Waves", false, true, rng);
    character.character_class = d2d::d2s::kSorceress;
    character.name = "Waves";
    character.header = std::move(fresh.header);
    character.stats = fresh.stats;
    character.items = std::move(fresh.items);
    character.panel = panel_stats(*data, character.header, character.items, character.stats);
    auto world = std::make_unique<World>(&*data, -1, -1);
    world->enter(character);

    constexpr int kThrone = 131, kSanctuary = 108, kSeeds = 40;
    struct Where { int level, superunique; };
    Packed total;
    int made = 0, asked = 0;
    for (const auto& [level_id, superunique] : { Where{ kThrone, 61 }, Where{ kThrone, 62 }, Where{ kThrone, 63 }, Where{ kThrone, 64 }, Where{ kThrone, 65 },
                                                 Where{ kSanctuary, 0x24 }, Where{ kSanctuary, 0x25 }, Where{ kSanctuary, 0x26 } }) {
        const auto* level = data->level(level_id);
        if (!level) { std::printf("FAIL: no level %d\n", level_id); return 1; }
        // The open floor nearest the level's middle, the player within a room of it.
        const auto [mid_x, mid_y] = level->nearest_free(float(level->ds1.width()) / 2, float(level->ds1.height()) / 2);
        world->arrive(level, mid_x, mid_y, "a test");
        const auto& row = data->superuniques[std::size_t(superunique)];
        Packed wave;
        Crowd hero;
        hero.units.push_back(&world->actor->player);
        int count = 0;
        for (int seed = 1; seed <= kSeeds; ++seed) {
            world->fight.monsters.clear();
            world->fight.spawning.game = d2d::rules::Rng{ std::uint32_t(seed) };
            static_cast<void>(world->seal_boss(*level, superunique, world->actor->player.x.subtile(), world->actor->player.y.subtile()));
            const auto found = packed(*level, world->fight.monsters);
            wave.overlaps += found.overlaps; wave.same_spot += found.same_spot; wave.walled_in += found.walled_in;
            count += int(world->fight.monsters.size());
            for (const auto& monster : world->fight.monsters)
                wave.overlaps += hero.at(monster.unit.x, monster.unit.y, monster.unit.shape, nullptr);
        }
        std::printf("%-22s autopos %d min %d max %d: %4d made in %d goes, %d overlap, %d on another's spot, %d walled in\n", row.name.c_str(), int(row.autopos), row.min_grp, row.max_grp,
                    count, kSeeds, wave.overlaps, wave.same_spot, wave.walled_in);
        total.overlaps += wave.overlaps; total.same_spot += wave.same_spot; total.walled_in += wave.walled_in;
        made += count;
        asked += kSeeds * (1 + row.min_grp);
    }
    // Baal sends a wave from his own think's mark: the wave joins the list he's in once the list is walked (eve_update).
    const auto* throne = data->level(kThrone);
    const auto [hall_x, hall_y] = throne->nearest_free(float(throne->ds1.width()) / 2, float(throne->ds1.height()) / 2);
    world->arrive(throne, hall_x, hall_y, "a test");
    world->fight.monsters.clear();
    static_cast<void>(world->seal_boss(*throne, 61, world->actor->player.x.subtile(), world->actor->player.y.subtile()));
    world->fight.monsters.shrink_to_fit();
    const std::size_t before_wave = world->fight.monsters.size();
    for (auto& monster : world->fight.monsters) monster.baal_wave = 65;
    world->eve_update(1000);
    std::size_t unsent = 0;
    for (const auto& monster : world->fight.monsters) unsent += monster.baal_wave >= 0;
    const std::size_t sent = world->fight.monsters.size() - before_wave;
    std::printf("%zu marks: %zu units sent, %zu marks left, %d overlap\n", before_wave, sent, unsent, packed(*throne, world->fight.monsters).overlaps);
    if (!before_wave || unsent || sent < before_wave || packed(*throne, world->fight.monsters).overlaps) { std::puts("FAIL: a wave sent from the walk"); return 1; }
    // Diablo with the player on his very spot (FUN_005b4b60: the point, else radius 5, else 10).
    const auto* sanctuary = data->level(kSanctuary);
    const auto star = std::ranges::find(sanctuary->npcs, d2d::rules::object_ids::kDiabloStart, &Npc::object_id);
    if (star == sanctuary->npcs.end()) { std::puts("FAIL: no Diablo start"); return 1; }
    const float star_x = star->x, star_y = star->y;
    world->arrive(sanctuary, star_x, star_y, "a test");
    world->actor->player.x = star_x;
    world->actor->player.y = star_y;
    world->fight.monsters.clear();
    world->terror.diablo_due = true;
    world->act4_update(2000);
    Crowd hero;
    hero.units.push_back(&world->actor->player);
    const auto diablo = std::ranges::find(world->fight.monsters, int(d2d::rules::TerrorQuest::kDiablo), &Monster::type);
    if (diablo == world->fight.monsters.end()) { std::puts("FAIL: no Diablo"); return 1; }
    const bool on_hero = hero.at(diablo->unit.x, diablo->unit.y, diablo->unit.shape, nullptr);
    std::printf("Diablo at (%d, %d), the player at (%d, %d)\n", diablo->unit.x.subtile(), diablo->unit.y.subtile(), world->actor->player.x.subtile(), world->actor->player.y.subtile());
    if (on_hero) { std::puts("FAIL: Diablo made on the player"); return 1; }
    if (made < asked * 9 / 10) { std::printf("FAIL: %d made of at least %d\n", made, asked); return 1; }
    if (total.overlaps || total.same_spot) { std::puts("FAIL: units in each other"); return 1; }
    std::puts("OK: a quest's boss and its minions each stand clear of the others (FUN_005b2a00)");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_wave_spots: %s\n", error.what());
    return 1;
}
