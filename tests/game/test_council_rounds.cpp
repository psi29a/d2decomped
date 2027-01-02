// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The Council's drops (record 0x13's death slot FUN_005bbc00): the first death's round drops a Khalim's Flail for each
// player in the game on an Act 3 level who needs one (no flail, no Will, word 0x12 bit 0 clear) and closes only if a drop
// landed; the next death's round drops a Horadric Cube for each player on an Act 3 level without one, once. Players are
// counted by their own level (the walk's callback LAB_005bb7b0, pushed at 0x5bbc5c, asks its act), wherever they
// stand, and is taken again at each death until both rounds are done, so a hero in the Act 3 town is counted and one in
// the Act 2 town is not.
//   test_council_rounds EXPECT.txt
// reads tools/emu/council_rounds.expect: the lines `K S LEVEL OPEN D1 D2 D3` that game.exe's own code gave under the
// emulator (the record from the game's factory FUN_00545d80, its first join FUN_00546270 and, for a closed record,
// the closer FUN_00544410; the constructor FUN_005bbeb0, the maker's FUN_005bb550 call and the FUN_005436b0 attach;
// the carry test FUN_00558110 over a real inventory; then FUN_00543a30 for each leader's death; the oracle's script
// is not in this tree, see the pull request). K and S are
// the killer's and a second player's state (needs, flail, will, khalim, box, flail+box, needs>box, cursor-flail; S "-" none), LEVEL the second
// player's level, OPEN the record's open flag, Dn CODE:COPIES:FC the n-th leader's death (the drop code and how many
// dropped, then the flail round and cube round flags afterwards). For each row it makes the same players on a World
// and kills the three leaders through the world's own kill hook (act3_kill), and compares the drops lying on the
// ground after each death and the two flags. Lines that start with `noland` (`noland K S D1 D2 D3`, the killer
// in Travincal, S "None" for no second player) are the game's own "no drop landed" path (its drop call answered 0):
// the flail round stays open and the same code is asked again; there the ground is blocked so no drop lands, only
// the two flags are compared (the copies are the game's asked drops, not what lay on the ground). Without D2_MPQ_DIR and D2_PATCH_INSTALLER it prints SKIP (exit
// D2D_TEST_SKIPPED); with D2_REQUIRE_DATA=1 the same case fails.
#include <act3/blackened_temple.hpp>
#include <act3/khalim.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <install.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <quest.hpp>
#include <rules.hpp>
#include <world.hpp>

#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <fstream>
#include <sstream>
#include <string>
#include <utility>
#include <vector>

using namespace d2d::game;
namespace fs = std::filesystem;
using Khalim = d2d::rules::KhalimQuest;
using Temple = d2d::rules::BlackenedTempleQuest;

namespace {

int skip(const char* why) {
    const char* require = std::getenv("D2_REQUIRE_DATA");
    if (require && *require && *require != '0') { std::fprintf(stderr, "FAIL (D2_REQUIRE_DATA set): %s\n", why); return 1; }
    std::printf("SKIP: %s\n", why);
    return D2D_TEST_SKIPPED;
}

struct Death { std::string code; int copies = 0; bool flail = false, cube = false; };
struct Row { std::string k, s; int level = 0, open = 1; bool noland = false; Death death[3]; };

bool parse_death(const std::string& word, Death& out) {
    const auto first = word.find(':'), second = word.find(':', first + 1);
    if (first == std::string::npos || second == std::string::npos || word.size() != second + 3) return false;
    out.code = word.substr(0, first);
    out.copies = std::atoi(word.c_str() + first + 1);
    out.flail = word[second + 1] == '1';
    out.cube = word[second + 2] == '1';
    return true;
}

// A state's items and quest bit (the oracle's states); "needs>box" takes a Cube between the first and second death.
void add_item(Character& hero, const char* code) { d2d::d2s::Item item; item.code = code; hero.items.push_back(std::move(item)); }

void give(Character& hero, const std::string& state) {
    const auto add = [&](const char* code) { add_item(hero, code); };
    if (state == "flail" || state == "flail+box") add(Khalim::kFlailCode);   // "cursor-flail" is the Flail in hand: set as `held` by the caller
    if (state == "will") add(Khalim::kWillCode);
    if (state == "box" || state == "flail+box") add(Temple::kCube);
    if (state == "khalim") d2d::rules::quest::set(hero.header.quests[0], Khalim::kQuest, 0);
}

}  // namespace

