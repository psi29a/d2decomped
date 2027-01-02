// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A melee mercenary's blow on a wall map, through the REAL Fight::merc_turn at its A1 action frame. game.exe
// lands a monster's blow (the hireling's too) when FUN_00622c40(unit, target, 3) holds: FUN_005a5490's
// FUN_0057ec10 and FUN_0057d4f0 (0x57d584) ask it with `extra` 3 for an attacker of type 1
// (tools/emu/merc_hit_reach.py). Made-up rows: runs without the MPQs.
//
// `--merc-hit CASES` prints, per case `id px py mx my msize mwalk range nwalls [x y word]...` (subtiles: the
// mercenary at (px, py), a monster of SizeX `msize` at (mx, my), the mercenary's MeleeRng `range`, `word` the
// collision word of a wall subtile; `mwalk` unread), `id struck`: 1 when the action frame struck the monster
// (merc_strike rolled its blow on the mercenary's seed), else 0. The cases are tools/emu/player_reach.py's;
// diff against tools/emu/merc_hit_reach.py's `game` output.
#include <ai/units.hpp>
#include <case_input.hpp>
#include <character.hpp>
#include <cues.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <loot.hpp>
#include <monsters.hpp>
#include <npc.hpp>
#include <outdoor.hpp>
#include <rules.hpp>
#include <test_data.hpp>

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

constexpr int kMercRow = 10, kFoeRow = 11;
constexpr int kCells = 40;

// One case as the oracle's files have it, and game.exe's answer (tools/emu/merc_hit_reach.py, V run).
struct Pin { const char* line; int struck; };
constexpr Pin kPins[] = {
    { "1 30 30 31 30 2 0 0 0", 1 },                                   // side by side: struck
    { "2 30 30 40 30 2 0 2 0", 0 },                                   // 10 off: out of reach in both
    { "3 30 30 33 30 2 0 0 0", 1 },                                   // 3 off, MeleeRng 0: struck
    { "4 30 30 23 30 2 0 0 0", 0 },                                   // 7 off, MeleeRng 0 (act5hire): out of reach
    { "5 30 30 23 30 2 0 2 0", 0 },                                   // 7 off, MeleeRng 2 (act2hire): out of reach too
    { "6 30 30 24 26 3 0 2 0", 1 },                                   // a big one 6 across and 4 down: in reach (FUN_00641530)
    { "7 30 30 34 30 2 0 2 1 32 30 4", 0 },                           // a missile wall (4) on the line: no blow
    { "8 30 30 34 30 2 0 2 1 32 30 1", 1 },                           // a walk-only wall (1) isn't in mask 0x804
    { "9 30 30 35 30 2 0 0 0", 1 },                                   // 5 off, MeleeRng 0: within MeleeRng + 3 + 1
};

// The centre of a subtile, in cells.
float centre(int subtile) { return (float(subtile) + 0.5f) / 5.f; }

