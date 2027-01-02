// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Where does a pet's walk at its foe end? The REAL Fight::pets_turn on an open map: the pet's think (the Raven's
// pet_think_turn, or with `--necro` NecroPet's necropet_turn) sets off at a foe 8 subtiles off, the foe is put at
// the case's spot, and the next frame the walk goes on or ends there (Fight::pet_walking). game.exe's pet walks
// take the path stop distance 0 (FUN_005deb60 -> FUN_00649070(path, 1)) and end when FUN_006503f0 finds the
// target within it by FUN_00641530 (tools/emu/pet_walk_end.py).
// Made-up rows: runs without the MPQs.
//
// `--walk-end CASES [--necro] [--pet-size N] [--player] [--tentacle]` prints, per case `id px py mx my msize mwalk
// range nwalls [x y word]...` (subtiles: the pet at (px, py), its foe at (mx, my) of SizeX `msize` (a player's 2),
// the pet's MeleeRng `range`, `word` the collision word of a wall subtile, laid once the walk is under way; `mwalk`
// unread), `id 1` when the walk at the foe went on this frame, `id 0` when it ended there. `--player` makes the
// foe a player its owner is hostile to, `--tentacle` a Tentacle Head (BaseId 0x105). The cases are
// tools/emu/pet_walk_end.py's `gen`; diff against its `game` output with the same options.
#include <ai.hpp>
#include <ai/units.hpp>
#include <case_input.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <merc.hpp>
#include <monsters.hpp>
#include <rules.hpp>
#include <test_data.hpp>
#include <world.hpp>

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
constexpr int kCells = 40, kStartOff = 8;
constexpr std::uint32_t kNow = 1000 * 40, kFrameMs = 40;

// How a case is run: the pet's think and SizeX, and its foe.
struct Way { int pet_size = 0; bool necro = false, player = false, tentacle = false; };

