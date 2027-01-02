// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A warp's fade from black (FUN_004654c0 -> FUN_004dbfe0) is skipped when the player's current skill (skill list
// +0x10, FUN_00620250: the swing's while its mode runs, Fight::skill_in_use) has Skills.txt warp (byte +8 bit 0x40:
// Teleport, Dragon Flight). World::arrive's level change carries it (ev::LevelChanged::warp_skill), whatever moved
// the player. Needs the game data; SKIPs without it.

#include <character.hpp>
#include <character_store.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <rules.hpp>
#include <world.hpp>
#include <world/events.hpp>

#include <cassert>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <memory>
#include <variant>

namespace fs = std::filesystem;
using namespace d2d::game;

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::puts("SKIP: no d2data.mpq (D2_MPQ_DIR)"); return D2D_TEST_SKIPPED; }
    auto loaded = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (!loaded || !loaded->patched) { std::puts("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)"); return D2D_TEST_SKIPPED; }
    const auto& data = *loaded;
    const int teleport = data.skills.by_name.at("Teleport"), flight = data.skills.by_name.at("Dragon Flight"), fire_bolt = data.skills.by_name.at("Fire Bolt");
    assert(data.skills.get(teleport)->warp && data.skills.get(flight)->warp && !data.skills.get(fire_bolt)->warp && !data.skills.get(0)->warp);
    std::puts("OK: Skills.txt warp: Teleport and Dragon Flight, not Fire Bolt or Attack");

    d2d::rules::Rng rng{ 7 };
    Character character;
    auto made = new_character(data, 1, "Fader", false, true, rng);
    character.name = "Fader";
    character.header = made.header;
    character.stats = made.stats;
    character.items = made.items;
    character.panel = panel_stats(data, character.header, character.items, character.stats);
    auto world = std::make_unique<World>(&data, -1, -1);
    world->enter(character);
    const Level* moor = data.level(d2d::rules::level_ids::kBloodMoor);
    assert(moor);
    // The level change World::arrive files with the player in `mode`, swinging `skill`.
    const auto warp_skill = [&](int mode, int skill) {
        world->actor->events.clear();
        world->actor->pmode = mode;
        world->actor->swing_skill = skill;
        world->arrive(moor, 10, 10, "test");
        for (const auto& event : world->actor->events)
            if (const auto* changed = std::get_if<ev::LevelChanged>(&event)) { assert(changed->warp); return changed->warp_skill; }
        assert(false && "no level change");
        return false;
    };
    assert(warp_skill(kModeSC, teleport));
    assert(warp_skill(kModeSQ, flight));
    std::puts("OK: a warp in a Teleport's or Dragon Flight's mode keeps it: no fade");
    assert(!warp_skill(kModeNU, teleport));                  // its mode over: the skill list's +0x10 cleared (FUN_00463390)
    assert(!warp_skill(kModeSC, fire_bolt));
    assert(!warp_skill(kModeA1, 0));
    std::puts("OK: no current skill, or one without warp: the warp fades");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