// An Act 2 hireling's row (SizeX 2, as every hireling's) and a plain foe's.
d2d::test::TestData rows() {
    d2d::test::TestData fixture;
    auto& data = fixture.data;
    fixture.mon_level(1, 100, 10, 10, 10);
    d2d::rules::Hireling hireling;
    hireling.version = 100;
    hireling.level = 1;
    hireling.default_chance = 100;
    data.rules.hirelings.push_back(std::move(hireling));
    for (const auto& [row, name] : { std::pair{ kMercRow, "act2hire" }, std::pair{ kFoeRow, "foe" } }) {
        auto& type = fixture.monster(row, name);
        type.size = 2;
        type.can_walk = true;
        type.velocity = 6;
        type.threat = 10;
        auto& npc = data.mon_npc[std::size_t(row)];
        npc.id = name;
        npc.hc_idx = row == kMercRow ? 0x152 : row;
        npc.size_x = npc.size_y = 2;
        npc.shape = UnitShape::monster(2, false, false, false);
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
    level.rooms.push_back(d2d::drlg::Outdoor::RoomSeed{ .x = 0, .y = 0, .width = kCells, .height = kCells });
    const Level* level_ptr = &level;
    const int width = kCells * 5;
    d2d::rules::Rng random{ 7 };
    Cues cues;
    cues.game_data = &data;
    Loot loot{ &data, level_ptr, random, cues };
    Fight fight{ &data, level_ptr, random, loot, cues };
    fight.mon_level = &level;

    Fight::Hero hero;
    hero.id = 1;
    hero.character.header.status = 0x20;                        // the expansion rows
    hero.merc_npc = &data.mon_npc[kMercRow];
    hero.merc_st.level = 50;
    hero.merc_st.life = 500;
    hero.merc.emplace();
    fight.heroes = { &hero };
    fight.act_as(hero);

    // One case through the real merc_turn: 1 when its A1 action frame struck the monster, -1 for a malformed line.
    const auto run_case = [&](const std::string& line, int& id) -> int {
        std::istringstream fields(line);
        int merc_x = 0, merc_y = 0, mon_x = 0, mon_y = 0, size = 0, walk = 0, range = 0, walls = 0;
        using d2d::test::read_in;
        if (!read_in(fields, id, 0, 1 << 30) || !read_in(fields, merc_x, 0, 63) || !read_in(fields, merc_y, 0, 63)
            || !read_in(fields, mon_x, 0, 63) || !read_in(fields, mon_y, 0, 63) || !read_in(fields, size, 1, 3)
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
        data.monsters.types[std::size_t(kMercRow)].melee_rng = range;
        data.monsters.types[std::size_t(kFoeRow)].size = size;
        data.mon_npc[std::size_t(kFoeRow)].size_x = data.mon_npc[std::size_t(kFoeRow)].size_y = size;
        fight.monsters.clear();
        auto& foe = fight.monsters.emplace_back();
        foe.id = 2;
        foe.type = kFoeRow;
        foe.mode = "NU";
        foe.hit_points = foe.stats.hit_points = 1000000;
        foe.killable = true;
        foe.unit.x = centre(mon_x);
        foe.unit.y = centre(mon_y);
        foe.unit.shape = data.mon_npc[std::size_t(kFoeRow)].shape;
        auto& merc = *hero.merc;
        merc = Monster{};
        merc.type = kMercRow;
        merc.hit_points = 500;
        merc.seed = d2d::rules::Rng{ 99 };
        merc.unit.x = centre(merc_x);
        merc.unit.y = centre(merc_y);
        merc.unit.shape = data.mon_npc[std::size_t(kMercRow)].shape;
        hero.player.x = merc.unit.x;
        hero.player.y = merc.unit.y;
        // A1 with its action frame due now and no skill: the plain blow (FUN_005e4d30 -> FUN_005ddf90 mode 4).
        constexpr std::uint32_t kNow = 1000 * 40;
        merc.mode = "A1";
        merc.struck = false;
        merc.unit.mode_ms = kNow - 200;
        merc.scheduled_action_ms = kNow;
        merc.mode_until = kNow + 10000;
        hero.merc_target = 0;
        hero.merc_skill = -1;
        hero.merc_seq = nullptr;
        const Crowd crowd;
        const auto before = merc.seed;
        fight.merc_turn(kNow, 0.04f, crowd, false);
        if (!merc.struck) { id = -1; return -1; }                 // the action frame didn't run
        return merc.seed.low != before.low || merc.seed.high != before.high ? 1 : 0;
    };

    if (argc > 2 && std::string_view(argv[1]) == "--merc-hit") {
        std::ifstream cases(argv[2]);
        if (!cases) { std::fprintf(stderr, "merc-hit: cannot open %s\n", argv[2]); return 1; }
        std::string line;
        while (std::getline(cases, line)) {
            int id = 0;
            const int struck = run_case(line, id);
            if (id < 0) continue;
            std::printf("%d %d\n", id, struck);
        }
        return 0;
    }
    if (argc > 1) { std::fprintf(stderr, "usage: test_merc_hit_reach [--merc-hit CASES]\n"); return 1; }
    for (const auto& pin : kPins) {
        int id = 0;
        const int struck = run_case(pin.line, id);
        if (struck != pin.struck) {
            std::fprintf(stderr, "pin %d: struck %d (game.exe %d)\n", id, struck, pin.struck);
            return 1;
        }
    }
    std::puts("OK: a mercenary's blow lands where game.exe's does (FUN_00622c40, extra 3)");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_merc_hit_reach: %s\n", error.what());
    return 1;
}
