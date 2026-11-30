// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Golden worlds: every level's monster pool for a map seed and difficulty
// (start_spawning: the regions on the game seed's first step), against
// game.exe's own FUN_005479c0 over all levels, frozen as an FNV-1a 64 per
// world by tools/emu/golden_world.py. Needs the 1.14d game data.

#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <spawning.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <iterator>
#include <string>

namespace fs = std::filesystem;

namespace {

struct Case { std::uint32_t seed; int difficulty, levels; std::uint64_t hash; };

constexpr Case kCases[] = {
#include "golden_world_cases.inc"
};

std::uint64_t fnv1a64(const std::string& text) {
    std::uint64_t value = 0xcbf29ce484222325ull;
    for (const char byte : text) value = (value ^ std::uint8_t(byte)) * 0x100000001b3ull;
    return value;
}

}  // namespace

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::puts("SKIP: no d2data.mpq (D2_MPQ_DIR)"); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = d2d::game::load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data);
    if (!data->patched) { std::puts("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)"); return D2D_TEST_SKIPPED; }
    for (const auto& test : kCases) {
        data->map_seed = test.seed;
        const auto spawning = d2d::game::start_spawning(*data, test.difficulty);
        std::string text;
        int levels = 0;
        for (std::size_t level = 1; level < spawning.regions.size(); ++level) {
            const auto& region = spawning.regions[level];
            if (region.spawns == 0) continue;
            text += std::to_string(level) + ":";
            for (std::size_t k = 0; k < region.spawns; ++k) text += (k ? "," : "") + std::to_string(region.types[k].first);
            text += ";";
            ++levels;
        }
        if (levels != test.levels || fnv1a64(text) != test.hash) {
            std::fprintf(stderr, "test_golden_world: map seed %u, difficulty %d: %d levels, hash %016llx\n", test.seed, test.difficulty, levels,
                         static_cast<unsigned long long>(fnv1a64(text)));
            return 1;
        }
    }
    std::printf("OK: %zu worlds' monster pools match game.exe\n", std::size(kCases));
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_golden_world: %s\n", error.what());
    return 1;
}
