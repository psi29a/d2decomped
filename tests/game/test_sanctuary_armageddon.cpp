// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Sanctuary's gleams (FUN_004c97c0) and Armageddon's falling rock (FUN_004f1d80) as game.exe ran them
// (tools/emu/sanctuary_armageddon.py): through Fight::sanctuary_gleams and Fight::falling_rock on the real rows,
// where each gleam stands, its facing, the draws it takes from the caster's client seed, and the rock's motion.

#include <ai/units.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <d2s_items.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <world.hpp>

#include <algorithm>
#include <array>
#include <cassert>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <utility>

using namespace d2d::game;

namespace {

constexpr int kSanctuary = 119;

struct Gleam { int x = 0, y = 0, dir = 0; };
struct Frame { int level; std::uint32_t seed, low, high; int count; std::array<Gleam, 58> gleams; };
struct Rock { int skill, level; std::array<int, 6> motion; };

#define D2D_GLEAM_CASES
constexpr Frame kFrames[] = {
#include "../sanctuary_armageddon_cases.inc"
};
#undef D2D_GLEAM_CASES
constexpr Rock kRocks[] = {
#include "../sanctuary_armageddon_cases.inc"
};

int subtile_of(float cells) { return int(std::floor(cells * 5)); }

}  // namespace

int main() try {
    namespace fs = std::filesystem;
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq (D2_MPQ_DIR)\n"); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data);
    if (!data->patched) { std::printf("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)\n"); return D2D_TEST_SKIPPED; }

    d2d::rules::Rng rng{ 7 };
    Character character;
    const auto made = new_character(*data, 3, "Headless", false, true, rng);
    character.character_class = 3;
    character.name = "Headless";
    character.header = made.header;
    character.stats = made.stats;
    character.items = made.items;
    character.panel = panel_stats(*data, character.header, character.items, character.stats);
    World world{ &*data, -1, -1 };
    world.enter(character);
    Level open = *data->level(d2d::rules::level_ids::kBloodMoor);
    std::ranges::fill(open.walk, std::uint16_t(0));
    world.level = &open;
    world.fight.enter(&open);
    auto& fight = world.fight;
    auto& actor = *world.actor;
    const std::uint32_t now = 1000 * kTickMs;
    int failed = 0;
    actor.aura = kSanctuary;
    for (const auto& want : kFrames) {
        const int level = want.level;
        fight.skill_level = [level](int) { return level; };
        fight.skill_base = fight.skill_level;
        actor.player.client_seed = d2d::rules::Rng(want.seed);
        fight.pending.clear();
        fight.sanctuary_gleams(now);
        bool ok = actor.player.client_seed.low == want.low && actor.player.client_seed.high == want.high && int(fight.pending.size()) == want.count;
        for (std::size_t k = 0; ok && k < fight.pending.size(); ++k) {
            const auto& made_gleam = fight.pending[k];
            const auto& gleam = want.gleams[k];
            ok = subtile_of(made_gleam.x) - subtile_of(actor.player.x) == gleam.x && subtile_of(made_gleam.y) - subtile_of(actor.player.y) == gleam.y
                 && made_gleam.dir == gleam.dir;
        }
        if (!ok && failed++ < 8) std::printf("sanctuary level %d seed %u: %zu gleams, game.exe %d\n", level, want.seed, fight.pending.size(), want.count);
    }
    actor.aura = -1;
    for (const auto& want : kRocks) {
        const auto* skill = data->skills.get(want.skill);
        assert(skill);
        fight.pending.clear();
        fight.falling_rock(*skill, want.level, actor.player.x, actor.player.y, now);
        bool ok = fight.pending.size() == 2;
        for (const auto& piece : fight.pending) {
            const auto& [position, velocity] = std::pair{ piece.motion.position, piece.motion.velocity };
            ok = ok && std::array<int, 6>{ position[0], position[1], position[2], velocity[0], velocity[1], velocity[2] } == want.motion;
        }
        if (!ok && failed++ < 8) std::printf("rock skill %d level %d: %zu pieces\n", want.skill, want.level, fight.pending.size());
    }
    if (failed) { std::printf("%d differ\n", failed); return 1; }
    std::printf("OK: %zu Sanctuary frames and %zu rocks as game.exe\n", std::size(kFrames), std::size(kRocks));
    return 0;
} catch (const std::exception& error) {
    std::printf("FAIL: %s\n", error.what());
    return 1;
}
