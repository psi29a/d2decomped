// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// rules::leap_landing against game.exe 1.14d's own answers (tools/emu/leap_landing.py, FUN_005d9a10):
// the points asked for a free spot, in order, and the landing.

#include <leap.hpp>

#include <array>
#include <cassert>
#include <cstddef>
#include <cstdio>
#include <exception>
#include <optional>
#include <sstream>
#include <string>
#include <utility>

namespace {

constexpr const char* kCases[] = {
#include "../leap_landing_cases.inc"
};

// A point as the case lines write it.
std::string point(int x, int y) { return std::to_string(x) + ',' + std::to_string(y); }

}  // namespace

// Replays every case and counts the answers that differ from game.exe's.
int main() try {
    int differ = 0;
    for (const std::string line : kCases) {
        std::istringstream words(line);
        int caster_x = 0, caster_y = 0, point_x = 0, point_y = 0, range = 0;
        words >> caster_x >> caster_y >> point_x >> point_y >> range;
        std::array<std::array<int, 3>, 3> tries{};                       // outcome, dx, dy
        for (auto& [outcome, dx, dy] : tries) words >> outcome >> dx >> dy;
        assert(!words.fail());
        std::size_t asked = 0;
        int outcome = 0;
        std::string calls;
        const auto free_spot = [&](int x, int y) -> std::optional<std::pair<int, int>> {
            assert(asked < tries.size());
            const auto& [what, dx, dy] = tries[asked++];
            outcome = what;
            calls += (calls.empty() ? "" : " ") + point(x, y);
            if (what == 0 || what == 2) return std::nullopt;              // FUN_0064d910's refusal is no spot here
            return std::pair{ x + dx, y + dy };
        };
        const auto spot = d2d::rules::leap_landing(caster_x, caster_y, point_x, point_y, range, free_spot, [&](int, int) { return outcome != 3; });
        const std::string got = calls + " | " + (spot ? point(spot->first, spot->second) : "none");
        const auto want = line.substr(line.find(" | ") + 3);
        if (got != want && ++differ <= 10) std::printf("%s\n  d2d %s\n", line.c_str(), got.c_str());
    }
    std::printf("%zu leap landings, %d differ\n", std::size(kCases), differ);
    return differ ? 1 : 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_leap_landing_cases: %s\n", error.what());
    return 1;
}
