# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00555580 (unlink_unit_from_room) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python unlink_unit_from_room.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00555580

FUN_00555580 (`0x555580..0x5555ea`, 106 bytes, fastcall ECX unit and EDX game
plus one stack word, `ret 4`) is the teardown half of a unit's removal; its
sole caller is `FUN_00555600` at 0x55563f (the unit free path, collision.md).
Control flow:

1. Null unit or type >= 6 (`[unit]`) takes the diagnostic block: line 0x3ac or
   0x3ad into FUN_00408090, then the empty string at 0x6cc837 with the first
   call's answer and the line into FUN_00408a60 (ADD ESP clears three dwords),
   then -1 into FUN_00681e09, which never returns for real; the oracle stops
   the run at that hook.
2. Otherwise a four-entry jump table at 0x5555ec (read from the image) dispatches
   types 0..3: type 0 first calls FUN_00555500 (interaction clear, register only)
   and then falls into the path-collision removal FUN_00649f50 with the unit on
   the stack; types 1..3 run only that call. Types 4 and 5 skip both.
3. The stack word gates one step: zero calls FUN_0064c370(unit) (the room
   removal, collision.md "leave the room"), a nonzero word skips it.
4. FUN_005530f0 (`unit_hash_unlink`, frontier-ring.md) runs for every type with
   ECX unit and EDX game.

## The oracle

The fixed list covers each gate: null unit, type 6, the four jump-table targets
and a skipped one, flag zero and nonzero, and plain repeats of the full path.
Random cases vary type and flag. Every expectation is computed from the case
inputs before the call; the hook log and EIP are compared afterwards.

`--mutation-check` flips one expectation per defect: `null_unit_allowed`,
`type_ge6_allowed`, `interaction_clear_all_types`, `collision_clear_for_flagged`,
`leave_room_when_flag_set`, `unlink_args_swapped`, `fatal_code_zero`.

d2d has a counterpart of the caller (components/game/world/travel.cpp), not of
this function (not compared).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EIP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x555580
ASSERT_ADDR = 0x408090      # caller-address check; hooked, records its pushed line
REPORTER = 0x408A60         # assert reporter; hooked, records string/answer/line
EXIT_PROC = 0x681E09        # exit with a code; hooked, stops the run
INTERACTION_CLEAR = 0x555500  # type 0 only, register call on the unit
PATH_COLLISION = 0x649F50   # types 0..3, unit pushed on the stack (nstack 1)
LEAVE_ROOM = 0x64C370       # stack word zero, unit pushed (nstack 1)
HASH_UNLINK = 0x5530F0      # unit_hash_unlink; fastcall ECX unit, EDX game
ASSERT_RET = 0xDEADBEEF     # what the assert-addr hook hands back for the reporter
ABORT_STRING = 0x6CC837     # the empty string the reporter is given
LINE_NULL = 0x3AC
LINE_TYPE = 0x3AD
CALL_LIMIT = 2000


class CaseFailure(Exception):
    pass


def _u32(v):
    return v & 0xFFFFFFFF


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.log = []                   # every hooked call, in order
        self.stopped = False            # the EXIT_PROC hook fired

    def install(self):
        m = self.machine

        def assert_addr(e):
            self.log.append(("assert", _u32(e.arg(0))))
            return ASSERT_RET

        def report(e):
            self.log.append(("report", _u32(e.arg(0)), _u32(e.arg(1)), _u32(e.arg(2))))
            return 0

        def exit_proc(e):
            self.log.append(("exit", _u32(e.arg(0))))
            self.stopped = True
            m.mu.emu_stop()
            return 0

        def interaction(e):
            self.log.append(("interaction", _u32(e.mu.reg_read(emu.UC_X86_REG_ECX))))
            return 0

        def collision(e):
            self.log.append(("collision", _u32(e.arg(0))))
            return 0

        def leave(e):
            self.log.append(("leave", _u32(e.arg(0))))
            return 0

        def unlink(e):
            ecx = _u32(e.mu.reg_read(emu.UC_X86_REG_ECX))
            edx = _u32(e.mu.reg_read(emu.UC_X86_REG_EDX))
            self.log.append(("unlink", ecx, edx))
            return 0

        m.hook(ASSERT_ADDR, assert_addr, 0)
        m.hook(REPORTER, report, 0)
        m.hook(EXIT_PROC, exit_proc, 1)
        m.hook(INTERACTION_CLEAR, interaction, 0)
        m.hook(PATH_COLLISION, collision, 1)
        m.hook(LEAVE_ROOM, leave, 1)
        m.hook(HASH_UNLINK, unlink, 0)


