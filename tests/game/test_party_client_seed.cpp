// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A new act makes each player's client unit where that player lands (FUN_00466200): its first seed is a step of
// its own room's stream (FUN_00465fd0), for the party brought along as for the mover. Seeded before it had moved,
// a partner took the seed of the room at its old act's spot, or none. The REAL World::arrive. Needs the game
// data; SKIPs without it.
#include <character.hpp>
#include <character_store.hpp>
#include <d2s.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <rules.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <memory>

namespace fs = std::filesystem;
using namespace d2d::game;

namespace {

// A new character of `name`.
Character make_character(const GameData& data, const char* name, d2d::rules::Rng& rng) {
    Character character;
    auto made = new_character(data, d2d::d2s::kNecromancer, name, false, true, rng);
    character.name = name;
    character.header = made.header;
    character.stats = made.stats;
    character.items = made.items;
    character.panel = panel_stats(data, character.header, character.items, character.stats);
    return character;
}

// Whether `player`'s client seed is one of the first steps of the stream of the room it stands in.
bool seeded_where_it_stands(const Level& level, const World::Player& player, const char* who) {
    const int room = room_of(level, player.player.x, player.player.y);
    assert(room >= 0 && std::size_t(room) < level.room1_seeds.size());
    d2d::rules::Rng stream{ level.room1_seeds[std::size_t(room)] };
    for (int step = 0; step < 500; ++step)
        if (stream.next() == player.player.client_seed.low && player.player.client_seed.high == 666) return true;
    std::printf("FAIL: %s in room %d has client seed %u\n", who, room, unsigned(player.player.client_seed.low));
    return false;
}

}  // namespace

// Two players on one screen go from act 1 to an act 3 level.
int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::puts("SKIP: no d2data.mpq (D2_MPQ_DIR)"); return D2D_TEST_SKIPPED; }
    auto loaded = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (!loaded || !loaded->patched) { std::puts("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)"); return D2D_TEST_SKIPPED; }
    const auto& data = *loaded;
    d2d::rules::Rng rng{ 7 };
    auto world = std::make_unique<World>(&data, -1, -1);
    world->enter(make_character(data, "Mover", rng));
    const auto& partner = world->join(make_character(data, "Partner", rng));
    constexpr int kDisusedFane = 95;
    const auto* fane = data.level(kDisusedFane);
    assert(fane);
    world->arrive(fane, float(fane->ds1.width()) / 2, float(fane->ds1.height()) / 2, "a test");
    assert(world->level == fane && world->actor != &partner);
    const bool mover = seeded_where_it_stands(*fane, *world->actor, "the mover");
    const bool other = seeded_where_it_stands(*fane, partner, "the partner");
    if (!mover || !other) return 1;
    std::puts("OK: in a new act each player's client seed is its own landing room's (FUN_00465fd0)");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_party_client_seed: %s\n", error.what());
    return 1;
}
