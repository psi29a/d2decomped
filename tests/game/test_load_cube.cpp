// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game install_detect mpq
// CubeMain.txt as game.exe 1.14d loads it (FUN_00669130, its inputs FUN_00668600, its outputs FUN_00668a90):
// each recipe's row, inputs, outputs and mods. tools/emu/load_cube.py runs game.exe's.
#include "table_dump.hpp"

#include <cube.hpp>
#include <gamedata.hpp>
#include <mpq.hpp>

#include <array>
#include <cstddef>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <format>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace {

#include "load_cube_cases.inc"

std::string shown(const d2d::rules::CubeInput& input) {
    if (input.flags == 0) return "-";
    const std::string code = input.code.empty() ? "any" : input.code;
    return std::format("{:x}/{}/{}/{}/{}", input.flags, code, input.named, input.quality, input.qty);
}

std::string shown(const d2d::rules::CubeOutput& output) {
    if (output.kind == 0 && output.flags == 0 && output.lvl == 0 && output.plvl == 0 && output.ilvl == 0 && output.mods.empty()) return "-";
    std::string text = std::format("{:x}/{:x}/{}/{}/{}/{} lvl {} {} {}", output.flags, output.kind, output.code.empty() ? "-" : output.code, output.named, output.quality,
                                   output.qty, output.lvl, output.plvl, output.ilvl);
    const auto affix = [](const std::vector<int>& ids, std::size_t slot) { return slot < ids.size() ? ids[slot] : 0; };
    text += std::format(" pre {} {} {} suf {} {} {} mods", affix(output.prefixes, 0), affix(output.prefixes, 1), affix(output.prefixes, 2), affix(output.suffixes, 0),
                        affix(output.suffixes, 1), affix(output.suffixes, 2));
    for (std::size_t at = 0; at < 5; ++at) {
        if (at >= output.mods.size()) { text += " -"; continue; }
        const auto& [mod, chance] = output.mods[at];
        text += std::format(" {}/{}/{}/{}/{}", d2d::test::lower_case(mod.code), std::atoi(mod.param.c_str()), mod.min, mod.max, chance);
    }
    return text;
}

std::vector<std::string> dump(const d2d::game::GameData& data, const d2d::mpq::Stack&) {
    static constexpr std::array<std::string_view, 7> kClasses{ "ama", "sor", "nec", "pal", "bar", "dru", "ass" };
    std::vector<std::string> lines;
    for (std::size_t row = 0; row < data.cube_recipes.size(); ++row) {
        const auto& recipe = data.cube_recipes[row];
        std::string line = std::format("{} enabled {} ladder {} diff {} class {} op {} {} {} inputs {} version {}:", row, int(recipe.enabled), int(recipe.ladder), recipe.min_diff,
                                       recipe.cls < 0 ? "-" : kClasses.at(std::size_t(recipe.cls)), recipe.op, recipe.param, recipe.value, recipe.numinputs, recipe.version);
        for (const auto& input : recipe.inputs) line += " " + shown(input);
        for (const auto& output : recipe.outputs) line += " | " + shown(output);
        lines.push_back(std::move(line));
    }
    return lines;
}

}  // namespace

int main(int argc, char** argv) try {
    return d2d::test::run_table_test(argc, argv, dump, kTables, kLines, kRealDigest, kRealRows);
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_load_cube: %s\n", error.what());
    return 1;
}
