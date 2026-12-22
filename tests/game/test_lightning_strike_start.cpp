// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Lightning Strike's start (srvstfunc 10, FUN_005db020) rolls its to-hit as
// FUN_0057ec10(t, 0, 0): no bonus from the row's ToHit / LevToHit, and it puts
// no ResultFlags in the record, so no knockback. Bash's start (32) takes both.

#include <fight.hpp>
#include <gamedata.hpp>
#include <skills.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdio>
#include <exception>

using namespace d2d::game;

int main() try {
    GameData data;
    data.skills.rows = {
        { .id = 0, .name = "Attack", .srvdofunc = d2d::rules::ServerDoFunction::kAttack, .anim = "A1", .range = "h2h" },
        { .id = 1, .name = "Lightning Strike", .srvstfunc = d2d::rules::ServerStartFunction::kLightningStrike,
          .srvdofunc = d2d::rules::ServerDoFunction::kLightningStrike, .anim = "A1", .range = "h2h" },
        { .id = 2, .name = "Bash", .srvstfunc = d2d::rules::ServerStartFunction::kBuildHit,
          .srvdofunc = d2d::rules::ServerDoFunction::kResolveHit, .anim = "A1", .range = "h2h" },
    };
    for (auto& row : data.skills.rows) {
        row.tohit = 20;
        row.levtohit = 5;
        row.result_flags = 8;
    }
    World world{ &data, 5, 5 };
    const auto env = world.fight.calc_env();
    const auto strike = world.fight.skill_swing(data.skills.rows[1], 3, env, true);
    assert(strike.ar_pct == 0 && !strike.knockback);
    const auto bash = world.fight.skill_swing(data.skills.rows[2], 3, env, true);
    assert(bash.ar_pct == 30 && bash.knockback);
    std::puts("OK: Lightning Strike's start adds no to-hit bonus and no ResultFlags (FUN_005db020)");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_lightning_strike_start: %s\n", error.what());
    return 1;
}
