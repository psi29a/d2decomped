// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game install_detect mpq
// Runes.txt as game.exe 1.14d loads it (FUN_006394a0): each row's name, complete and server flags, save id,
// item types, runes and mods. tools/emu/load_runes.py runs game.exe's.
#include "table_dump.hpp"

#include <gamedata.hpp>
#include <mpq.hpp>

#include <cstdio>
#include <exception>
#include <format>
#include <string>
#include <vector>

namespace {

#include "load_runes_cases.inc"

std::string joined(const std::vector<std::string>& codes) {
    std::string text;
    for (const auto& code : codes) text += (text.empty() ? "" : ",") + code;
    return text.empty() ? "-" : text;
}

std::vector<std::string> dump(const d2d::game::GameData& data, const d2d::mpq::Stack&) {
    std::vector<std::string> lines;
    for (const auto& word : data.rules.runewords)
        lines.push_back(std::format("{} complete {} server {} id {} types {} not {} runes {} mods {}", word.name, int(word.complete), int(word.ladder), word.save_id,
                                    joined(word.itypes), joined(word.etypes), joined(word.runes), d2d::test::mod_text(data.rules, word.mods, 7)));
    return lines;
}

}  // namespace

int main(int argc, char** argv) try {
    return d2d::test::run_table_test(argc, argv, dump, kTables, kLines, kRealDigest, kRealRows);
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_load_runes: %s\n", error.what());
    return 1;
}
