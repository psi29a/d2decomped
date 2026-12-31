// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The egg a maggot lays (FUN_005cb3c0: placed by the way to its target where it stands now, not the point the cast kept), the egg's
// hatch (FUN_005cafa0), a corpse eaten (FUN_005cdc10) and the Lightning Spire's nova (FUN_005cd870: none without a
// target), through monster_update against game.exe's answers (tools/emu/skill_mon_lays.py). Made-up rows, no game data.
// --cases FILE: the answers to the oracle's case file.
#include <ai.hpp>
#include <ai/units.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <outdoor.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <spawning.hpp>

#include "case_input.hpp"
#include "test_data.hpp"

#include <array>
#include <cassert>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <fstream>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

using namespace d2d::game;

namespace {

constexpr int kCaster = 0, kYoung = 1, kHatch = 84, kLay = 87, kNova = 106, kEat = 108, kTiles = 64;
constexpr int kFirstPlayer = -2, kSecondPlayer = -4;   // Foe::id of two players

struct OracleCase { const char* line; const char* expect; };
constexpr OracleCase kOracleCases[] = {
#include "skill_mon_lays_cases.inc"
};

// A subtile's middle in cells, and the subtile a cell position is in.
float centre(int subtile) { return (float(subtile) + 0.5f) / 5; }
// Its inverse.
int subtile(float cells) { return int(std::floor(cells * 5)); }

// Give `monster` a life and a maximum in 256ths.
void set_life(Monster& monster, int life_fine, int max_fine) {
    monster.stats.hit_points = int((std::int64_t(max_fine) + 255) >> 8);
    monster.max_life_frac = monster.stats.hit_points * 256 - max_fine;
    monster.set_life_fine(life_fine);
}

// The caster row with the four skills, each run by a one-event sequence, and the young it makes.
void rows(d2d::test::TestData& test, int calc1) {
    using d2d::rules::ServerDoFunction;
    auto& data = test.data;
    data.mon_bin = { 0, 1 };
    test.mon_level(1, 100, 10, 10, 10);
    data.mon_seqs["S1"] = { { "S1", 0, 0 }, { "S1", 1, 1 }, { "S1", 2, 0 } };
    auto& bolt = data.missiles["bolt"];
    bolt.name = "bolt";
    bolt.range = 100;
    test.monster(kCaster, "caster");
    auto& young = test.monster(kYoung, "young");
    auto& caster = data.monsters.types[kCaster];   // taken after young's row: adding it moves the rows
    caster.ai_name = young.ai_name = "Idle";
    caster.spawn = "young";
    caster.spawn_mode = "NU";
    caster.size = young.size = 1;
    const std::array<std::pair<int, std::pair<const char*, ServerDoFunction>>, 4> skills{ {
        std::pair{ kHatch, std::pair{ "MaggotEgg", ServerDoFunction::kHatch } }, std::pair{ kLay, std::pair{ "MagottLay", ServerDoFunction::kMaggotLay } },
        std::pair{ kNova, std::pair{ "ArcaneTower", ServerDoFunction::kArcaneTower } },
        std::pair{ kEat, std::pair{ "RegurgitatorEat", ServerDoFunction::kRegurgitatorEat } } } };
    for (std::size_t slot = 0; slot < skills.size(); ++slot) {
        const auto& [id, named] = skills[slot];
        auto& skill = test.skill(id, named.first);
        skill.name = named.first;
        skill.srvdofunc = named.second;
        skill.srvmissilea = "bolt";
        skill.calc[0].code = { { d2d::rules::Calc::Const, calc1 } };
        caster.skill[slot] = named.first;
        caster.sk_mode[slot] = id == kEat ? "SC" : "S1";   // the eater's is a plain cast, the rest run a sequence
    }
    data.mon_npc[kCaster].shape = data.mon_npc[kYoung].shape = UnitShape::monster(1, false, false, false);
}

// Whom the maggot is at as its egg comes out: its target, that target dead by a live player's side, or no one.
enum class Chased { alive, dead, none };

// d2d's line for a case line, as the oracle's `game` prints one.
std::string answer(const std::string& line, Chased chased = Chased::alive) {
    std::istringstream fields(line);
    using d2d::test::read_in;
    char kind = 0, what = 0;
    fields >> kind;
    int x = 80, y = 80, target_x = 80, target_y = 70, point_x = 80, point_y = 70;
    int count = 0, open = 1, corpse = 256, life = 256, top = 256;
    bool parsed = false;
    if (kind == 'l')
        parsed = read_in(fields, x, 40, 200) && read_in(fields, y, 40, 200) && read_in(fields, target_x, 0, 250) && read_in(fields, target_y, 0, 250)
              && read_in(fields, point_x, 0, 250) && read_in(fields, point_y, 0, 250);
    else if (kind == 'h')
        parsed = read_in(fields, count, 0, 32) && read_in(fields, open, 0, 1);
    else if (kind == 'e')
        parsed = bool(fields >> what) && read_in(fields, count, 0, 1000) && read_in(fields, corpse, 256, 0x200000)
              && read_in(fields, life, 1, 0x200000) && read_in(fields, top, 256, 0x200000);
    else if (kind == 'n')
        parsed = bool(fields >> what) && (what == 'a' || what == 'n');
    if (!parsed) throw std::invalid_argument("a malformed case line: " + line);

    d2d::test::TestData test;
    rows(test, count);
    Level level;
    level.id = d2d::rules::level_ids::kRockyWaste;
    level.ds1 = d2d::ds1::Map(kTiles, kTiles, 1, 1);
    level.walk.assign(std::size_t(kTiles * 5 * kTiles * 5), open ? 0 : 0xffff);
    level.rooms.push_back(d2d::drlg::Outdoor::RoomSeed{ .x = 0, .y = 0, .width = kTiles, .height = kTiles });
    Spawning::LevelState rooms_up;
    rooms_up.rooms_up = { true };
    rooms_up.room_seeds = { d2d::rules::Rng{ 11 } };

    d2d::rules::Rng rng(7), made(0x5eed);
    std::vector<Monster> pack;
    pack.reserve(2);
    auto& caster = pack.emplace_back(make_monster(test.data, kCaster, centre(x), centre(y), made, 0));
    caster.id = 1;
    caster.skill = kind == 'l' ? kLay : kind == 'h' ? kHatch : kind == 'e' ? kEat : kNova;
    caster.mode = "S1";
    caster.skill_x = point_x;
    caster.skill_y = point_y;
    if (kind == 'e') {
        set_life(caster, life, top);
        if (what != 'n') {
            auto& eaten = pack.emplace_back(make_monster(test.data, kYoung, centre(x + 4), centre(y), made, 0));
            eaten.id = 2;
            set_life(eaten, what == 'm' ? 0 : corpse, corpse);
            if (what == 'm') eaten.mode = "DD";
            pack[0].skill_unit = 1;
        }
    }
    if (kind == 'e') {
        pack[0].mode = "SC";
        pack[0].scheduled_action_ms = 80;
    }
    std::array<Foe, 2> foes{};
    foes[0].x = centre(target_x);
    foes[0].y = centre(target_y);
    foes[0].alive = kind == 'n' ? what == 'a' : chased != Chased::dead;
    foes[0].id = kFirstPlayer;
    if (kind == 'l' && chased != Chased::none) pack[0].chase = kFirstPlayer;
    foes[1].x = centre(2 * x - target_x);        // the other side of the caster
    foes[1].y = centre(2 * y - target_y);
    foes[1].alive = chased == Chased::dead;
    foes[1].id = kSecondPlayer;
    std::vector<Missile> shots;
    std::vector<Monster> born;
    monster_update(test.data, level, pack[0], foes, rng, 80, 0.04f, Crowd{}, shots, pack, &born, nullptr, nullptr, &rooms_up);

    if (kind == 'l') return born.empty() ? "-" : std::to_string(subtile(born[0].unit.x)) + " " + std::to_string(subtile(born[0].unit.y));
    if (kind == 'h') {
        std::string out;
        for (const auto& young : born) out += std::string(young.mode) + " ";
        if (pack[0].hit_points == 0) out += "dies ";
        if (!out.empty()) out.pop_back();
        return out;
    }
    if (kind == 'e') return std::to_string(pack[0].life_fine());
    std::string out = std::to_string(shots.size());
    for (const auto& shot : shots) {
        assert(shot.aim_at);
        out += " " + std::to_string(subtile(shot.aim_at->first) - x) + ":" + std::to_string(subtile(shot.aim_at->second) - y);
    }
    return out;
}

}  // namespace

