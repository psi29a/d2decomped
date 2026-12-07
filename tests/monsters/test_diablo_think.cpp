// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// Diablo (MonAI 51, FUN_005e9170 / FUN_005e8810):
//  1. Solo clear-LOS Bone Prison check (0x5e8d66..0x5e8d76) reads FUN_00573930 +0xc
//     (difficulty < 2), not +0x8 (MonsterSkillBonus).
//  2. Pending Skill1 (act 5) and no-target casts/swings pass ThinkUnit::none when
//     no target unit was picked (0x5e9331..0x5e9560).
//  3. Act 15 (portal prison, 0x5e9655..0x5e9697) passes (0, FUN_005353f0(target), 2)
//     to FUN_005dead0 so FUN_005cd5d0 looks up the type-2 portal object.

#include <monsters.hpp>
#include <rules.hpp>
#include <thinks.hpp>
#include <thinks/thinker.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <tuple>

using namespace d2d::rules;

int main() try {
    const ThinkAway never = [](int, bool) { return false; };

    // 1. Solo Nightmare clear-LOS with skill_bonus >= 2 still zeroes Bone Prison (act 9, Skill7);
    //    solo Hell with skill_bonus == 0 allows it.
    for (const auto& [diff, sbonus, expect_prison] : { std::tuple{ 1, 3, false }, std::tuple{ 2, 0, true } }) {
        bool saw_prison = false;
        for (std::uint32_t seed = 1; seed <= 400; ++seed) {
            int state = 0, state2 = 0, state3 = 0, pace = 0;
            ThinkIn input{};
            input.difficulty = diff;
            input.target = true;
            input.line_clear = true;
            input.players_looked = 1;
            input.skill_bonus = sbonus;
            input.usable = false;
            input.has_word = true;
            input.self_x = 100;
            input.self_y = 100;
            input.target_x = 105;
            input.target_y = 100;
            input.word_x = 100;
            input.word_y = 100;
            input.self_size = 2;
            input.target_size = 2;
            input.skill = { true, true, true };
            input.skill45 = { true, true };
            input.skill678 = { true, true, false };
            input.state = &state;
            input.state2 = &state2;
            input.state3 = &state3;
            input.pace = &pace;
            Rng rng{ seed };
            const Think act = mon_think("Diablo", input, rng, never);
            if (act.act == MonAct::skill && act.n == 6) saw_prison = true;
        }
        assert(saw_prison == expect_prison);
    }

    // 2a. Pending Skill1 (state == 5) with no target passes ThinkUnit::none.
    {
        int state = 5, state2 = 0, state3 = 0, pace = 0;
        ThinkIn input{};
        input.target = false;
        input.has_word = true;
        input.self_x = 100;
        input.self_y = 100;
        input.word_x = 100;
        input.word_y = 100;
        input.skill = { true, false, false };
        input.state = &state;
        input.state2 = &state2;
        input.state3 = &state3;
        input.pace = &pace;
        Rng rng{ 1 };
        const Think act = mon_think("Diablo", input, rng, never);
        assert(act.act == MonAct::skill && act.n == 0 && act.unit == ThinkUnit::none && state == 5);
    }

    // 2b. No-target S4 roll (1 in 1000) passes ThinkUnit::none.
    {
        bool saw_s4 = false;
        for (std::uint32_t seed = 1; seed <= 5000 && !saw_s4; ++seed) {
            Rng probe{ seed };
            if (probe.next() % 1000 != 0) continue;
            int state = 0, state2 = 0, state3 = 0, pace = 0;
            ThinkIn input{};
            input.target = false;
            input.has_word = true;
            input.self_x = 100;
            input.self_y = 100;
            input.word_x = 100;
            input.word_y = 100;
            input.state = &state;
            input.state2 = &state2;
            input.state3 = &state3;
            input.pace = &pace;
            Rng rng{ seed };
            const Think act = mon_think("Diablo", input, rng, never);
            assert(act.act == MonAct::s4 && act.unit == ThinkUnit::none);
            saw_s4 = true;
        }
        assert(saw_s4);
    }

    // 3. Act 15 (Chaos Sanctuary leader portal-prison) passes (0, kin_id, 2).
    {
        bool saw_portal = false;
        for (std::uint32_t seed = 1; seed <= 500 && !saw_portal; ++seed) {
            int state = 0, state2 = 0, state3 = 0, pace = 0;
            ThinkIn input{};
            input.target = true;
            input.target_player = true;
            input.command_unit = true;
            input.in_chaos = true;
            input.line_clear = true;
            input.usable = true;
            input.has_word = true;
            input.self_x = 100;
            input.self_y = 100;
            input.target_x = 105;
            input.target_y = 100;
            input.word_x = 100;
            input.word_y = 100;
            input.kin_x = 110;
            input.kin_y = 100;
            input.kin_id = 7;
            input.self_size = 2;
            input.target_size = 2;
            input.skill = { false, false, false };
            input.skill45 = { false, false };
            input.skill678 = { false, true, false };
            input.state = &state;
            input.state2 = &state2;
            input.state3 = &state3;
            input.pace = &pace;
            Rng rng{ seed };
            const Think act = mon_think("Diablo", input, rng, never);
            if (act.act == MonAct::skill && act.n == 6) {
                assert(act.unit == ThinkUnit::none && act.x == 7 && act.y == 2);
                saw_portal = true;
            }
        }
        assert(saw_portal);
    }

    std::puts("test_diablo_think: ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_diablo_think: %s\n", error.what());
    return 1;
}
