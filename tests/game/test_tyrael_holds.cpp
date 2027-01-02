// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Whether Tyrael may leave Duriel's Lair (FUN_0059df50 from his think's 0x5e74b5, its sweep 0x59df30): a game
// joined done (+0x3d) lets him, no portal yet (+0xf) keeps him, else a player within 12 keeps him.
// `--cases FILE` is the d2d side of tools/emu/tyrael_holds.py: each case line `done portal tx ty n x y where ...`
// (Tyrael's subtile, then each player's 16.16 place and 0 this turn's, 1 elsewhere) printed with ` | ` and 1 when
// World::tyrael_frame lets him go; with no argument, the reader's checks, the rim and the frozen replay. Made-up
// rows (test_data.hpp): no game files needed.
#include <ai.hpp>
#include <ai/units.hpp>
#include <character.hpp>
#include <ds1.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <npc.hpp>
#include <quests.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include "../case_input.hpp"

#include <array>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <fstream>
#include <ios>
#include <istream>
#include <iterator>
#include <memory>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

using namespace d2d::game;

namespace {

// The producer's bounds (tyrael_holds.py parse): every subtile 100..3000, one to three players.
constexpr int kLowest = 100, kHighest = 3000, kMostPlayers = 3;
constexpr std::uint32_t kLowestFine = std::uint32_t(kLowest) << 16, kHighestFine = (std::uint32_t(kHighest) << 16) | 0xffffu;
constexpr int kTyraelSize = 2;           // MonStats2 row 251 (tyrael1) SizeX
constexpr int kMapCells = 610;

struct HoldsPlayer {
    std::uint32_t x = 0, y = 0;
    int where = 0;
};

struct HoldsCase {
    int done = 0, portal = 0, tyrael_x = 0, tyrael_y = 0, count = 0;
    std::array<HoldsPlayer, kMostPlayers> players{};
};

// One case line, each field in its range, the first player this turn's; throws std::invalid_argument on anything else.
HoldsCase parse_case(const std::string& line) {
    HoldsCase row;
    std::istringstream fields{ line };
    using d2d::test::read_in;
    bool read = read_in(fields, row.done, 0, 1) && read_in(fields, row.portal, 0, 1) && read_in(fields, row.tyrael_x, kLowest, kHighest)
             && read_in(fields, row.tyrael_y, kLowest, kHighest) && read_in(fields, row.count, 1, kMostPlayers);
    for (int i = 0; read && i < row.count; ++i) {
        auto& player = row.players[std::size_t(i)];
        read = read_in(fields, player.x, kLowestFine, kHighestFine) && read_in(fields, player.y, kLowestFine, kHighestFine)
            && read_in(fields, player.where, 0, 1);
    }
    if (!read || !(fields >> std::ws).eof() || row.players[0].where != 0) throw std::invalid_argument("a case out of range: " + line);
    return row;
}

Fine at(std::uint32_t raw) {
    Fine fine;
    fine.raw = raw;
    return fine;
}

struct Arena {
    d2d::test::TestData fixture;
    Level lair, town;
    Character character;

    Arena() {
        lair.id = d2d::rules::SevenTombsQuest::kLair;
        town.id = d2d::rules::level_ids::kLutGholein;
        lair.ds1 = town.ds1 = d2d::ds1::Map(kMapCells, kMapCells, 1, 1);
        auto& tyrael = lair.npcs.emplace_back();
        tyrael.root = "monsters";
        tyrael.hc_idx = d2d::rules::SevenTombsQuest::kTyrael;
        tyrael.size_x = tyrael.size_y = kTyraelSize;
        character.character_class = 0;
        character.name = "Holder";
    }