def verify(machine, rig, unit, game, flag, claim=None):
    for name in ("log", "stopped"):
        if name == "log":
            rig.log.clear()
        else:
            rig.stopped = False

    unit = _u32(unit)
    null_unit = not unit
    unit_type = 0 if null_unit else _u32(machine.r32(unit))
    aborted = null_unit or (unit_type >= 6 and claim not in ("null_unit_allowed", "type_ge6_allowed"))
    if claim == "null_unit_allowed":
        aborted = False if null_unit else aborted
    if claim == "type_ge6_allowed":
        aborted = False if unit_type >= 6 and not null_unit else aborted

    machine.call(FUNC, _u32(flag), ecx=unit, edx=_u32(game), limit=CALL_LIMIT)

    def require(label, got, want):
        if got != want:
            raise CaseFailure(f"{label}: got {got} want {want}")

    require("abort flag", rig.stopped, aborted)
    if not aborted:
        require("eip at return sentinel", machine.mu.reg_read(UC_X86_REG_EIP), emu.RET_MAGIC)

    if aborted:
        line = LINE_NULL if null_unit else LINE_TYPE
        if claim == "fatal_code_zero":
            want_tail = [("exit", 0)]
        else:
            want_tail = [("exit", _u32(-1))]
        want = [("assert", line), ("report", ABORT_STRING, ASSERT_RET, line), *want_tail]
        require("abort log", rig.log, want)
        return

    # full path; the interaction call is type 0's own, the collision one types 0..3
    want = []
    if claim == "interaction_clear_all_types":
        want.append(("interaction", unit))                 # bug: every type clears it
    elif unit_type == 0 and not null_unit:
        want.append(("interaction", unit))
    if claim == "collision_clear_for_flagged" or (unit_type in (0, 1, 2, 3) and not null_unit):
        want.append(("collision", unit))                   # the pushed copy of the unit

    leave_now = flag == 0
    if claim == "leave_room_when_flag_set":
        leave_now = True                                   # bug: the flag no longer gates it
    if leave_now:
        want.append(("leave", unit))

    if claim == "unlink_args_swapped":
        want.append(("unlink", _u32(game), unit))          # bug: ECX and EDX swapped
    else:
        want.append(("unlink", unit, _u32(game)))
    require("call log", rig.log, want)


def run_case(machine, rig, unit, game, flag, claim=None):
    try:
        verify(machine, rig, unit, game, flag, claim=claim)
    except CaseFailure as err:
        raise SystemExit(f"case failed (unit {unit}): {err}") from None


# deterministic fixed cases: each name forces the fields that exercise one gate
FIXED = (
    ("null_unit", {"null": True}),
    ("type_six", {"unit_type": 6}),
    ("type_zero_full", {"unit_type": 0, "flag": 0}),
    ("type_one", {"unit_type": 1, "flag": 0}),
    ("type_two_flag_set", {"unit_type": 2, "flag": 1}),
    ("type_three", {"unit_type": 3, "flag": 0}),
    ("type_four", {"unit_type": 4, "flag": 0}),
    ("type_five_flag_set", {"unit_type": 5, "flag": 1}),
)


def build_case(machine, name, over, game):
    if over.get("null"):
        return 0
    unit = machine.alloc(0x40)
    machine.w32(unit, _u32(over["unit_type"]))
    return unit


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261214)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rig.install()
    game = _u32(machine.alloc(0x40))               # a stand-in game pointer, never dereferenced

    made = 0
    for name, over in FIXED:
        unit = build_case(machine, name, over, game)
        run_case(machine, rig, unit, game, _u32(over.get("flag", 1)))
        made += 1
    rng = random.Random(args.seed)
    while made < args.count:
        unit_type = rng.choice((0, 1, 2, 3, 4, 5))
        flag = rng.choice((0, 1))
        unit = build_case(machine, "random", {"unit_type": unit_type}, game)
        run_case(machine, rig, unit, game, _u32(flag))
        made += 1
    print(f"ok: {made} cases for FUN_00555580 unlink_unit_from_room")

    if args.mutation_check:
        claims = ("null_unit_allowed", "type_ge6_allowed", "interaction_clear_all_types",
                  "collision_clear_for_flagged", "leave_room_when_flag_set",
                  "unlink_args_swapped", "fatal_code_zero")
        for claim in claims:
            caught = False
            probe = 0
            while not caught and probe < 60:      # fixed cases first, then random probes
                if probe < len(FIXED):
                    name, over = FIXED[probe]
                    unit = build_case(machine, name, over, game)
                    flag = _u32(over.get("flag", 1))
                else:
                    rng2 = random.Random(args.seed + probe)
                    utype = rng2.randrange(6)
                    unit = build_case(machine, "probe", {"unit_type": utype}, game)
                    flag = _u32(rng2.choice((0, 1)))
                try:
                    verify(machine, rig, unit, game, flag, claim=claim)
                except CaseFailure:
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_00555580.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()