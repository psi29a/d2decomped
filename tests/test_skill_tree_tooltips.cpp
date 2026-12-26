// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Complete stock skill-tree text and colours (FUN_004eef00, FUN_004ef410).
#include <colour_text.hpp>
#include <gamedata_load.hpp>
#include <install.hpp>
#include <item_text.hpp>
#include <skill_text.hpp>
#include <skills.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <initializer_list>
#include <span>

namespace {

struct Case {
    const char* name;
    int skill, points, base, level;
    bool learned, centered;
    std::uint64_t digest;
};

constexpr Case kCases[] = {
#include "skill_tree_tip_cases.inc"
};

std::uint64_t visible_digest(std::span<const d2d::game::TextLine> lines) {
    std::uint64_t digest = 0xcbf29ce484222325ULL;
    const auto append = [&](std::uint8_t byte) {
        digest = (digest ^ byte) * 0x100000001b3ULL;
    };
    for (const auto& line : lines) {
        for (const auto& runs : d2d::tbl::colour_lines(line.text, line.colour)) {
            for (const auto& run : runs) {
                for (const unsigned char byte : run.text) {
                    append(std::uint8_t(run.colour));
                    append(byte);
                }
            }
        }
        append('\n');
    }
    return digest;
}

}  // namespace

int main() try {
    namespace fs = std::filesystem;
    const char* mpqs = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path dir = mpqs ? fs::path(mpqs) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    for (const char* archive : { "d2data.mpq", "d2exp.mpq", "d2char.mpq" }) {
        if (d2d::install::find_file(dir, archive)) continue;
        std::printf("SKIP: stock game archive %s is needed for full skill tooltips\n", archive);
        return D2D_TEST_SKIPPED;
    }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = d2d::game::load_game_data(dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data);
    if (data->language != 0) {
        std::puts("SKIP: the stock tooltip captures use English strings");
        return D2D_TEST_SKIPPED;
    }
    bool matches = true;
    for (const auto& test : kCases) {
        const auto* skill = data->skills.get(test.skill);
        assert(skill);
        d2d::rules::CalcEnv env;
        env.level = [&](int id) { return id == test.skill ? test.level : 0; };
        env.base_level = [&](int id) { return id == test.skill ? test.base : 0; };
        const bool show_requirements = test.points == 0 && test.level == 0;
        assert(show_requirements == test.centered);
        const auto lines = d2d::game::skill_tree_tip(*data, env, test.skill, test.level,
                                                    test.base >= skill->maxlvl, test.base == 0 && test.level > 0,
                                                    test.learned, show_requirements);
        const auto actual = visible_digest(lines);
        if (actual != test.digest) {
            std::fprintf(stderr, "%s: expected %016llx, got %016llx\n", test.name,
                         static_cast<unsigned long long>(test.digest), static_cast<unsigned long long>(actual));
            matches = false;
        }
    }
    return matches ? 0 : 1;
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
