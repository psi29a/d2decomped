// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Is a pet's foe in melee, as its think reads it? The REAL Fight::pets_turn on a wall map runs the Raven's think
// (pet_think_turn: a foe in melee a swing, A1, else a walk at it) or, with `--necro`, NecroPet's (necropet_turn: in
// melee a swing or a stand of 10, else a walk at it). game.exe's thinks read FUN_00622c40(pet, foe, 0), which
// FUN_005dd7f0 hands out at 0x5ddc0f with the pet as the searcher: the Raven's from ctrl +0x18 (the pre-think
// FUN_005b1650 case 2 calls it at 0x5b16b9; read at 0x5ecd4e), NecroPet's through FUN_005dde50 at 0x5e495d
// (tools/emu/pet_think_melee.py).
// Made-up rows: runs without the MPQs.
//
// `--think-melee CASES [--necro] [--pet-size N] [--player] [--tentacle]` prints, per case `id px py mx my msize mwalk
// range nwalls [x y word]...` (subtiles: the pet at (px, py), its foe at (mx, my) of SizeX `msize` (a player's 2),
// the pet's MeleeRng `range`, `word` the collision word of a wall subtile; `mwalk` unread), `id melee`: 1 when the
// think acted on a foe in melee, 0 when it walked at it; with `--necro` 2 when the pet has no clear line to it
// (rules::pet_line_clear, FUN_005dc640: the think drops the foe before it asks) and its turn left that foe alone,
// 3 when it swung at it or chased it all the same. `--player` makes the foe a player its
// owner is hostile to, `--tentacle` a Tentacle Head (BaseId 0x105). The cases are tools/emu/player_reach.py's; diff
// against tools/emu/pet_think_melee.py's `game` output with the same options.
#include <ai.hpp>
#include <ai/units.hpp>
#include <case_input.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <merc.hpp>
#include <monsters.hpp>
#include <pets.hpp>
#include <rules.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <fstream>
#include <sstream>
#include <string>
#include <string_view>
#include <utility>

using namespace d2d::game;

