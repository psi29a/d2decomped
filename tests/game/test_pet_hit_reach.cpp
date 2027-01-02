// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A melee pet's blow on a wall map: the REAL Fight::pets_turn at its A1 action frame (a swing at a monster; with
// `--maul` the Grizzly's Maul, pet_cast's blow) or Fight::pet_attack_player (`--player`: its swing at a hostile
// player). game.exe lands a monster's blow, a pet's too, when FUN_00622c40(unit, target, 3) holds: FUN_005a5490's
// FUN_0057ec10 and FUN_0057d4f0 (0x57d584) ask it with `extra` 3 for an attacker of type 1, and the Maul's do 2
// (FUN_0056f1f0, 0x56f44a) runs the same FUN_0057d4f0 (tools/emu/pet_hit_reach.py). Made-up rows: runs without
// the MPQs.
//
// `--pet-hit CASES [--pet-size N] [--player] [--maul]` prints, per case `id px py mx my msize mwalk range nwalls
// [x y word]...` (subtiles: the pet at (px, py), its foe at (mx, my) of SizeX `msize` (a player's 2), the pet's
// MeleeRng `range`, `word` the collision word of a wall subtile; `mwalk` unread), `id struck`: 1 when the blow
// was rolled (player_blow drew on the pet's seed), else 0. The cases are tools/emu/player_reach.py's; diff
// against tools/emu/pet_hit_reach.py's `game` output with the same options.
#include <ai.hpp>
#include <ai/units.hpp>
#include <case_input.hpp>
#include <cof_anim.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <monsters.hpp>
#include <rules.hpp>
#include <skills.hpp>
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

constexpr int kPetRow = 0, kFoeRow = 1, kMaul = 1;
constexpr int kCells = 40;
constexpr std::uint32_t kNow = 1000 * 40;

// How a case is run: the pet's SizeX, and whether its foe is a player or it swings its Maul.
struct Way { int pet_size = 2; bool player = false, maul = false; };

// One case as the oracle's files have it, and game.exe's answer (tools/emu/pet_hit_reach.py, V run).
struct Pin { const char* line; int struck; Way way; };
constexpr Pin kPins[] = {
    { "1 30 30 31 30 2 0 0 0", 1, {} },                               // side by side: struck
    { "2 30 30 40 30 2 0 1 0", 0, {} },                               // 10 off: out of reach in both
    { "3 30 30 23 30 2 0 0 0", 0, {} },                               // 7 off, MeleeRng 0 (a golem): out of reach
    { "4 30 30 23 30 2 0 1 0", 0, {} },                               // 7 off, MeleeRng 1 (a wolf): out of reach too
    { "5 30 30 24 26 3 0 2 0", 1, {} },                               // a big one 6 across and 4 down, MeleeRng 2: in reach (FUN_00641530)
    { "6 30 30 34 30 2 0 1 1 32 30 4", 0, {} },                       // a missile wall (4) on the line: no blow
    { "7 30 30 34 30 2 0 1 1 32 30 1", 1, {} },                       // a walk-only wall (1) isn't in mask 0x804
    { "8 30 30 35 30 2 0 0 0", 1, {} },                               // 5 off, MeleeRng 0: within MeleeRng + 3 + 1
    { "9 30 30 23 30 2 0 2 0", 0, { .maul = true } },                 // the Grizzly's Maul 7 off, MeleeRng 2: out of reach
    { "10 30 30 34 30 2 0 2 1 32 30 4", 0, { .maul = true } },        // its Maul through a missile wall: no blow
    { "11 30 30 23 30 2 0 0 0", 0, { .player = true } },              // a player 7 off: out of reach
    { "12 30 30 34 30 2 0 0 1 32 30 4", 0, { .player = true } },      // a player behind a missile wall: no blow
    { "13 30 30 35 30 2 0 0 0", 0, { .pet_size = 0 } },               // the Raven (SizeX 0) 5 off: out of reach
    { "14 30 30 34 30 2 0 0 0", 1, { .pet_size = 0 } },               // the Raven 4 off: struck
    { "15 30 30 31 30 2 0 2 0", 1, { .maul = true } },                // the Grizzly's Maul side by side, clear line: struck
    { "16 30 30 31 30 2 0 0 0", 1, { .player = true } },              // a player side by side, clear line: struck
};

// The centre of a subtile, in cells.
float centre(int subtile) { return (float(subtile) + 0.5f) / 5.f; }