// game.exe's frozen answers; with --cases, the oracle's case file.
int main(int argc, char** argv) try {
    if (argc > 2 && std::string_view(argv[1]) == "--cases") {
        std::ifstream input(argv[2]);
        if (!input) throw std::runtime_error(std::string("can't read ") + argv[2]);
        std::string line;
        while (std::getline(input, line))
            if (line.find_first_not_of(" \t\r") != std::string::npos) std::printf("%s\n", answer(line).c_str());
        return 0;
    }
    int wrong = 0;
    for (const auto& oracle_case : kOracleCases)
        if (const auto got = answer(oracle_case.line); got != oracle_case.expect && ++wrong <= 8)
            std::fprintf(stderr, "game.exe '%.60s', d2d '%.60s' for %s\n", oracle_case.expect, got.c_str(), oracle_case.line);
    if (wrong) std::fprintf(stderr, "%d cases differ\n", wrong);
    assert(wrong == 0);
    // FUN_00553540 gives a dead unit as a live one, and none when the path has none: the egg goes by the target that
    // died, not by the player still up, and with no target there's no egg.
    int laid = 0;
    for (const auto& oracle_case : kOracleCases) {
        if (oracle_case.line[0] != 'l') continue;
        ++laid;
        const auto by_the_dead = answer(oracle_case.line, Chased::dead), by_no_one = answer(oracle_case.line, Chased::none);
        assert(by_the_dead == oracle_case.expect);
        assert(by_no_one == "-");
    }
    assert(laid > 0);
    std::puts("OK: the maggot's egg and its hatch, the eaten corpse and the spire's nova");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_skill_mon_lays: %s\n", error.what());
    return 1;
}