    // Whether Tyrael's think in the Lair's turn lets him go: this turn's players in World::players, the others in
    // World::elsewhere (split levels); a slot the case leaves empty is a player in Lut Gholein.
    bool leaves(const HoldsCase& row) {
        auto& tyrael = lair.npcs.front();
        tyrael.x = (float(row.tyrael_x) + 0.5f) / 5;
        tyrael.y = (float(row.tyrael_y) + 0.5f) / 5;
        World world(&fixture.data, -1, -1);
        world.level = &lair;
        world.actor->character = character;
        for (int i = 1; i < kMostPlayers; ++i) world.join(character, true);
        world.split_levels = true;
        world.npc_states = npc_start(lair);
        world.tombs.tyrael_portal = row.portal != 0;
        world.tombs.tyrael_done = row.done != 0;
        world.tombs.open = row.done == 0;
        std::vector<std::unique_ptr<World::Player>> away;
        for (std::size_t i = world.players.size(); i-- > 0;) {
            auto& player = *world.players[i];
            const bool present = int(i) < row.count;
            player.on_level = present ? &lair : &town;
            player.player.x = present ? at(row.players[i].x) : at(kLowestFine);
            player.player.y = present ? at(row.players[i].y) : at(kLowestFine);
            if (i > 0 && present && row.players[i].where == 1) {
                away.push_back(std::move(world.players[i]));
                world.players.erase(world.players.begin() + std::ptrdiff_t(i));
            }
        }
        for (const auto& player : away) world.elsewhere.push_back(player.get());
        world.tyrael_frame();
        world.elsewhere.clear();
        return world.tombs.tyrael_gone;
    }
};

std::string case_text(const HoldsCase& row) {
    std::string out = std::to_string(row.done) + " " + std::to_string(row.portal) + " " + std::to_string(row.tyrael_x) + " "
                    + std::to_string(row.tyrael_y) + " " + std::to_string(row.count);
    for (int i = 0; i < row.count; ++i) {
        const auto& player = row.players[std::size_t(i)];
        out += " " + std::to_string(player.x) + " " + std::to_string(player.y) + " " + std::to_string(player.where);
    }
    return out;
}

int oracle_cases(Arena& arena, const char* path) {
    std::ifstream input(path);
    if (!input) throw std::runtime_error(std::string("can't read ") + path);
    std::string line;
    int count = 0;
    while (std::getline(input, line)) {
        if (line.find_first_not_of(" \t\r") == std::string::npos) continue;
        if (++count > d2d::test::kMaxCases) throw std::invalid_argument("more cases than the test runs");
        const auto row = parse_case(line);
        std::printf("%s | %d\n", case_text(row).c_str(), int(arena.leaves(row)));
    }
    if (count == 0) throw std::runtime_error("no case in the file");
    return 0;
}

// Made-up lines the reader refuses, as tyrael_holds.py's parse does: a player missing or one too many, a done of 2,
// Tyrael under subtile 100, a player's where of 2, the first player elsewhere, no player.
void refused_cases() {
    for (const char* text : { "0 1 1000 1000 2 65536000 65536000 0", "0 1 1000 1000 1 65536000 65536000 0 65536000",
                              "2 1 1000 1000 1 65536000 65536000 0", "0 1 99 1000 1 65536000 65536000 0",
                              "0 1 1000 1000 1 65536000 65536000 2",
                              "0 1 1000 1000 1 65536000 65536000 1", "0 1 1000 1000 0" }) {
        bool refused = false;
        try { static_cast<void>(parse_case(text)); } catch (const std::invalid_argument&) { refused = true; }
        if (!refused) throw std::runtime_error(std::string("the reader took a bad case: ") + text);
    }
    std::printf("OK: the reader refuses short and long lines and cases out of range\n");
}

// The rim, one player a whole subtile off on one or both axes (FUN_006416d0: each gap less 1 + 1, then (the smaller
// + twice the larger) / 2, under 12 keeps him): 13 off on one axis is 11 and keeps him, 14 is 12 and doesn't; (10, 8)
// is 11, (11, 8) 12. A player elsewhere keeps him the same; a game joined done or no portal yet doesn't sweep.
void rim_cases(Arena& arena) {
    constexpr int kCentre = 1000;
    const auto check = [&](int done, int portal, int dx, int dy, int where, bool expected) {
        HoldsCase row{ .done = done, .portal = portal, .tyrael_x = kCentre, .tyrael_y = kCentre, .count = 1 + where };
        const std::uint32_t distant = std::uint32_t(kCentre + 40) << 16;
        row.players[0] = { .x = where ? distant : std::uint32_t(kCentre + dx) << 16, .y = where ? distant : (std::uint32_t(kCentre + dy) << 16) | 0xffffu };
        row.players[1] = { .x = std::uint32_t(kCentre + dx) << 16, .y = (std::uint32_t(kCentre + dy) << 16) | 0x8000u, .where = 1 };
        if (arena.leaves(row) != expected)
            throw std::runtime_error("tyrael holds at " + std::to_string(dx) + ", " + std::to_string(dy) + " (where " + std::to_string(where) + ")");
    };
    for (const int where : { 0, 1 }) {
        check(0, 1, 13, 0, where, false);
        check(0, 1, 0, -13, where, false);
        check(0, 1, 14, 0, where, true);
        check(0, 1, 10, 8, where, false);
        check(0, 1, -11, 8, where, true);
        check(1, 1, 0, 0, where, true);
        check(0, 0, 30, 30, where, false);
    }
    std::printf("OK: a player under 12 by FUN_006416d0 keeps Tyrael, this turn's or elsewhere; 13 subtiles off on one axis is in\n");
}

#include "../tyrael_holds_cases.inc"

// The frozen replay (tyrael_holds.py inc 1500 1): each case as game.exe's FUN_0059df50 answered it.
void frozen_cases(Arena& arena) {
    int differ = 0;
    for (const auto& frozen : kTyraelHoldsCases) {
        HoldsCase row{ .done = frozen.done, .portal = frozen.portal, .tyrael_x = frozen.tyrael_x, .tyrael_y = frozen.tyrael_y, .count = frozen.count };
        for (std::size_t k = 0; k < row.players.size(); ++k)
            row.players[k] = { .x = frozen.players[k].x, .y = frozen.players[k].y, .where = frozen.players[k].where };
        differ += int(arena.leaves(row) != (frozen.leaves != 0));
    }
    if (differ != 0) throw std::runtime_error("tyrael holds: " + std::to_string(differ) + " frozen cases differ from game.exe");
    std::printf("OK: %zu frozen Tyrael hold cases match game.exe\n", std::size(kTyraelHoldsCases));
}

}  // namespace

int main(int argc, char** argv) try {
    const bool oracle = argc == 3 && std::string_view(argv[1]) == "--cases";
    if (argc != 1 && !oracle) {
        std::fputs("usage: test_tyrael_holds [--cases CASES]\n", stderr);
        return 2;
    }
    Arena arena;
    if (oracle) return oracle_cases(arena, argv[2]);
    refused_cases();
    rim_cases(arena);
    frozen_cases(arena);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