// A pet on NecroPet's think (its A1 with a made-up timing) and its foe, and the Grizzly's Maul (do 2).
d2d::test::TestData rows() {
    d2d::test::TestData fixture;
    auto& data = fixture.data;
    fixture.mon_level(1, 100, 10, 10, 10);
    for (const auto& [row, name] : { std::pair{ kPetRow, "claygolem" }, std::pair{ kFoeRow, "foe" } }) {
        auto& type = fixture.monster(row, name);
        type.size = 2;
        type.can_walk = true;
        type.velocity = 6;
        type.threat = 10;
        auto& npc = data.mon_npc[std::size_t(row)];
        npc.id = name;
        npc.hc_idx = row == kPetRow ? 0x121 : 0x10;
        npc.size_x = npc.size_y = 2;
        npc.shape = UnitShape::monster(2, false, false, false);
    }
    data.monsters.types[std::size_t(kPetRow)].ai_name = "NecroPet";
    auto& maul = fixture.skill(kMaul, "BearSmite");
    maul.srvdofunc = d2d::rules::ServerDoFunction::kResolveHit;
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
    Fight::Hero struck_player;
    struck_player.id = 7;

    // One case: 1 when the blow was rolled on its foe, 0 when not, -1 (id -1) for a malformed line.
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
        data.monsters.types[std::size_t(kPetRow)].melee_rng = range;
        data.monsters.types[std::size_t(kPetRow)].size = way.pet_size;
        data.monsters.types[std::size_t(kFoeRow)].size = size;
        data.mon_npc[std::size_t(kFoeRow)].size_x = data.mon_npc[std::size_t(kFoeRow)].size_y = size;
        fight.monsters.clear();
        auto& foe = fight.monsters.emplace_back();
        foe.id = 2;
        foe.type = kFoeRow;
        foe.mode = "NU";
        foe.hit_points = foe.stats.hit_points = 1000000;
        foe.killable = true;
        foe.unit.x = centre(foe_x);
        foe.unit.y = centre(foe_y);
        foe.unit.shape = data.mon_npc[std::size_t(kFoeRow)].shape;
        owner.pets.clear();
        auto& pet = owner.pets.emplace_back();
        pet.where = &level;
        auto& monster = pet.monster;
        monster.id = 3;
        monster.type = kPetRow;
        monster.npc = data.mon_npc[std::size_t(kPetRow)];
        monster.hit_points = monster.stats.hit_points = 500;
        monster.seed = d2d::rules::Rng{ 99 };
        monster.unit.x = centre(pet_x);
        monster.unit.y = centre(pet_y);
        monster.unit.shape = data.mon_npc[std::size_t(kPetRow)].shape;
        owner.player.x = monster.unit.x;
        owner.player.y = monster.unit.y;
        const auto before = monster.seed;
        if (way.player) {
            // Its swing at a hostile player (pets_turn's action frame hands it to pet_attack_player).
            struck_player.player.x = centre(foe_x);
            struck_player.player.y = centre(foe_y);
            fight.pet_attack_player(pet, struck_player, kNow);
        } else {
            // A1 with its action frame (10 frames, the action at 5) due now: its swing (FUN_005ddf90 mode 4), or the Maul.
            std::string key = monster.npc.root + "/" + monster.npc.code + "/A1/" + std::string(cof_weapon_class(monster.npc, "A1"));
            for (const auto& component : monster.npc.comp) key += "/" + component;
            data.npc_timings[key] = GameData::AnimTiming{ .speed = 256, .frames = 10, .action = 5, .directions = 8 };
            set_mode(data, monster, "A1", kNow - 40 * 8);
            monster.struck = false;
            monster.mode_until = monster.next_act = kNow + 100000;
            pet.target = 0;
            pet.cast = way.maul ? kMaul : -1;
            fight.pets_turn(kNow, 0.04f, Crowd{}, false);
            if (!monster.struck) { id = -1; return -1; }               // the action frame didn't run
        }
        return monster.seed.low != before.low || monster.seed.high != before.high ? 1 : 0;
    };

    if (argc > 2 && std::string_view(argv[1]) == "--pet-hit") {
        Way way;
        for (int k = 3; k < argc; ++k) {
            const std::string_view option = argv[k];
            if (option == "--player") way.player = true;
            else if (option == "--maul") way.maul = true;
            else if (option == "--pet-size" && k + 1 < argc && std::string_view(argv[k + 1]).size() == 1 && argv[k + 1][0] >= '0' && argv[k + 1][0] <= '3')
                way.pet_size = argv[++k][0] - '0';
            else { std::fprintf(stderr, "pet-hit: unknown option %s\n", argv[k]); return 1; }
        }
        std::ifstream cases(argv[2]);
        if (!cases) { std::fprintf(stderr, "pet-hit: cannot open %s\n", argv[2]); return 1; }
        std::string line;
        while (std::getline(cases, line)) {
            int id = 0;
            const int struck = run_case(line, way, id);
            if (id < 0) continue;
            std::printf("%d %d\n", id, struck);
        }
        return 0;
    }
    if (argc > 1) { std::fprintf(stderr, "usage: test_pet_hit_reach [--pet-hit CASES [--pet-size N] [--player] [--maul]]\n"); return 1; }
    for (const auto& pin : kPins) {
        int id = 0;
        const int struck = run_case(pin.line, pin.way, id);
        if (struck != pin.struck) {
            std::fprintf(stderr, "pin %d: struck %d (game.exe %d)\n", id, struck, pin.struck);
            return 1;
        }
    }
    std::puts("OK: a pet's blow lands where game.exe's does (FUN_00622c40, extra 3)");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_pet_hit_reach: %s\n", error.what());
    return 1;
}
