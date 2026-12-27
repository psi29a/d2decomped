// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Diablo's run (do 103, FUN_005cd380): its path velocity is calc1 x his velocitypercent (stat 0x43: 75 as made, with
// the chill, his think's pace and the rest) / 100. The cases are game.exe's velocities (tools/emu/monsk_diab_run.py);
// the real monster_update on made-up rows.

#include <ai.hpp>
#include <ai/units.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <test_data.hpp>

#include <array>
#include <cassert>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <string>
#include <vector>

using namespace d2d::game;

namespace {

struct RunCase { int calc1, stat43, velocity; };

#include "../diab_run_cases.inc"

constexpr int kDiabRunSkill = 169;
constexpr int kDiabloRow = 0x20;
constexpr std::uint32_t kNow = 40000;

// A Diablo with DiabRun on an open level, his foe far east.
struct Arena {
    d2d::test::TestData fixture;
    Level level;
    std::vector<Monster> pack;
    std::vector<Foe> foes = std::vector<Foe>(1);
    std::vector<Missile> shots;
    d2d::rules::Rng game_rng{ 7 };
    const Crowd crowd;

    // The rows, the level and the Diablo, his run's calc1 as given.
    explicit Arena(int calc1) {
        auto& data = fixture.data;
        data.monsters.types.resize(0x40);
        data.mon_npc.resize(0x40);
        fixture.mon_level(1, 100, 10, 10, 10);
        auto& skill = fixture.skill(kDiabRunSkill, "DiabRun");
        skill.srvdofunc = d2d::rules::ServerDoFunction::kDiabRun;
        skill.par = { 8, 14, 5, 13, 16, 6 };
        skill.calc[0] = d2d::rules::compile_calc(std::to_string(calc1), data.skills.names);
        skill.mindam = 17; skill.maxdam = 33; skill.result_flags = 5;
        auto& rows = data.mon_seqs["seq_diablorun"];
        for (int row = 0; row < 22; ++row) rows.push_back({ "RN", row, row == 18 ? 1 : 0 });
        auto& type = fixture.monster(kDiabloRow, "diablo");
        type.can_walk = true;
        type.velocity = 6;
        type.size = 3;
        type.melee_rng = 2;
        type.skill[0] = "DiabRun";
        type.sk_mode[0] = "seq_diablorun";
        type.sk_lvl[0] = 1;
        level.ds1 = d2d::ds1::Map(16, 16, 1, 1);
        level.walk.assign(80 * 80, 0);
        d2d::rules::Rng spawn{ 0x5eed };
        pack.push_back(make_monster(data, kDiabloRow, 2.1f, 8.1f, spawn, 0));
        auto& diablo = pack.front();
        diablo.aware = true;
        diablo.next_act = kNow + 100000;
        diablo.skill = kDiabRunSkill;
        set_mode(data, diablo, "RN", kNow);
        foes.front().x = 14.1f; foes.front().y = 8.1f; foes.front().size = 2; foes.front().alive = true;
    }
    // One monster_update of him.
    void update(std::uint32_t now_ms) {
        monster_update(fixture.data, level, pack.front(), foes, game_rng, now_ms, 0.04f, crowd, shots, pack);
    }
    // Ends the wind-up, then one running tick: the cells he moved.
    float run_one(int stat43) {
        auto& diablo = pack.front();
        diablo.speed_pct = stat43 - 75;
        diablo.skill_x = 70; diablo.skill_y = 40;
        diablo.diab_run = 1; diablo.diab_run_ms = kNow - 4000;
        update(kNow);
        assert(diablo.diab_run == 2);
        const float before = diablo.unit.x;
        update(kNow + 40);
        return diablo.unit.x - before;
    }
};

}  // namespace

int main() try {
    // Cells moved for one unit of game.exe's path velocity, off one run at velocitypercent 100.
    Arena reference(20);
    const float per_velocity = reference.run_one(100) / float(20 << 8);
    assert(per_velocity > 0);
    for (const auto& row : kRunCases) {
        Arena arena(row.calc1);
        const float moved = arena.run_one(row.stat43), want = per_velocity * float(row.velocity);
        if (std::fabs(moved - want) > 0.001f) {
            std::printf("calc1 %d, velocitypercent %d: moved %f cells, game.exe's velocity %d is %f\n", row.calc1, row.stat43, moved, row.velocity, want);
            return 1;
        }
    }
    // Its strike has no critical hit: the record is built by the do (FUN_0056e170), not FUN_0057b7d0, so the only
    // draw on his seed is the damage's.
    Arena strike(20);
    auto& diablo = strike.pack.front();
    diablo.stats.crit = 100;
    strike.foes.front().x = diablo.unit.x + 0.4f;
    diablo.diab_run = 3; diablo.diab_run_ms = kNow;
    diablo.next_act = kNow + 100000000;
    diablo.seq_frame = -1;
    d2d::rules::Rng want_seed = diablo.seed;
    static_cast<void>(want_seed.next());
    strike.update(kNow + 4000000);
    assert(diablo.diab_run == 0);                                 // the sequence ran out, past its event row
    assert(diablo.seed.next() == want_seed.next());
    std::puts("OK: Diablo's run goes at game.exe's velocity; its strike draws no critical hit");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_diab_run: %s\n", error.what());
    return 1;
}
