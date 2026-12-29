// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game install_detect mpq
// TreasureClassEx.txt as game.exe 1.14d loads it (FUN_0065a390: FUN_006547d0, its entries FUN_00654440):
// each class's group, level, picks, NoDrop, quality modifiers, entries (item, gold, class, unique or set
// by name, weight, mul) and the group's next row. tools/emu/load_treasure.py runs game.exe's.
#include "table_dump.hpp"

#include <gamedata.hpp>
#include <mpq.hpp>
#include <rules.hpp>

#include <cstddef>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <format>
#include <string>
#include <utility>
#include <vector>

namespace {

#include "load_treasure_cases.inc"

std::vector<std::string> dump(const d2d::game::GameData& data, const d2d::mpq::Stack& mpqs) {
    std::vector<std::string> lines;
    const auto table = d2d::test::read_table(mpqs, "TreasureClassEx");
    for (std::size_t row = 0; row < table.size(); ++row) {
        const std::string name(table.get(row, "Treasure Class"));
        const auto found = data.rules.treasure.find(name);
        if (found == data.rules.treasure.end()) { lines.push_back(name + " missing"); continue; }
        const auto& treasure = found->second;
        std::string line = std::format("{} group {} level {} picks {} nodrop {} mods {} {} {} {} next {}:", name, treasure.group, treasure.level, treasure.picks,
                                       treasure.nodrop, treasure.mod[0], treasure.mod[1], treasure.mod[2], treasure.mod[3], treasure.next.empty() ? "-" : treasure.next);
        for (std::size_t entry = 0; entry < treasure.items.size(); ++entry) {
            std::string code = treasure.items[entry].first;
            int index = treasure.entry_index[entry], flags = treasure.entry_flags[entry];
            if (code.starts_with("gld,mul=")) {              // kept whole; the roll reads its number (drops.cpp)
                index = std::atoi(code.c_str() + 8);
                code = "gld";
            }
            if (data.rules.treasure.contains(code)) flags |= 4;
            line += std::format(" {}*{}/{}/{}", code, treasure.items[entry].second, flags, index);
        }
        lines.push_back(std::move(line));
    }
    return lines;
}

}  // namespace

int main(int argc, char** argv) try {
    return d2d::test::run_table_test(argc, argv, dump, kTables, kLines, kRealDigest, kRealRows);
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_load_treasure: %s\n", error.what());
    return 1;
}