int main(int argc, char** argv) try {
    if (argc < 2) { std::fprintf(stderr, "usage: test_council_rounds EXPECT.txt\n"); return 1; }
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!d2d::install::find_file(data_dir, "d2data.mpq")) return skip(("no d2data.mpq in " + data_dir.string()).c_str());
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    std::vector<Row> rows;
    {
        std::ifstream file(argv[1]);
        for (std::string line; std::getline(file, line);) {
            std::istringstream words(line);
            Row row;
            std::string death1, death2, death3;
            std::string first;
            const bool noland = line.rfind("noland ", 0) == 0;
            if (noland) { words >> first; row.noland = true; row.level = d2d::rules::level_ids::kTravincal; }
            const bool head = noland ? bool(words >> row.k >> row.s) : bool(words >> row.k >> row.s >> row.level >> row.open);
            if (row.s == "None") row.s = "-";
            if (!head || !(words >> death1 >> death2 >> death3) || !parse_death(death1, row.death[0]) || !parse_death(death2, row.death[1]) || !parse_death(death3, row.death[2])) {
                std::fprintf(stderr, "test_council_rounds: malformed expect line: %s\n", line.c_str());
                return 1;
            }
            rows.push_back(std::move(row));
        }
    }
    if (rows.empty()) { std::fprintf(stderr, "test_council_rounds: no expect lines in %s\n", argv[1]); return 1; }
    auto data = load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (!data || !data->patched) return skip("needs the 1.14d data (D2_PATCH_INSTALLER)");

    int mismatches = 0;
    for (const Row& row : rows) {
        const auto hero = [&](const std::string& name, const std::string& state) {
            d2d::rules::Rng rng(7);
            constexpr int kSorceress = 1;
            auto made = new_character(*data, kSorceress, name, false, true, rng);
            Character character;
            character.character_class = kSorceress;
            character.name = name;
            character.header = std::move(made.header);
            character.header.difficulty = {};
            character.header.difficulty[0] = 0x80 | 2;                  // Normal, active, in Act 3
            character.stats = made.stats;
            character.items.clear();
            character.panel = panel_stats(*data, character.header, character.items, character.stats);
            give(character, state);
            return character;
        };
        Level travincal{}, other{};
        travincal.id = d2d::rules::level_ids::kTravincal;
        other.id = row.level;
        for (Level* level : { &travincal, &other }) level->ds1 = d2d::ds1::Map(40, 40, 1, 1);
        // noland: the kill is off every room (flags 0x27 on the start), so drop_place finds nothing and Loot::put returns false
        if (row.noland) travincal.walk.assign(std::size_t(40 * 5) * std::size_t(40 * 5), 0);
        const float spot = row.noland ? 900.f : 5.f;
        const auto in_hand = [&](World::Player& player, const std::string& state) {
            if (state != "cursor-flail") return;
            d2d::d2s::Item flail;
            flail.code = Khalim::kFlailCode;
            player.held = std::move(flail);
        };
        World world(&*data, -1, -1);
        world.enter(hero("Killer", row.k));
        in_hand(*world.actor, row.k);
        world.level = &travincal;
        world.fight.enter(&travincal);
        World::Player* second = nullptr;
        if (row.s != "-") {
            second = &world.join(hero("Second", row.s), true);
            in_hand(*second, row.s);
            world.split_levels = true;
            world.actor->on_level = &travincal;
            second->on_level = row.level == d2d::rules::level_ids::kTravincal ? &travincal : &other;
        }
        world.temple.open = row.open != 0;
        static constexpr int kSupers[3] = { 26, 27, 29 };
        for (int death = 0; death < 3; ++death) {
            world.loot.ground.clear();
            if (death == 1) {
                if (row.k == "needs>box") add_item(world.actor->character, Temple::kCube);
                if (row.s == "needs>box") add_item(second->character, Temple::kCube);
            }
            Fight::Kill kill{ .type = death == 1 ? 346 : 345, .x = spot, .y = spot, .level = d2d::rules::level_ids::kTravincal, .super = kSupers[death], .id = 40 + death, .killer = world.actor->id };
            world.act3_kill(kill, 1000u + unsigned(death));
            const auto count = [&](const char* code) { return int(std::ranges::count_if(world.loot.ground, [&](const auto& ground) { return ground.item.code == code; })); };
            const int flails = count(Khalim::kFlailCode), cubes = count(Temple::kCube);
            const std::string code = flails ? Khalim::kFlailCode : cubes ? Temple::kCube : "-";
            const int copies = flails + cubes;
            const Death& want = row.death[death];
            const bool ok = (row.noland ? copies == 0 : code == want.code && copies == want.copies) && world.temple.flail_dropped == want.flail && world.temple.cube_dropped == want.cube;
            if (!ok) {
                ++mismatches;
                std::printf("DIFF K=%s S=%s@%d open%d death %d: game %s x%d (%d%d), d2d %s x%d (%d%d)\n", row.k.c_str(), row.s.c_str(), row.level, row.open, death + 1,
                            want.code.c_str(), want.copies, int(want.flail), int(want.cube), code.c_str(), copies, int(world.temple.flail_dropped), int(world.temple.cube_dropped));
            }
        }
    }
    std::printf("rows %zu, mismatches %d\n", rows.size(), mismatches);
    return mismatches ? 1 : 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_council_rounds: %s\n", error.what());
    return 1;
}
