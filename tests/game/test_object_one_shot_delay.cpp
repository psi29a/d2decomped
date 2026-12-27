// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// An operated trap object, Wirt's body, secret door and Sanctuary portal go
// from OP to ON when their event 1 fires (FUN_00581cd0, FUN_00583e70,
// FUN_00583ff0, FUN_005846b0): object_op_ticks against the delays game.exe
// queues (tools/emu/object_one_shots.py inc). Needs no game data.

#include <npc.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdio>
#include <exception>

namespace {

// game.exe's answers: OperateFn, FrameCnt1, the frames on.
struct OracleCase { int operate_fn, op_frames, ticks; };
constexpr OracleCase kOracleCases[] = {
#include "object_one_shot_cases.inc"
};

}  // namespace

// d2d's delay for each case, with no client animation to end it sooner.
int main() try {
    for (const auto& oracle_case : kOracleCases) {
        d2d::game::Npc object;
        object.operate_fn = oracle_case.operate_fn;
        object.op_frames = oracle_case.op_frames;
        object.mode2 = true;
        object.frames[1] = 1;                             // the client's counter never gets there: the server's event
        assert(d2d::game::object_op_ticks(object) == oracle_case.ticks);
    }
    std::puts("OK: one-shot objects turn ON with their event 1");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_object_one_shot_delay: %s\n", error.what());
    return 1;
}
