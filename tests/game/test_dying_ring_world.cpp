// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The rooms' dying rings as Fight::world fills them (spawning.each_unit, ring_deaths): DT's start
// (FUN_005a6ff0) puts the unit's id on the ring of the room it stands in (FUN_0061afa0), whatever level
// that is. A monster of a level whose turn has ended (Fight::kept) that started dying before its ring was
// put still goes on it; a dead pet left on the level it fell on goes on that level's ring, not the
// player's. Needs the game data.

#include <ai.hpp>
#include <ai/units.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <rules.hpp>
#include <spawning.hpp>
#include <world.hpp>

#include <algorithm>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <memory>
#include <optional>
#include <stdexcept>
#include <utility>

using namespace d2d::game;
namespace fs = std::filesystem;

namespace {

// A level's first room at least 4 subtiles across, and a spot inside it.
std::pair<int, std::pair<float, float>> a_room(const Level& level) {
    for (std::size_t index = 0; index < 4096; ++index)
        if (const auto rect = level_room(level, index); rect && rect->width >= 4 && rect->height >= 4)
            return { int(index), { float(rect->x) + 1.5f, float(rect->y) + 1.5f } };
    throw std::runtime_error("no room");
}

bool on_ring(const Spawning& spawning, const Level& level, int room, int id) {
    const auto state = spawning.levels.find(&level);
    if (state == spawning.levels.end() || std::size_t(room) >= state->second.dying.size()) return false;
    return std::ranges::contains(state->second.dying[std::size_t(room)].ids, id);
}

}  // namespace

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::puts("SKIP: no d2data.mpq (D2_MPQ_DIR)"); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (!data || !data->patched) { std::puts("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)"); return D2D_TEST_SKIPPED; }

    d2d::rules::Rng rng{ 7 };
    Character character;
    auto made = new_character(*data, 0, "Ringer", false, true, rng);
    character.character_class = 0;
    character.name = "Ringer";
    character.header = made.header;
    character.stats = made.stats;
    character.items = std::move(made.items);
    character.panel = panel_stats(*data, character.header, character.items, character.stats);
    auto world = std::make_unique<World>(&*data, -1, -1);
    world->enter(character);
    Level here = *data->level(d2d::rules::level_ids::kBloodMoor);
    Level away = *data->level(d2d::rules::level_ids::kColdPlains);
    std::ranges::fill(here.walk, std::uint16_t(0));
    world->level = &here;
    world->fight.enter(&here);
    std::uint32_t now = 1000 * kTickMs;
    world->tick({}, now, now - kTickMs);

    const int zombie_row = data->monsters.row("zombie1");
    assert(zombie_row >= 0);
    const auto [room, spot] = a_room(away);
    // Away's monster started dying as its level's turn ended: kept, its ring not put yet.
    auto& kept = world->fight.kept[&away].emplace_back(make_monster(*data, zombie_row, spot.first, spot.second, rng, 0));
    kept.id = 9001;
    kept.hit_points = 0;
    set_mode(*data, kept, "DT", now);
    // A pet that fell on Away and stayed there.
    auto& pet = world->actor->pets.emplace_back();
    pet.monster = make_monster(*data, zombie_row, spot.first + 1.f, spot.second, rng, 0);
    pet.monster.id = 9002;
    pet.monster.hit_points = 0;
    pet.where = &away;
    set_mode(*data, pet.monster, "DT", now);
    assert(room_of(away, pet.monster.unit.x, pet.monster.unit.y) == room);

    now += kTickMs;
    world->tick({}, now, now - kTickMs);
    const auto& spawning = world->fight.spawning;
    assert(on_ring(spawning, away, room, 9001));
    std::puts("OK: a kept level's death goes on its room's ring");
    assert(on_ring(spawning, away, room, 9002));
    const auto here_state = spawning.levels.find(&here);
    assert(here_state == spawning.levels.end()
           || std::ranges::none_of(here_state->second.dying, [](const auto& ring) { return std::ranges::contains(ring.ids, 9002); }));
    std::puts("OK: a pet's death goes on the ring of the level it fell on");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_dying_ring_world: %s\n", error.what());
    return 1;
}
