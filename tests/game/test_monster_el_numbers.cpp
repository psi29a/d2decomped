// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// What a monster's El rows carry into a swing, against game.exe's own overlay (FUN_005a4f50, the stat words 0x30..0x42 it writes
// on a unit of each MonStats class at its level: tools/emu/el_rows.py game, tests/monster_el_rows_cases.inc). Each case is
// `id row difficulty level slots words`: the slots that carry a typed row of one mode and the stat words the real call left
// (`stat:value`, the pairs in whole points, poison x 10 and 2 x length, a stun its length). rules::monster_stats must give the
// same. FUN_005a4f50 asks FUN_006538a0 for mask 0x40 + slot, and bit 6 of that mask is El1's min, max and length (0x653bbc), so
// slots 2 and 3 take El1's numbers and keep only their own mode, type and chance (0x5a51d7..0x5a51ee, 0x5a525c); a chance of 0
// never rolls in (0x5a521d). Needs the MPQs and 1.14d's tables (D2_MPQ_DIR, D2_PATCH_INSTALLER, as test_game); it skips without.

#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <monsters.hpp>
#include <montypes.hpp>
#include <rules.hpp>

#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <iterator>
#include <map>
#include <sstream>
#include <string>

namespace fs = std::filesystem;

namespace {
constexpr const char* kCases[] = {
#include "monster_el_rows_cases.inc"
};

// The words one El row writes (FUN_005a4f50's jump table at 0x5a5444), from d2d's row in whole points.
void add_words(std::map<int, int>& words, const d2d::rules::MonStats::El& element) {
    auto add = [&](int stat, int value) { if (value != 0) words[stat] += value; };
    switch (element.type) {
        case 0: add(0x30, element.min); add(0x31, element.max); break;
        case 1: add(0x32, element.min); add(0x33, element.max); break;
        case 4: add(0x34, element.min); add(0x35, element.max); break;
        case 2: add(0x36, element.min); add(0x37, element.max); add(0x38, element.dur); break;
        case 3: add(0x39, element.min * 10); add(0x3a, element.max * 10); add(0x3b, element.dur * 2); break;
        case d2d::rules::kElLifeDrain: add(0x3c, element.min); add(0x3d, element.max); break;
        case d2d::rules::kElManaDrain: add(0x3e, element.min); add(0x3f, element.max); break;
        case d2d::rules::kElStaminaDrain: add(0x40, element.min); add(0x41, element.max); break;
        case d2d::rules::kElStun: add(0x42, element.dur); break;
        default: break;
    }
}
}   // namespace

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq (D2_MPQ_DIR)\n"); return D2D_TEST_SKIPPED; }
    auto data = d2d::game::load_game_data(fs::path(mpq_dir), patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (!data || !data->patched) { std::printf("SKIP: 1.14d's MonStats: set D2_PATCH_INSTALLER\n"); return D2D_TEST_SKIPPED; }
    int failed = 0;
    for (const char* line : kCases) {
        std::istringstream words(line);
        std::string id, slots, word;
        int row = 0, difficulty = 0, level = 0;
        words >> id >> row >> difficulty >> level >> slots;
        std::map<int, int> want, have;
        while (words >> word) if (word != "-") want[std::atoi(word.c_str())] = std::atoi(word.c_str() + word.find(':') + 1);
        d2d::rules::Rng rng(1);
        const auto stats = d2d::rules::monster_stats(data->monsters, row, difficulty, rng, 0, 1, level);
        std::istringstream list(slots);
        for (std::string slot; std::getline(list, slot, ',');) add_words(have, stats.elements[std::size_t(std::atoi(slot.c_str()))]);
        if (stats.level != level || have != want) {
            if (++failed <= 10) std::fprintf(stderr, "FAIL: %s difficulty %d level %d slots %s\n", id.c_str(), difficulty, level, slots.c_str());
        }
    }
    if (failed) { std::fprintf(stderr, "FAIL: %d of %zu cases differ from game.exe\n", failed, std::size(kCases)); return 1; }
    std::printf("ok %zu cases\n", std::size(kCases));
    return 0;
} catch (const std::exception& e) {
    std::fprintf(stderr, "FAIL: %s\n", e.what());
    return 1;
}
