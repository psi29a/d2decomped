// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The Countess's treasure classes (quests-act1.md "Countess drop"): her item class, then her rune
// class, 3 picks at 15 in 20 each. So 1 kill in 64 rolls no rune from it.

#include <drops.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <rules.hpp>

#include <algorithm>
#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <string>
#include <vector>

namespace fs = std::filesystem;

namespace {

constexpr int kKills = 64'000;

// What `kills` seeds roll from the class: how often each count of runes came.
std::array<int, 7> rune_counts(const d2d::rules::Tables& tables, const std::string& treasure_class) {
    std::array<int, 7> counts{};
    std::vector<d2d::rules::Drop> drops;
    for (std::uint32_t kill = 0; kill < std::uint32_t(kKills); ++kill) {
        d2d::rules::Rng rng{ kill * 0x9E3779B1u };
        drops.clear();
        d2d::rules::roll_drops(tables, treasure_class, 12, rng, drops);
        const auto runes = std::ranges::count_if(drops, [](const auto& drop) {
            return drop.code.size() == 3 && drop.code[0] == 'r' && drop.code[1] >= '0' && drop.code[1] <= '9';
        });
        ++counts.at(std::size_t(runes));
    }
    return counts;
}

}  // namespace

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!fs::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str()); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    const auto data = d2d::game::load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data);
    if (!data->patched) { std::printf("SKIP: these checks are 1.14d's (set D2_PATCH_INSTALLER)\n"); return D2D_TEST_SKIPPED; }

    for (const char* difficulty : { "", " (N)", " (H)" }) {
        const auto rolled = rune_counts(data->rules, std::string("Countess Rune") + difficulty);
        const auto dropped = rune_counts(data->rules, std::string("Countess") + difficulty);
        std::printf("Countess%s: rune class 0..3 %d %d %d %d; with her items, none %d\n", difficulty, rolled[0], rolled[1], rolled[2], rolled[3], dropped[0]);
        // 1, 9, 27 and 27 in 64, each within five standard deviations.
        assert(std::abs(rolled[0] - kKills / 64) < 160);
        assert(std::abs(rolled[1] - kKills * 9 / 64) < 440);
        assert(std::abs(rolled[2] - kKills * 27 / 64) < 625);
        assert(std::abs(rolled[3] - kKills * 27 / 64) < 625);
        // Her item class can add one, never take one away: six items at most, and it picks five.
        assert(dropped[0] > 0 && dropped[0] < kKills / 64 + 160);
    }
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_countess_drops: %s\n", error.what());
    return 1;
}
