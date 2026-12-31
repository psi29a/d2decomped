// SPDX-License-Identifier: GPL-3.0-or-later
// test-links:
// test-includes: apps/d2d
// What the creation screen's OK does against game.exe's FUN_004365b0 (tools/emu/create_ok.py into
// create_ok_cases.inc): the answer, the character's expansion bit and the game it goes into.
#include <frontend/create_rules.hpp>

#include <cassert>
#include <cstdio>
#include <exception>

namespace {

using d2d::client::CreateAnswer;

// `mode` is 0x7795ec: 0 single player, 2 TCP/IP host, 3 TCP/IP join.
struct Case { int taken, cls, hardcore, expansion, mode; CreateAnswer answer; int expansion_after, game; };
constexpr Case kGame[] = {
#include "create_ok_cases.inc"
};

}  // namespace

int main() try {
    for (const auto& game : kGame) {
        const auto answer = d2d::client::create_answer(d2d::client::kLeastFree, game.taken != 0, game.hardcore != 0);
        assert(answer == game.answer);
        assert(int(d2d::client::created_game(answer, game.mode == 2, game.mode == 3)) == game.game);
        // A refused name leaves the character unmade: its bit isn't settled yet.
        if (answer != CreateAnswer::name_taken) assert(int(d2d::client::created_expansion(game.cls, game.expansion != 0)) == game.expansion_after);
    }
    std::puts("test_create_ok: ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_create_ok: %s\n", error.what());
    return 1;
}
