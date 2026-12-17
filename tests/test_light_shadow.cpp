// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// The player's shadowed light (FUN_00474d70 at light quality 2) against game.exe's own runs on its 48 x 48 grid
// (light_shadow_cases.inc, tools/emu/light_shadow.py): LightGrid::stamp_shadowed over the same blocked subtiles
// and ambient leaves every entry as game.exe does.
#include <light.hpp>

#include <cstddef>
#include <cstdio>
#include <exception>
#include <sstream>
#include <string>
#include <string_view>
#include <vector>

namespace {

struct ShadowCase { int x, y, radius, intensity, ambient; std::string_view blocked, changed; };

constexpr ShadowCase kCases[] = {
#include "light_shadow_cases.inc"
};

std::vector<int> numbers(std::string_view text) {
    std::string spaced(text);
    for (auto& letter : spaced)
        if (letter == ',') letter = ' ';
    std::istringstream stream(spaced);
    std::vector<int> out;
    for (int value = 0; stream >> value;) out.push_back(value);
    return out;
}

}  // namespace

int main() try {
    constexpr int kSide = d2d::rules::LightGrid::kGame, kOrigin = 1000;
    int checked = 0;
    for (const auto& light : kCases) {
        d2d::rules::LightGrid grid;
        grid.reset(kOrigin + kSide / 2, kOrigin + kSide / 2, light.ambient);
        const auto blocked = numbers(light.blocked);
        for (std::size_t i = 0; i + 1 < blocked.size(); i += 2) grid.blocked[std::size_t(blocked[i + 1] * kSide + blocked[i])] = 1;
        grid.stamp_shadowed(kOrigin * 8 + light.x, kOrigin * 8 + light.y, light.radius, light.intensity);
        std::vector<int> want(std::size_t(kSide * kSide), light.ambient);
        const auto changed = numbers(light.changed);
        for (std::size_t i = 0; i + 2 < changed.size(); i += 3) want[std::size_t(changed[i + 1] * kSide + changed[i])] = changed[i + 2];
        for (std::size_t cell = 0; cell < want.size(); ++cell)
            if (grid.values[cell] != want[cell]) {
                std::fprintf(stderr, "case %d (light %d,%d r %d i %d): entry %zu,%zu d2d %d, game.exe %d\n", checked, light.x, light.y, light.radius,
                             light.intensity, cell % kSide, cell / kSide, int(grid.values[cell]), want[cell]);
                return 1;
            }
        ++checked;
    }
    std::printf("OK: %d shadowed lights as game.exe's\n", checked);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_light_shadow: %s\n", error.what());
    return 1;
}
