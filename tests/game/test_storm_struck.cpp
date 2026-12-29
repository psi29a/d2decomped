// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Who the Storm shrine (FUN_00582da0) strikes on a hero's side: the player, its merc, its pets.
// `--storm-struck` is the d2d side of tools/emu/storm_struck.py: each case (pct, then {mode, life, room} for the
// player, the merc and three pets, mode -1 none, then the noise count, which d2d has no part in) and
// `| player merc pet1 pet2 pet3`, each one's life after storm_side (-1 none).
// Without arguments it replays tests/storm_struck_cases.inc (game.exe's own code, tools/emu/storm_struck.py inc
// 2000 1) and checks that --storm-struck refuses what the oracle refuses.

#include "../case_input.hpp"
#include "../storm_struck_cases.inc"

#include <ai/units.hpp>
#include <d2s_items.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <world/internal.hpp>

#include <array>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <iostream>
#include <iterator>
#include <limits>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <vector>

using namespace d2d::game;

namespace {

constexpr int kFields = 17, kSide = 5, kNear = 3, kPlayerModeRows = 19, kMonsterModeRows = 16;

using Case = std::array<int, kFields>;
using After = std::array<std::int64_t, kSide>;

// One case line, each field read in its range (storm_struck.py's parse): pct 0..100; the player's mode 0..18, the
// merc's and pets' -1..15; life 0..2^31 - 1; rooms 0..4; noise 0..3. None (-1) has life 0 and room 0, a dead player
// (0, 0x11) or merc (0, 0xc) life 0; the merc is in room 4 (another level) when its player is, and only then.
bool read_storm_case(std::istream& input, Case& fields) {
    std::string line;
    while (std::getline(input, line)) {
        if (line.find_first_not_of(" \t\r") == std::string::npos) continue;
        std::istringstream row(line);
        const auto bad = [&] { return std::invalid_argument("a case out of range or malformed: " + line); };
        if (!d2d::test::read_in(row, fields[0], 0, 100)) throw bad();
        for (int unit = 0; unit < kSide; ++unit) {
            int& mode = fields[std::size_t(1 + 3 * unit)];
            int& life = fields[std::size_t(2 + 3 * unit)];
            int& room = fields[std::size_t(3 + 3 * unit)];
            if (!d2d::test::read_in(row, mode, unit == 0 ? 0 : -1, (unit == 0 ? kPlayerModeRows : kMonsterModeRows) - 1) ||
                !d2d::test::read_in(row, life, 0, std::numeric_limits<int>::max()) || !d2d::test::read_in(row, room, 0, kNear + 1))
                throw bad();
            const bool dead = unit == 0 ? mode == 0 || mode == 0x11 : unit == 1 && (mode == 0 || mode == 0xc);
            if ((mode < 0 && (life != 0 || room != 0)) || (dead && life != 0)) throw bad();
        }
        if (fields[4] >= 0 && (fields[6] > kNear) != (fields[3] > kNear)) throw bad();
        if (!d2d::test::read_in(row, fields[kFields - 1], 0, 3) || !(row >> std::ws).eof()) throw bad();
        return true;
    }
    if (input.bad()) throw std::runtime_error("the case file can't be read");
    return false;
}

// A case's side after storm_side: rooms 0..2 are the search's (a place x of room + 0.5), 3 another room on the
// level; room 4 is another level (the player's: the hero's, its merc with it), its place one of the search's rooms here.
After storm_case(const Case& fields) {
    static const Level here, other;
    Fight::Hero hero;
    const auto place = [](UnitState& unit, int room) { unit.x = float(room % (kNear + 1)) + 0.5f; unit.y = 0.5f; };
    hero.character.stats.values[d2d::d2s::kLife] = fields[2];
    place(hero.player, fields[3]);
    if (fields[4] >= 0) {
        auto& merc = hero.merc.emplace();
        merc.mode = kMonsterModes[std::size_t(fields[4])];
        merc.set_life_fine(fields[5]);
        place(merc.unit, fields[6]);
    }
    for (int pet = 0; pet < 3; ++pet) {
        const int mode = fields[std::size_t(7 + 3 * pet)], life = fields[std::size_t(8 + 3 * pet)], room = fields[std::size_t(9 + 3 * pet)];
        if (mode < 0) continue;
        auto& made = hero.pets.emplace_back();
        made.monster.mode = kMonsterModes[std::size_t(mode)];
        made.monster.set_life_fine(life);
        made.where = room > kNear ? &other : &here;
        place(made.monster.unit, room);
    }
    storm_side(hero, fields[3] > kNear ? &other : &here, &here, [](float x, float) { return x < float(kNear); }, fields[0]);
    After after{ hero.character.stats.values[d2d::d2s::kLife], -1, -1, -1, -1 };
    if (hero.merc) after[1] = hero.merc->life_fine();
    std::size_t listed = 0;
    for (int pet = 0; pet < 3; ++pet)
        if (fields[std::size_t(7 + 3 * pet)] >= 0) after[std::size_t(2 + pet)] = hero.pets[listed++].monster.life_fine();
    return after;
}

// tools/emu/storm_struck.py's cases, refused alike. `rows`: what the cases gave, else printed.
int storm_cases(std::istream& input, std::vector<After>* rows = nullptr) {
    Case fields{};
    int count = 0;
    while (read_storm_case(input, fields)) {
        const After after = storm_case(fields);
        if (rows) rows->push_back(after);
        else {
            for (const int field : fields) std::printf("%d ", field);
            std::printf("|");
            for (const std::int64_t life : after) std::printf(" %lld", static_cast<long long>(life));
            std::printf("\n");
        }
        if (++count > d2d::test::kMaxCases) throw std::invalid_argument("more cases than a run takes");
    }
    if (count == 0) throw std::runtime_error("no case on stdin");
    return 0;
}

// Made-up rows --storm-struck refuses, as storm_struck.py does.
int refused() {
    constexpr std::string_view kGood = "50 1 25600 0 1 512 1 1 512 2 -1 0 0 -1 0 0 3";
    for (const char* text : { "50 1 25600 0 1 512 1 1 512 2 -1 0 0 -1 0 0\n",          // a field missing
                              "50 1 25600 0 1 512 1 1 512 2 -1 0 0 -1 0 0 3 0\n",      // one too many
                              "x 1 25600 0 1 512 1 1 512 2 -1 0 0 -1 0 0 3\n",         // a word
                              "101 1 25600 0 1 512 1 1 512 2 -1 0 0 -1 0 0 3\n",       // pct past 100
                              "50 19 25600 0 1 512 1 1 512 2 -1 0 0 -1 0 0 3\n",       // a player mode past PlrMode
                              "50 -1 0 0 1 512 1 1 512 2 -1 0 0 -1 0 0 3\n",           // no player
                              "50 1 25600 0 16 512 1 1 512 2 -1 0 0 -1 0 0 3\n",       // a merc mode past MonMode
                              "50 1 -1 0 1 512 1 1 512 2 -1 0 0 -1 0 0 3\n",           // life under 0
                              "50 1 2147483648 0 1 512 1 1 512 2 -1 0 0 -1 0 0 3\n",   // life past 32 bits
                              "50 1 25600 5 1 512 1 1 512 2 -1 0 0 -1 0 0 3\n",        // a player room past 4
                              "50 1 25600 0 1 512 4 1 512 2 -1 0 0 -1 0 0 3\n",        // the merc on another level, its player here
                              "50 1 25600 4 1 512 1 1 512 2 -1 0 0 -1 0 0 3\n",        // the player on another level, its merc here
                              "50 1 25600 0 1 512 1 1 512 5 -1 0 0 -1 0 0 3\n",        // a pet room past 4
                              "50 1 25600 0 1 512 1 1 512 2 -1 1 0 -1 0 0 3\n",        // none with life
                              "50 17 256 0 1 512 1 1 512 2 -1 0 0 -1 0 0 3\n",         // a dead player with life
                              "50 1 25600 0 12 512 1 1 512 2 -1 0 0 -1 0 0 3\n",       // a dead merc with life
                              "50 1 25600 0 1 512 1 1 512 2 -1 0 0 -1 0 0 4\n",        // noise past 3
                              "\n" }) {
        std::istringstream input(text);
        std::vector<After> rows;
        bool refused = false;
        try { storm_cases(input, &rows); } catch (const std::exception&) { refused = true; }
        if (!refused) throw std::runtime_error(std::string("--storm-struck took a bad case: ") + text);
    }
    std::istringstream good{ std::string(kGood) };
    std::vector<After> rows;
    storm_cases(good, &rows);
    std::printf("OK: --storm-struck refuses a missing or extra field, a word, a field out of its range, none with life, "
                "a dead player or merc with life, a merc and its player on different levels and no case\n");
    return 0;
}

// tests/storm_struck_cases.inc through --storm-struck's reader: each unit's life after as game.exe's.
int frozen() {
    std::string text;
    for (const auto& row : kStormStruckCases) {
        for (const int field : row.fields) text += std::to_string(field) + ' ';
        text += '\n';
    }
    std::istringstream input(text);
    std::vector<After> rows;
    storm_cases(input, &rows);
    int differ = 0;
    for (std::size_t k = 0; k < rows.size(); ++k)
        for (std::size_t unit = 0; unit < std::size_t(kSide); ++unit)
            if (rows[k][unit] != kStormStruckCases[k].after[unit]) {
                if (++differ <= 5)
                    std::fprintf(stderr, "differ: case %zu unit %zu: game %d, d2d %lld\n", k, unit, kStormStruckCases[k].after[unit],
                                 static_cast<long long>(rows[k][unit]));
            }
    if (rows.size() != std::size(kStormStruckCases) || differ != 0)
        throw std::runtime_error(std::to_string(differ) + " units of " + std::to_string(std::size(kStormStruckCases)) + " frozen cases differ");
    std::printf("OK: %zu frozen Storm shrine cases (player, merc, pets) as game.exe's\n", rows.size());
    return 0;
}

}  // namespace

int main(int argc, char** argv) try {
    const std::string_view mode = argc < 2 ? "--frozen" : argv[1];
    if (argc > 2 || (mode != "--frozen" && mode != "--storm-struck")) {
        std::fprintf(stderr, "usage: test_storm_struck [--storm-struck < cases]\n");
        return 2;
    }
    if (mode == "--storm-struck") return storm_cases(std::cin);
    frozen();
    return refused();
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_storm_struck: %s\n", error.what());
    return 1;
}
