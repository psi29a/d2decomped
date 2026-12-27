// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The skill buttons' tooltip (FUN_004ef990) on made-up rows and strings: the
// Assassin's Attack has a line of its own. No game data. With `--sweep CASES`
// (the game data needed), d2d's tooltips as tools/emu/skill_tip_sweep.py
// prints game.exe's.
#include <colour_text.hpp>
#include <gamedata_load.hpp>
#include <item_text.hpp>
#include <skill_text.hpp>
#include <skills.hpp>

#include "../test_data.hpp"
#include "made_up_strings.hpp"

#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <fstream>
#include <span>
#include <string>
#include <string_view>
#include <vector>

namespace {

// A tooltip top to bottom: lines split by '|', each run "<colour>:<text>~".
std::string canonical(std::span<const d2d::game::TextLine> lines) {
    std::string out;
    for (const auto& line : lines) {
        for (const auto& runs : d2d::tbl::colour_lines(line.text, line.colour))
            for (const auto& run : runs) {
                if (run.text.empty()) continue;
                out += std::to_string(run.colour);
                out += ':';
                out += run.text;
                out += '~';
            }
        out += '|';
    }
    return out;
}

// Attack's button for each class (FUN_004ef990): only class 6 has 0x5722.
int attack_button() {
    d2d::test::TestData made;
    made.data.strings = d2d::test::made_up_table({ { 0xf9e, "", "\n" }, { 1, "Name", "Strike" }, { 2, "Short", "plain blow" } });
    made.data.exp_strings = d2d::test::made_up_table({ { 0x5722 - 20000, "", "Finisher: " } });
    auto& attack = made.skill(0, "Attack");
    attack.str_name = "Name";
    attack.str_short = "Short";
    int failed = 0;
    for (int unit_class = -1; unit_class < 7; ++unit_class) {
        const auto got = canonical(d2d::game::skill_button_tip(made.data, {}, 0, 1, nullptr, unit_class));
        const std::string want = unit_class == 6 ? "0:Strike~|0:Finisher: plain blow~|" : "0:Strike~|0:plain blow~|";
        if (got != want) {
            std::fprintf(stderr, "class %d: '%s', want '%s'\n", unit_class, got.c_str(), want.c_str());
            ++failed;
        }
    }
    return failed;
}

// One sweep case per line: `kind skill level base synergy mastery clvl class
// difficulty maxed item learned`; synergy is every other skill's level.
int sweep(const std::filesystem::path& cases_path) {
    const char* mpqs = std::getenv("D2_MPQ_DIR");
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    if (!mpqs) return D2D_TEST_SKIPPED;
    auto data = d2d::game::load_game_data(mpqs, patch ? std::filesystem::path(patch) : std::filesystem::path{}, 0x1234);
    if (!data) return 1;
    if (!data->patched) return D2D_TEST_SKIPPED;   // the oracle runs 1.14d's tables
    std::ifstream cases(cases_path);
    std::string kind;
    int skill_id = 0, level = 0, base = 0, synergy = 0, mastery = 0, clvl = 0, unit_class = 0, difficulty = 0;
    int maxed = 0, item = 0, learned = 0;
    while (cases >> kind >> skill_id >> level >> base >> synergy >> mastery >> clvl >> unit_class >> difficulty >> maxed >> item >> learned) {
        data->difficulty = difficulty;
        d2d::rules::CalcEnv env;
        env.clvl = clvl;
        env.level = [&](int id) { return id == skill_id ? level : synergy; };
        env.base_level = [&](int id) { return id == skill_id ? base : synergy; };
        env.stat = [&](int stat) { return stat == 12 ? clvl : stat >= 329 && stat <= 332 ? mastery : 0; };
        std::vector<d2d::game::TextLine> corner;   // a button's own box (FUN_004ed3f0)
        const auto lines = kind == "button" ? d2d::game::skill_button_tip(*data, env, skill_id, level, &corner, unit_class)
                                            : d2d::game::skill_tree_tip(*data, env, skill_id, level, maxed != 0, item != 0, learned != 0,
                                                                        kind == "need");
        std::printf("tip %s %d %d %d %d %d %d %s^%s\n", kind.c_str(), skill_id, level, base, synergy, mastery, difficulty, canonical(lines).c_str(),
                    canonical(corner).c_str());
    }
    return 0;
}

}  // namespace

// The made-up check, or `--sweep CASES` for the whole-tooltip oracle.
int main(int argc, char** argv) try {
    if (argc > 2 && std::string_view(argv[1]) == "--sweep") return sweep(argv[2]);
    return attack_button() == 0 ? 0 : 1;
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
