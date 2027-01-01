// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Whirlwind's pass against game.exe 1.14d's own answers (tools/emu/whirlwind_pass.py, FUN_005d9320):
// the gap by the weapon's attack frames (rules::whirlwind_gap), and through Fight::move_event with no
// weapon the first pass, the timer of an expansion game and a classic game's strike on every event.
// Made-up rows (test_data.hpp); no game data.

#include <d2s.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <skills.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <sstream>
#include <string>

using namespace d2d::game;

namespace {

constexpr const char* kCases[] = {
#include "../whirlwind_pass_cases.inc"
};

}  // namespace

// Replays every case and counts the answers that differ from game.exe's.
int main() try {
    d2d::test::TestData test;
    auto& whirlwind = test.skill(151, "Whirlwind");
    whirlwind.srvdofunc = d2d::rules::ServerDoFunction::kWhirlwind;

    Level open;
    open.ds1 = d2d::ds1::Map(16, 16, 1, 1);
    open.walk.assign(80 * 80, 0);
    World world(&test.data, -1, -1);
    world.level = &open;
    world.fight.enter(&open);
    auto& actor = *world.actor;
    actor.character.character_class = d2d::d2s::kBarbarian;
    actor.character.items.clear();

    int differ = 0, gaps = 0, passes = 0;
    for (const std::string line : kCases) {
        std::istringstream words(line);
        int expansion = 0, due = 0, frame = 0, weapon = 0, frames = 0, dual = 0, strikes = 0, next = 0;
        std::string bar;
        words >> expansion >> due >> frame >> weapon >> frames >> dual >> bar >> strikes >> next;
        assert(bar == "|" && !words.fail());
        if (weapon) {                                          // the gap alone: a timed pass at its time, or past it
            if (!expansion || due == 0 || strikes == 0) continue;
            const int gap = d2d::rules::whirlwind_gap(frames);
            const int after = due + gap < frame ? frame + gap : due + gap;
            ++gaps;
            if (after != next && ++differ <= 10) std::printf("%s\n  d2d %d\n", line.c_str(), after);
            continue;
        }
        if (dual) continue;                                    // no weapons here: rules::two_melee is test_whirl_hands'
        world.fight.game_expansion = expansion != 0;
        actor.whirl_begun = due != 0;
        actor.whirl_left = false;
        actor.whirl_next = static_cast<std::uint32_t>(due) * 40;
        world.fight.move_event(whirlwind, static_cast<std::uint32_t>(frame) * 40);
        const int got_strikes = actor.whirl_left ? 1 : 0;      // the flag flips after a strike, or a pass that finds no one
        const int got_next = static_cast<int>(actor.whirl_next / 40);
        ++passes;
        if ((got_strikes != strikes || got_next != next) && ++differ <= 10) std::printf("%s\n  d2d %d %d\n", line.c_str(), got_strikes, got_next);
    }
    std::printf("%d gaps and %d passes of Whirlwind, %d differ\n", gaps, passes, differ);
    assert(gaps > 0 && passes > 0);
    return differ ? 1 : 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_whirlwind_pass_cases: %s\n", error.what());
    return 1;
}
