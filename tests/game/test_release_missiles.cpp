// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The missiles d2d's charge releases make (Fight::prg) and a nova's (Fight::fire)
// against game.exe's answers (tools/emu/release_missiles.py): FUN_005d4db0,
// FUN_005d4150, FUN_005d4870, FUN_005d3f90, FUN_005d5080 and FUN_005c9b50.
// Made-up rows (test_data.hpp) with the game's missile ids and velocities.

#include <ai.hpp>
#include <ai/units.hpp>
#include <character.hpp>
#include <d2s.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <missiles.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <cassert>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <sstream>
#include <string>
#include <vector>

using namespace d2d::game;
using d2d::rules::ServerDoFunction;

namespace {

struct ReleaseRow { int skill, missiles[3], speeds[3][2]; };
struct ReleaseCase { const char* line; const char* answer; };
#include "../release_missiles_cases.inc"

// One missile of an answer: its row, spot and offset from the target in subtiles, and data word.
struct Made { int missile = 0, x = 0, y = 0, dx = 0, dy = 0; std::uint32_t data = 0; };

constexpr float kAt = 10.f;                 // the target's (and caster's) spot, cells
constexpr std::uint32_t kNow = 1000;
constexpr int kRange = 40, kLevRange = 1;   // the made-up rows' own life

int subtiles(float cells) { return int(std::lround(cells * 5)); }

}  // namespace

int main() try {
    d2d::test::TestData test;
    for (const auto& row : kReleaseRows) {
        auto& skill = test.skill(row.skill, "Release " + std::to_string(row.skill));
        std::string* names[] = { &skill.srvmissilea, &skill.srvmissileb, &skill.srvmissilec };
        for (int k = 0; k < 3; ++k) {
            if (row.missiles[k] < 0) continue;
            *names[k] = "m" + std::to_string(row.missiles[k]);
            auto& info = test.data.missiles[*names[k]];
            info.id = row.missiles[k];
            info.vel = row.speeds[k][0];
            info.vel_lev = row.speeds[k][1];
            info.range = kRange;
            info.lev_range = kLevRange;
        }
    }
    // An open level round the spot: 39 puts a missile only where the map lets one be.
    test.data.town.ds1 = d2d::ds1::Map(16, 16, 1, 1);
    test.data.town.walk.assign(std::size_t(test.data.town.ds1.width() * 5) * std::size_t(test.data.town.ds1.height() * 5), 0);
    World world(&test.data, 2, 2);
    Character character;
    character.character_class = d2d::d2s::kAssassin;
    character.name = "Assassin";
    world.enter(character);
    int checked = 0;
    for (const auto& [line, answer] : kReleaseCases) {
        std::istringstream input(line);
        int func = 0, id = 0, lvl = 0, count = 0, target = 0, param2 = 0;
        std::uint32_t low = 0;
        int calcs[5]{};
        input >> func >> id >> lvl >> count >> target >> low >> calcs[0] >> calcs[1] >> calcs[2] >> calcs[3] >> calcs[4] >> param2;
        std::istringstream out(answer);
        std::uint32_t end_low = 0, end_high = 0;
        int velocity = 0;
        out >> end_low >> end_high >> velocity;
        std::vector<Made> made;
        for (std::string word; out >> word;) {
            for (auto& letter : word) if (letter == ':') letter = ' ';
            std::istringstream fields(word);
            auto& one = made.emplace_back();
            fields >> one.missile >> one.x >> one.y >> one.dx >> one.dy >> one.data;
        }

        test.skill(d2d::rules::kReleaseHopSkill, "Release 280").par[1] = param2;
        auto& skill = test.data.skills.rows[std::size_t(id)];
        for (int k = 0; k < 3; ++k) skill.prgcalc[std::size_t(k)].code = { { d2d::rules::Calc::Const, calcs[k] } };
        skill.aurarange.code = { { d2d::rules::Calc::Const, calcs[3] } };
        skill.calc[0].code = { { d2d::rules::Calc::Const, calcs[4] } };
        skill.srvdofunc = static_cast<ServerDoFunction>(func);
        const bool charge = id != 48 && id != 130;
        world.fight.missiles.clear();
        world.fight.pending.clear();
        d2d::rules::Rng seed{ low };
        if (skill.srvdofunc == ServerDoFunction::kNova) {
            Fight::Caster caster;
            caster.x = caster.to_x = kAt;
            caster.y = caster.to_y = kAt;
            caster.level = lvl;
            world.fight.fire(skill, kNow, caster);
        } else {
            world.fight.prg(skill, skill.srvdofunc, charge ? count : 1, lvl, kAt, kAt, kNow, seed);
            assert(seed.low == end_low && seed.high == end_high);
        }
        std::vector<Missile> got = world.fight.missiles;
        got.insert(got.end(), world.fight.pending.begin(), world.fight.pending.end());
        ++checked;
        if (velocity >= 0) {                  // a nova (FUN_0056d400): 64 at game.exe's velocity, for the row's own frames
            assert(got.size() == 64);
            const float speed = missile_speed(d2d::rules::missile_velocity(velocity, 0, lvl));
            for (const auto& missile : got) {
                assert(missile.info->id == made.front().missile);
                assert(std::abs(std::hypot(missile.velocity_x, missile.velocity_y) - speed) < 0.001f);
                assert(missile.dies == kNow + std::uint32_t(kRange + kLevRange * lvl) * 40);
            }
            continue;
        }
        assert(got.size() == made.size());
        for (std::size_t k = 0; k < got.size(); ++k) {
            const auto& missile = got[k];
            const auto& want = made[k];
            assert(missile.info->id == want.missile);
            if (skill.srvdofunc == ServerDoFunction::kReleaseScatter) {
                assert(subtiles(missile.x - kAt) == want.x && subtiles(missile.y - kAt) == want.y);
            } else if (skill.srvdofunc == ServerDoFunction::kReleaseSpread) {
                assert(missile.way_x == want.dx && missile.way_y == want.dy && missile.way_seed == want.data);
            } else {
                assert(missile.aim_at);
                assert(subtiles(missile.aim_at->first - kAt) == want.dx && subtiles(missile.aim_at->second - kAt) == want.dy);
                assert(missile.hops == int(want.data));
            }
        }
    }
    assert(checked == int(std::size(kReleaseCases)));
    return 0;
} catch (const std::exception& error) {
    std::printf("test_release_missiles: %s\n", error.what());
    return 1;
}