namespace {

constexpr int kPetRow = 0, kFoeRow = 1, kTentacleBase = 0x105;
constexpr int kCells = 40;
constexpr std::uint32_t kNow = 1000 * 40;

// How a case is run: the pet's think and SizeX, and its foe.
struct Way { int pet_size = 0; bool necro = false, player = false, tentacle = false; };

// One case as the oracle's files have it, and game.exe's answer (tools/emu/pet_think_melee.py, V run).
struct Pin { const char* line; int melee; Way way; };
constexpr Pin kPins[] = {
    { "1 30 30 31 30 2 0 0 0", 1, {} },                                   // the Raven side by side: in melee
    { "2 30 30 38 30 2 0 0 0", 0, {} },                                   // 8 off: a walk at it
    { "3 30 30 31 30 2 0 0 0", 1, { .pet_size = 2, .necro = true } },     // NecroPet side by side: in melee
    { "4 30 30 38 30 2 0 0 0", 0, { .pet_size = 2, .necro = true } },     // NecroPet 8 off: a walk at it
    { "5 30 30 31 30 2 0 0 0", 1, { .player = true } },                   // a hostile player side by side: in melee
    { "6 30 30 31 30 2 0 0 0", 1, { .tentacle = true } },                 // a Tentacle Head side by side: in melee
    { "9 29 27 33 26 1 0 3 1 31 27 1", 1, {} },                           // a walk-only wall (1) isn't in mask 0x804
    { "7 29 27 33 26 1 0 3 1 31 27 4", 0, {} },                           // a missile wall (4) on the line: a walk at it
    { "8 35 28 36 30 1 0 3 1 36 29 2052", 0, {} },                        // a wall (0x804) beside it, on the Raven's line
    { "10 29 38 32 36 2 0 2 1 31 38 4", 0, { .pet_size = 2, .necro = true } },   // NecroPet: clear by a side line, not in melee
    { "11 30 28 30 32 2 0 3 2 30 29 4 43 43 4", 0, { .player = true } },  // a player behind a missile wall
    { "12 30 30 23 24 3 0 3 0", 1, { .tentacle = true } },                // a Tentacle Head 7 and 6 off: under MeleeRng + 8
    { "13 30 30 24 30 2 0 0 1 27 30 4", 1, { .tentacle = true } },        // one behind a wall: no line asked
    { "14 30 30 34 30 2 0 0 0", 0, { .pet_size = 2, .necro = true } },    // NecroPet 4 off, MeleeRng 0: out of reach
    { "22 29 31 35 31 2 0 0 1 31 31 2048", 2, { .pet_size = 2, .necro = true } },   // no clear line: NecroPet leaves it
    { "15 30 30 25 29 3 0 3 0", 1, {} },                                  // the Raven at MeleeRng + 1 exactly: in melee
    { "16 30 30 25 27 3 0 3 0", 1, { .pet_size = 2, .necro = true } },    // NecroPet at the edge: in melee
    { "17 30 30 26 28 1 0 3 0", 1, { .player = true } },                  // a player at the edge: in melee
};

// The centre of a subtile, in cells.
float centre(int subtile) { return (float(subtile) + 0.5f) / 5.f; }

// A pet on the Raven's think (aip4 and aip5 100: it always goes for the driver's target) and its foe.
d2d::test::TestData rows() {
    d2d::test::TestData fixture;
    auto& data = fixture.data;
    fixture.mon_level(1, 100, 10, 10, 10);
    for (const auto& [row, name] : { std::pair{ kPetRow, "druidhawk" }, std::pair{ kFoeRow, "foe" } }) {
        auto& type = fixture.monster(row, name);
        type.size = 2;
        type.can_walk = true;
        type.velocity = 6;
        type.run = 6;
        type.threat = 10;
        auto& npc = data.mon_npc[std::size_t(row)];
        npc.id = name;
        npc.hc_idx = row == kPetRow ? 0x1a3 : 0x10;
        npc.size_x = npc.size_y = 2;
        npc.shape = UnitShape::monster(2, false, false, false);
    }
    auto& pet = data.monsters.types[std::size_t(kPetRow)];
    for (auto& per_difficulty : pet.diff) {
        per_difficulty.aidel = 5;
        per_difficulty.aip[3] = per_difficulty.aip[4] = 100;
    }
    return fixture;
}

}  // namespace