// One case as the oracle's files have it, and game.exe's answer (tools/emu/pet_walk_end.py, V run).
struct Pin { const char* line; int goes_on; Way way; };
constexpr Pin kPins[] = {
    { "1 30 30 31 30 2 0 0 0", 0, {} },                                   // the Raven at its foe: over
    { "2 30 30 38 30 2 0 3 0", 1, {} },                                   // 8 off: on
    { "3 30 30 32 30 2 0 0 0", 0, { .pet_size = 2, .necro = true } },     // NecroPet at its foe: over
    { "4 30 30 38 30 2 0 2 0", 1, { .pet_size = 2, .necro = true } },     // NecroPet 8 off: on
    { "5 30 30 31 30 2 0 0 0", 0, { .player = true } },                   // a hostile player beside it: over
    { "6 30 30 31 30 2 0 0 0", 0, { .tentacle = true } },                 // a Tentacle Head beside it: over
    { "7 30 30 33 30 2 0 3 1 31 30 4", 1, {} },                           // a missile wall on the line, 1 off: on
    { "8 30 30 33 30 2 0 3 0", 1, {} },                                   // the Raven 1 off, MeleeRng 3 (its think's melee): on
    { "9 30 30 32 30 2 0 3 0", 0, {} },                                   // the Raven at 0 exactly: over
    { "10 30 30 34 30 2 0 2 0", 1, { .pet_size = 2, .necro = true } },    // NecroPet 2 off, MeleeRng 2: on
    { "11 30 30 33 31 2 0 2 0", 1, { .pet_size = 2, .necro = true } },    // NecroPet 1 off: on
    { "12 30 30 33 30 2 0 2 0", 1, { .player = true } },                  // a player 1 off, MeleeRng 2: on
    { "13 30 30 35 30 2 0 0 0", 1, { .tentacle = true } },                // a Tentacle Head 5 off (under MeleeRng + 8): on
    { "14 30 30 32 31 2 0 2 0", 0, { .pet_size = 2, .necro = true } },    // NecroPet at 0 exactly: over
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

    // One case: 1 the walk at the foe went on, 0 it ended; -1 (id -1) for a malformed line or a pet that didn't set
    // off at the foe.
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
        auto& pet_type = data.monsters.types[std::size_t(kPetRow)];
        pet_type.ai_name = way.necro ? "NecroPet" : "Raven";
        pet_type.melee_rng = range;
        pet_type.size = way.pet_size;
        auto& foe_type = data.monsters.types[std::size_t(kFoeRow)];
        foe_type.size = size;
        foe_type.base = way.tentacle ? kTentacleBase : kFoeRow;
        data.mon_npc[std::size_t(kFoeRow)].size_x = data.mon_npc[std::size_t(kFoeRow)].size_y = size;
        // The walk first heads for a foe 8 subtiles off, away from the case's spot, over open ground.
        const int start_x = foe_x > pet_x ? pet_x - kStartOff : pet_x + kStartOff;
        fight.monsters.clear();
        fight.heroes = { &owner };
        UnitState* foe_unit = nullptr;
        if (way.player) {
            fight.heroes.push_back(&foe_player);
            foe_unit = &foe_player.player;
        } else {
            auto& foe = fight.monsters.emplace_back();
            foe.id = 2;
            foe.type = kFoeRow;
            foe.mode = "NU";
            foe.hit_points = foe.stats.hit_points = 1000000;
            foe.killable = true;
            foe.unit.shape = UnitShape::monster(size, false, false, false);
            foe_unit = &foe.unit;
        }
        foe_unit->x = centre(start_x);
        foe_unit->y = centre(pet_y);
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
        monster.unit.shape = UnitShape::monster(way.pet_size, false, false, false).owned();   // MonStats2 SizeX
        set_mode(data, monster, "NU", 0);
        monster.next_act = 0;
        owner.player.x = monster.unit.x;                                   // beside its owner, who walks (no follow)
        owner.player.y = monster.unit.y;
        owner.owner_mode = d2d::rules::kPlayerWalk;
        fight.pets_turn(kNow, 0.04f, Crowd{}, false);
        if (!pet.chase || !monster.unit.walking) {
            id = -1;
            return -1;
        }
        // Under way: the foe is at the case's spot, where the path was last worked out to (SP2, as the oracle's), and
        // the walls are laid.
        foe_unit->x = centre(foe_x);
        foe_unit->y = centre(foe_y);
        monster.unit.goal_x = foe_unit->x;
        monster.unit.goal_y = foe_unit->y;
        // Bounded so a malformed line can't run the loop away or write off the 64 x 64 corner the cases use.
        for (int k = 0; k < walls; ++k) {
            int x = 0, y = 0, word = 0;
            if (!read_in(fields, x, 0, 63) || !read_in(fields, y, 0, 63) || !read_in(fields, word, 0, 65535)) { id = -1; return -1; }
            level.walk[std::size_t(y) * std::size_t(width) + std::size_t(x)] = std::uint16_t(word);
        }
        const float from_x = monster.unit.x, from_y = monster.unit.y;
        fight.pets_turn(kNow + kFrameMs, 0.04f, Crowd{}, false);
        const bool moved = monster.unit.x != from_x || monster.unit.y != from_y;
        if (moved && pet.chase && monster.unit.walking) return 1;
        if (!moved) return 0;                  // over where it stood: its think then swung, stood or set off again
        id = -1;
        return -1;
    };

    if (argc > 2 && std::string_view(argv[1]) == "--walk-end") {
        Way way;
        for (int k = 3; k < argc; ++k) {
            const std::string_view option = argv[k];
            if (option == "--necro") way.necro = true;
            else if (option == "--player") way.player = true;
            else if (option == "--tentacle") way.tentacle = true;
            else if (option == "--pet-size" && k + 1 < argc && std::string_view(argv[k + 1]).size() == 1 && argv[k + 1][0] >= '0' && argv[k + 1][0] <= '3')
                way.pet_size = argv[++k][0] - '0';
            else { std::fprintf(stderr, "walk-end: unknown option %s\n", argv[k]); return 1; }
        }
        std::ifstream cases(argv[2]);
        if (!cases) { std::fprintf(stderr, "walk-end: cannot open %s\n", argv[2]); return 1; }
        std::string line;
        while (std::getline(cases, line)) {
            int id = 0;
            const int goes_on = run_case(line, way, id);
            if (id < 0) { std::fprintf(stderr, "walk-end: no answer for %s\n", line.c_str()); continue; }
            std::printf("%d %d\n", id, goes_on);
        }
        return 0;
    }
    if (argc > 1) { std::fprintf(stderr, "usage: test_pet_walk_end [--walk-end CASES [--necro] [--pet-size N] [--player] [--tentacle]]\n"); return 1; }
    for (const auto& pin : kPins) {
        int id = 0;
        const int goes_on = run_case(pin.line, pin.way, id);
        if (goes_on != pin.goes_on) {
            std::fprintf(stderr, "pin %d: goes on %d (game.exe %d)\n", id, goes_on, pin.goes_on);
            return 1;
        }
    }
    std::puts("OK: a pet's walk at its foe ends where game.exe's FUN_006503f0 ends it");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_pet_walk_end: %s\n", error.what());
    return 1;
}
