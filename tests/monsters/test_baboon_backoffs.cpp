// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// Baboon (FUN_005f0cd0) backs off with two different flags. Its flee's start (state 0, hit under aip1 % life) calls
// FUN_005defe0(target, 15, 0) as a tail call (0x5f0fdb): flags 0, so one that can't set off keeps the think
// FUN_005a73e0 filed (Thinker::away_keep). Fleeing, it calls FUN_005defe0(target, 15, 1) and tests the answer
// (0x5f0eb6): flags 1 -> 4, so one that can't drops that think and the think goes on (Thinker::away). The back-off
// here never sets off and records which kind each site asked for.

#include <monsters.hpp>
#include <rules.hpp>
#include <thinks.hpp>
#include <thinks/thinker.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <vector>

using namespace d2d::rules;

int main() try {
    int state = 0, state2 = 0, state3 = 0, pace = 0;
    bool keeps = false;
    ThinkIn input{ .aip = { 60, 50, 50, 50, 8 }, .in_melee = true, .got_hit = true, .dist = 3, .life_pct = 20, .state = &state };
    input.state2 = &state2; input.state3 = &state3; input.pace = &pace; input.away_keeps = &keeps;
    input.velocity = 6; input.run = 9; input.regen = 64;
    std::vector<bool> asked;                                          // the kind each back-off asked for, in order
    const ThinkAway never = [&](int reach, bool) { assert(reach == 15); asked.push_back(keeps); return false; };

    // The flee's start: a seed whose 50 % roll flees (state becomes 2..6).
    bool started = false;
    for (std::uint32_t seed = 1; seed < 200 && !started; ++seed) {
        state = 0; state2 = 0; asked.clear();
        Rng roll{ seed };
        const auto act = mon_think("Baboon", input, roll, never);
        started = state >= 2 && state <= 6;
        if (started) assert(act.act == MonAct::none && asked.size() == 1 && asked[0]);   // 0x5f0fdb: flags 0, kept
    }
    assert(started);
    std::puts("OK: a Baboon's flee starts with a back-off that keeps its think (flags 0)");

    // Fleeing (state 3), out of melee, near: the back-off that drops the think when it can't, then a wander.
    input.in_melee = false; input.got_hit = false; input.life_pct = 40; input.dist = 5;
    state = 3; state2 = 0; asked.clear();
    Rng roll{ 3 };
    const auto act = mon_think("Baboon", input, roll, never);
    assert(asked.size() == 1 && !asked[0] && act.act == MonAct::wander);   // 0x5f0eb6: flags 1, dropped, then wanders 5
    std::puts("OK: a fleeing Baboon's back-off drops its think when it can't set off, then wanders");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_baboon_backoffs: %s\n", error.what());
    return 1;
}