int main(int argc, char** argv) try {
    d2d::test::TestData fixture = rows();
    auto& data = fixture.data;
    Level level;
    level.id = 2;
    level.ds1 = d2d::ds1::Map(kCells, kCells, 1, 1);
    level.walk.assign(std::size_t(kCells * 5 * kCells * 5), 0);
    level.rooms.push_back({ .x = 0, .y = 0, .width = kCells, .height = kCells });
    const int width = kCells * 5;
    World world(&data, -1, -1);
    world.level = &level;
    world.fight.mon_level = &level;
    auto& owner = *world.actor;
    auto& fight = world.fight;
    Fight::Hero foe_player;
    foe_player.id = 7;
    fight.players_hostile = [](const Fight::Hero&, const Fight::Hero&) { return true; };

    // One case: 1 in melee, 0 not, 2 (NecroPet's) no clear line and the foe left alone, 3 no clear line but it went for
    // the foe; -1 (id -1) for a malformed line or an act that tells neither.
    const auto run_case = [&](const std::string& line, const Way& way, int& id) -> int {
        std::istringstream fields(line);
        int pet_x = 0, pet_y = 0, foe_x = 0, foe_y = 0, size = 0, walk = 0, range = 0, walls = 0;
        using d2d::test::read_in;
        if (!read_in(fields, id, 0, 1 << 30) || !read_in(fields, pet_x, 0, 63) || !read_in(fields, pet_y, 0, 63)
            || !read_in(fields, foe_x, 0, 63) || !read_in(fields, foe_y, 0, 63) || !read_in(fields, size, 1, 3)
            || !read_in(fields, walk, 0, 1 << 30) || !read_in(fields, range, 0, 8) || !read_in(fields, walls, 0, 4096)) {
            id = -1;
            return -1;
        }
        for (int y = 0; y < 64; ++y)
            for (int x = 0; x < 64; ++x) level.walk[std::size_t(y) * std::size_t(width) + std::size_t(x)] = 0;
        // Bounded so a malformed line can't run the loop away or write off the 64 x 64 corner the cases use.
        for (int k = 0; k < walls; ++k) {
            int x = 0, y = 0, word = 0;
            if (!read_in(fields, x, 0, 63) || !read_in(fields, y, 0, 63) || !read_in(fields, word, 0, 65535)) { id = -1; return -1; }
            level.walk[std::size_t(y) * std::size_t(width) + std::size_t(x)] = std::uint16_t(word);
        }
        auto& pet_type = data.monsters.types[std::size_t(kPetRow)];
        pet_type.ai_name = way.necro ? "NecroPet" : "Raven";
        pet_type.melee_rng = range;
        pet_type.size = way.pet_size;
        auto& foe_type = data.monsters.types[std::size_t(kFoeRow)];
        foe_type.size = size;
        foe_type.base = way.tentacle ? kTentacleBase : kFoeRow;
        data.mon_npc[std::size_t(kFoeRow)].size_x = data.mon_npc[std::size_t(kFoeRow)].size_y = size;
        fight.monsters.clear();
        fight.heroes = { &owner };
        if (way.player) {
            foe_player.player.x = centre(foe_x);
            foe_player.player.y = centre(foe_y);
            fight.heroes.push_back(&foe_player);
        } else {
            auto& foe = fight.monsters.emplace_back();
            foe.id = 2;
            foe.type = kFoeRow;
            foe.mode = "NU";
            foe.hit_points = foe.stats.hit_points = 1000000;
            foe.killable = true;
            foe.unit.x = centre(foe_x);
            foe.unit.y = centre(foe_y);
            foe.unit.shape = data.mon_npc[std::size_t(kFoeRow)].shape;
        }
        owner.pets.clear();
        auto& pet = owner.pets.emplace_back();
        pet.where = &level;
        pet.ctrl = { 3, 0, 0 };                                            // the Raven's hits left, none spent this frame
        auto& monster = pet.monster;
        monster.id = 3;
        monster.type = kPetRow;
        monster.npc = data.mon_npc[std::size_t(kPetRow)];
        monster.hit_points = monster.stats.hit_points = 500;
        monster.seed = d2d::rules::Rng{ 99 };
        monster.unit.x = centre(pet_x);
        monster.unit.y = centre(pet_y);
        monster.unit.shape = data.mon_npc[std::size_t(kPetRow)].shape;
        set_mode(data, monster, "NU", 0);
        monster.next_act = 0;
        owner.player.x = monster.unit.x;                                   // beside its owner, who walks (no follow)
        owner.player.y = monster.unit.y;
        owner.owner_mode = d2d::rules::kPlayerWalk;
        const auto wall = [&](int at_x, int at_y) { return level.blocked(centre(at_x), centre(at_y), 0x805); };
        const bool clear = !way.necro || d2d::rules::pet_line_clear(pet_x, pet_y, std::max(way.pet_size, 1), foe_x, foe_y, wall);
        fight.pets_turn(kNow, 0.04f, Crowd{}, false);
        if (!clear) {
            // NecroPet drops a foe it has no clear line to (FUN_005dc640): it neither swings at it nor chases it (3 if
            // it does: no answer game.exe gives).
            const bool at_foe = way.player ? pet.target_hero == foe_player.id : pet.target == 0;
            return (monster.mode == "A1" || pet.chase) && at_foe ? 3 : 2;
        }
        if (!way.necro) {
            // With aip4 / aip5 100 the Raven always goes for the driver's target: in melee a swing, which spends a hit
            // (+0x14) whether or not its A1 starts; else a walk at it (set out or not), which spends none.
            if (pet.ctrl[0] == 2) return 1;
            if (pet.ctrl[0] == 3) return 0;
        } else {
            if (monster.mode == "A1") return 1;
            if (monster.mode == "WL" || monster.mode == "RN") return 0;
            if (monster.mode == "NU") return monster.force_sight ? 0 : 1;   // a stand of 10, or the foe out of reach
        }
        id = -1;
        return -1;
    };

    if (argc > 2 && std::string_view(argv[1]) == "--think-melee") {
        Way way;
        for (int k = 3; k < argc; ++k) {
            const std::string_view option = argv[k];
            if (option == "--necro") way.necro = true;
            else if (option == "--player") way.player = true;
            else if (option == "--tentacle") way.tentacle = true;
            else if (option == "--pet-size" && k + 1 < argc && std::string_view(argv[k + 1]).size() == 1 && argv[k + 1][0] >= '0' && argv[k + 1][0] <= '3')
                way.pet_size = argv[++k][0] - '0';
            else { std::fprintf(stderr, "think-melee: unknown option %s\n", argv[k]); return 1; }
        }
        std::ifstream cases(argv[2]);
        if (!cases) { std::fprintf(stderr, "think-melee: cannot open %s\n", argv[2]); return 1; }
        std::string line;
        while (std::getline(cases, line)) {
            int id = 0;
            const int melee = run_case(line, way, id);
            if (id < 0) { std::fprintf(stderr, "think-melee: no answer for %s\n", line.c_str()); continue; }
            std::printf("%d %d\n", id, melee);
        }
        return 0;
    }
    if (argc > 1) { std::fprintf(stderr, "usage: test_pet_think_melee [--think-melee CASES [--necro] [--pet-size N] [--player] [--tentacle]]\n"); return 1; }
    for (const auto& pin : kPins) {
        int id = 0;
        const int melee = run_case(pin.line, pin.way, id);
        if (melee != pin.melee) {
            std::fprintf(stderr, "pin %d: melee %d (game.exe %d)\n", id, melee, pin.melee);
            return 1;
        }
    }
    // A chase at a foe behind a wall goes somewhere: its walk doesn't end where the think calls the foe out of melee
    // (think_melee in Fight::pet_walking too), so the pet moves within a few frames instead of setting off and stopping
    // on the spot each frame. The Raven's row at SizeX 2 and NecroPet, MeleeRng 1 / 2, a missile wall on the line.
    for (const auto& [line, way] : { std::pair{ "20 30 30 34 30 2 0 1 1 32 30 4", Way{ .pet_size = 2 } },
                                     std::pair{ "21 29 38 32 36 2 0 2 1 31 38 4", Way{ .pet_size = 2, .necro = true } } }) {
        int id = 0;
        if (run_case(line, way, id) != 0) { std::fprintf(stderr, "chase %d: not a walk at the foe\n", id); return 1; }
        const auto& walker = owner.pets.front().monster.unit;
        const float from_x = walker.x, from_y = walker.y;
        bool moved = false;
        for (std::uint32_t frame = 1; frame <= 25 && !moved; ++frame) {
            fight.pets_turn(kNow + frame * 40, 0.04f, Crowd{}, false);
            moved = walker.x != from_x || walker.y != from_y;
        }
        if (!moved) { std::fprintf(stderr, "chase %d: the pet never moved in 25 frames\n", id); return 1; }
    }
    std::puts("OK: a pet's think reads its foe in melee as game.exe's does (FUN_00622c40, extra 0)");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_pet_think_melee: %s\n", error.what());
    return 1;
}
