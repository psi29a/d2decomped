// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// When a Bone Wall ends: MonAI row 84's init (FUN_005e0390) and think
// (FUN_005e0400). tests/bone_wall_end_cases.inc holds game.exe's answer for
// several values of the word the init adds to the frame (Skill1's Param2);
// Fight::summon's pet must end on the same frame. Needs the data; SKIPs without.

#include <ai/units.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <fight.hpp>
#include <fs.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <rules.hpp>
#include <spawning.hpp>
#include <world.hpp>

#include <algorithm>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <iterator>
#include <utility>

using namespace d2d::game;

namespace {

struct End { int frames, end; };
constexpr End kCases[] = {
#include "bone_wall_end_cases.inc"
};

}  // namespace

// Each case's pet must end on game.exe's frame (FUN_005e0390 / FUN_005e0400).
int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!fs::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str()); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (!data) { std::printf("FAIL: load_game_data failed\n"); return 1; }
    if (!data->patched) { std::printf("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)\n"); return D2D_TEST_SKIPPED; }
    d2d::rules::Rng rng(7);
    constexpr int kNecromancer = 2;
    auto made = new_character(*data, kNecromancer, "Headless", false, true, rng);
    Character character;
    character.character_class = kNecromancer;
    character.name = "Headless";
    character.header = std::move(made.header);
    character.stats = std::move(made.stats);
    character.items = std::move(made.items);
    character.panel = panel_stats(*data, character.header, character.items, character.stats);
    World world(&*data, -1, -1);
    world.enter(character);
    Level open = *data->level(d2d::rules::level_ids::kBloodMoor);
    std::ranges::fill(open.walk, std::uint16_t(0));
    world.level = &open;
    world.fight.enter(&open);
    world.actor->player.x = world.actor->player.y = 100.1f;
    auto skill = *data->skills.get(data->skills.by_name.at("Bone Wall"));
    const std::uint32_t now = 1000 * kTickMs;
    for (const auto& [frames, end] : kCases) {
        world.actor->pets.clear();
        world.fight.pending.clear();
        skill.par[1] = frames;
        world.fight.summon(skill, 1, 102.1f, 100.1f, now);
        assert(!world.actor->pets.empty());
        assert(world.actor->pets.back().until == now + std::uint32_t(end) * kTickMs);
    }
    std::printf("ok: %zu Bone Wall ends\n", std::size(kCases));
    return 0;
} catch (const std::exception& error) {
    std::printf("test_bone_wall_end: %s\n", error.what());
    return 1;
}
