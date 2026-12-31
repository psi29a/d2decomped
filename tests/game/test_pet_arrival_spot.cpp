// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Taking a warp into a level for the first time: its rooms stamp their objects and the player is moved off them.
// The pets and the mercenary come to where the player ends up (FUN_00554ea0 finds the spot, places the player, then
// FUN_005754b0 moves the pets to it), not to the spot before the rooms were up, inside what they made, where no
// path led out (issue #1424). The Disused Fane's way out to Kurast Bazaar is such a spot. The REAL
// World::travel_warp and World::tick. Needs the game data; SKIPs without it.
#include <ai/units.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <d2s.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <rules.hpp>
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

namespace fs = std::filesystem;
using namespace d2d::game;

// Skeletons and a mercenary through a first warp: on their owner's subtile, then after it (FUN_005754b0).
int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::puts("SKIP: no d2data.mpq (D2_MPQ_DIR)"); return D2D_TEST_SKIPPED; }
    auto loaded = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (!loaded || !loaded->patched) { std::puts("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)"); return D2D_TEST_SKIPPED; }
    const auto& data = *loaded;
    d2d::rules::Rng rng{ 7 };
    Character character;
    auto made = new_character(data, d2d::d2s::kNecromancer, "Mover", false, true, rng);
    character.name = "Mover";
    character.header = made.header;
    character.stats = made.stats;
    character.items = made.items;
    character.panel = panel_stats(data, character.header, character.items, character.stats);
    auto world = std::make_unique<World>(&data, -1, -1);
    world->enter(character);
    auto* actor = world->actor;
    constexpr int kDisusedFane = 95, kKurastBazaar = 80;
    const auto* fane = data.level(kDisusedFane);
    assert(fane && !fane->warps.empty());
    world->arrive(fane, float(fane->ds1.width()) / 2, float(fane->ds1.height()) / 2, "a test");
    const auto& raise = *data.skills.get(data.skills.by_name.at("Raise Skeleton"));
    world->fight.skill_level = [&](int skill) { return skill == raise.id ? 8 : 0; };
    world->fight.skill_base = world->fight.skill_level;
    std::uint32_t now = 100000;
    const auto env = world->fight.calc_env();
    for (int count = 0; count < 4; ++count)
        world->fight.summon_one(raise, data.monsters.row(raise.summon), 8, env, actor->player.x + 1, actor->player.y, now);
    const auto hireling = std::ranges::find(data.mercs, "act2hire", [](const auto& row) { return row.second.npc.id; });
    assert(hireling != data.mercs.end());
    actor->character.header.merc_type = std::uint16_t(hireling->first);
    actor->character.header.merc_seed = 7;
    actor->character.header.merc_dead = false;
    world->spawn_merc();
    assert(actor->merc && actor->pets.size() == 4);
    const auto warp = fane->warps.front();
    world->travel_warp(warp);
    assert(world->level && world->level->id == kKurastBazaar);
    int failed = 0;
    const auto landed = [&](const Monster& follower, const char* who) {
        if (follower.unit.x.subtile() == actor->player.x.subtile() && follower.unit.y.subtile() == actor->player.y.subtile()) return;
        std::printf("FAIL: %s at %.1f, %.1f, its owner at %.1f, %.1f\n", who, double(float(follower.unit.x)), double(float(follower.unit.y)),
                    double(float(actor->player.x)), double(float(actor->player.y)));
        ++failed;
    };
    for (const auto& pet : actor->pets) landed(pet.monster, "a skeleton");
    landed(*actor->merc, "the mercenary");
    if (failed) return 1;
    for (int tick = 0; tick < 300; ++tick, now += kTickMs) {       // the warp walks the player out; all follow
        world->fight.monsters.clear();
        world->tick({}, now + kTickMs, now);
    }
    const auto off = [&](const Monster& follower) { return std::hypot(float(follower.unit.x) - float(actor->player.x), float(follower.unit.y) - float(actor->player.y)); };
    for (const auto& pet : actor->pets) assert(off(pet.monster) < 8.f);
    assert(off(*actor->merc) < 8.f);
    std::puts("OK: the pets and the mercenary come to where the player ends up (FUN_00554ea0, FUN_005754b0)");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_pet_arrival_spot: %s\n", error.what());
    return 1;
}
