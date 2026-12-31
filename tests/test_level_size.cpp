// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: drlg
// A level's size is its difficulty's own (Levels.txt SizeX / SizeY, (N), (H): FUN_00642d10). 1.14d's rows are the same
// size on all three, so the table here is made up.
#include <outdoor_data.hpp>
#include <txt.hpp>

#include <cassert>
#include <cstdio>
#include <exception>
#include <utility>

int main() try {
    const d2d::txt::Table levels({ "Id", "DrlgType", "SizeX", "SizeY", "SizeX(N)", "SizeY(N)", "SizeX(H)", "SizeY(H)", "OffsetX", "OffsetY" },
                                 { { "2", "3", "80", "72", "88", "96", "104", "112", "-1", "-1" } }, "Levels.txt");
    using Size = std::pair<int, int>;
    const Size sizes[] = { { 80, 72 }, { 88, 96 }, { 104, 112 } };
    for (int difficulty = 0; difficulty < 3; ++difficulty) {
        const auto& size = sizes[difficulty];
        assert(d2d::drlg::level_size(levels, 0, difficulty) == size);
        const auto defs = d2d::drlg::level_defs(levels, difficulty);
        const auto found = defs.find(2);
        assert(found != defs.end() && found->second.width == size.first && found->second.height == size.second);
    }
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_level_size: %s\n", error.what());
    return 1;
}
