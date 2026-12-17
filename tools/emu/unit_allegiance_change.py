# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00463c00 (unit_allegiance_change) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python unit_allegiance_change.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00463c00

FUN_00463c00 applies a monster's allegiance-byte change (collision.md batch
22: "fastcall ECX unit, DL old byte, stack new byte popped by RET 4"). Both
bytes are zero-extended before use. A null unit, a unit whose type word is not
1 (not a monster), or equal bytes return without further calls; otherwise the
room of FUN_00620bb0 (unit_room) must be non-null. New == 2 then calls the
increase FUN_00619ee0 and old == 2 the decrease FUN_00619f20 on that room, and
unit_path_repattern (FUN_00649ca0) runs on the unit whenever a room is present —
even when neither byte is 2. Value 2 of the allegiance byte maintains the
per-room allied-monster counter, and the collision width refreshes on each change
that passes the gates. The only caller is state_stat_apply (FUN_004d9d70) for
stat 0xac, alignment (state-stat-apply.md). The oracle hooks the four callees,
scripts the room and the repattern answer, and checks the call log with its
arguments, the returned EAX, the post-call ESP after `ret 4` and the incoming
EBX/ESI/EDI sentinels; six planted defects — type gate dropped, equality gate
dropped, a null room treated as present, the counter branches swapped, the
repattern skipped when neither byte is 2 and a wrong final answer — each diverge
on a fixed case. Checks game.exe only; d2d has no client-side counterpart here.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EBX, UC_X86_REG_EDI
from unicorn.x86_const import UC_X86_REG_ESI, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x463C00
ROOM_GETTER = 0x620BB0          # unit_room, names.tsv
COUNTER_UP = 0x619EE0           # the decompile's increase name (collision.md)
COUNTER_DOWN = 0x619F20         # the decompile's decrease name
REPATH = 0x649CA0               # unit_path_repattern, names.tsv
MASK32 = 0xFFFFFFFF
UNIT_TYPE_MONSTER = 1
ALIGNMENT_TWO = 2               # collision.md: value 2 of the allegiance byte
ROOM_SENTINEL = 0x4A5B4C5D      # a fake room pointer value
REPATH_RESULT = 0x5EEDFA11      # what unit_path_repattern's answer is scripted to
UP_ANSWER, DOWN_ANSWER = 0x1234ABCD, 0xDEADBEE7
EBX_IN, ESI_IN, EDI_IN = 0x0BADC0DE, 0xF1F2F3F4, 0xFEEDFACE

MUTATIONS = ("type_gate_dropped", "equality_gate_dropped", "null_room_continues",
             "counter_branches_swapped", "repath_skipped_without_two", "final_answer_zeroed")

mutation = None


class CaseFailure(Exception):
    pass


def fixed_cases():
    """The gate combinations plus byte-truncation cases."""
    return [
        {"unit": True, "kind": 1, "old": 5, "new": 2},             # increase + repath
        {"unit": True, "kind": 1, "old": 2, "new": 3},             # decrease + repath
        {"unit": True, "kind": 1, "old": 3, "new": 4},             # neither: repath only
        {"unit": True, "kind": 0, "old": 2, "new": 3},             # not a monster
        {"unit": False, "kind": 1, "old": 2, "new": 3},            # null unit
        {"unit": True, "kind": 1, "old": 7, "new": 7},             # equal bytes
        {"unit": True, "kind": 1, "old": 0x1FE, "new": 0x1FE},     # equal with high garbage
        {"unit": True, "kind": 1, "old": 0x105, "new": 0x205},     # equal low bytes, different high bits
        {"unit": True, "kind": 1, "room_null": True, "old": 2, "new": 3},
        {"unit": True, "kind": 1, "old": 0x105, "new": 0x202},     # truncation: 5 -> 2
    ]


def random_case(rnd):
    """A case with random gates and byte garbage in the high halves."""
    old = rnd.choice([rnd.getrandbits(8), rnd.getrandbits(32)])
    new = rnd.choice([rnd.getrandbits(8), rnd.getrandbits(32)])
    return {"unit": rnd.random() < 0.9, "kind": rnd.choice([1, 0, 2]),
            "room_null": rnd.random() < 0.15, "old": old, "new": new}


def model(case, unit):
    """The (calls, answer) the code should produce for one case."""
    old, new = case["old"] & 0xFF, case["new"] & 0xFF
    if not case["unit"]:
        return [], 0
    if case["kind"] != UNIT_TYPE_MONSTER and mutation != "type_gate_dropped":
        return [], 0
    if old == new and mutation != "equality_gate_dropped":
        return [], 0
    room = 0 if case.get("room_null") else ROOM_SENTINEL
    calls = [("room", unit)]
    if not room and mutation != "null_room_continues":
        return calls, 0
    up = new == ALIGNMENT_TWO and old != ALIGNMENT_TWO
    down = old == ALIGNMENT_TWO and new != ALIGNMENT_TWO
    if mutation == "counter_branches_swapped":
        up, down = down, up
    if up:
        calls.append(("up", room))
    elif down:
        calls.append(("down", room))
    if (not up and not down) and mutation == "repath_skipped_without_two":
        return calls, 0
    calls.append(("repath", unit))
    return calls, 0 if mutation == "final_answer_zeroed" else REPATH_RESULT


def check_one(machine, state, case):
    """Run one case and compare the game with the model; raises on a mismatch."""
    state["log"].clear()
    state["room_null"] = case.get("room_null", False)
    unit = state["unit_buf"] if case["unit"] else 0
    machine.w32(state["unit_buf"], case["kind"])
    got = machine.call(FUNC, case["new"], ecx=unit, edx=case["old"], limit=2000,
                       regs={"ebx": EBX_IN, "esi": ESI_IN, "edi": EDI_IN}) & MASK32
    calls, answer = model(case, unit)
    if state["log"] != calls:
        raise CaseFailure(f"case {case!r}: callee calls {state['log']}, model {calls}")
    if got != answer:
        raise CaseFailure(f"case {case!r}: game.exe answered {got:#x}, model {answer:#x}")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
        raise CaseFailure(f"case {case!r}: post-call ESP {esp:#x}")
    for register, sentinel in ((UC_X86_REG_EBX, EBX_IN), (UC_X86_REG_ESI, ESI_IN), (UC_X86_REG_EDI, EDI_IN)):
        actual = machine.mu.reg_read(register)
        if actual != sentinel:
            raise CaseFailure(f"case {case!r}: callee-saved register left at {actual:#x}")


def check(machine, count):
    """Run the fixed cases and random padding up to count; returns the case count."""
    state = {"log": [], "room_null": False}

    def room(_emu):
        """unit_room: log the unit word and answer a fake room or null."""
        state["log"].append(("room", _emu.arg(0)))
        return 0 if state["room_null"] else ROOM_SENTINEL

    def counter_up(_emu):
        """The increase: log the room word; returns its scripted answer."""
        state["log"].append(("up", _emu.arg(0)))
        return UP_ANSWER

    def counter_down(_emu):
        """The decrease: log the room word; returns its scripted answer."""
        state["log"].append(("down", _emu.arg(0)))
        return DOWN_ANSWER

    def repath(_emu):
        """unit_path_repattern: log the unit word; returns its scripted answer."""
        state["log"].append(("repath", _emu.arg(0)))
        return REPATH_RESULT

    state["unit_buf"] = machine.alloc(8)
    machine.hook(ROOM_GETTER, room, 1)
    machine.hook(COUNTER_UP, counter_up, 1)
    machine.hook(COUNTER_DOWN, counter_down, 1)
    machine.hook(REPATH, repath, 1)
    rnd = random.Random(20261217)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rnd))
    for entry in cases:
        check_one(machine, state, entry)
    return len(cases)


def main():
    """Parse the arguments, verify the exe and run (with --mutation-check, then each defect)."""
    global mutation
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.exe is None:
        env = os.environ.get("D2_GAME_EXE")
        args.exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    count = max(args.count, len(fixed_cases()))
    if hashlib.sha256(args.exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit("requires stock game.exe 1.14d (1.14.3.71)")
    print(f"ok: {check(emu.Emu(str(args.exe)), count)} cases for FUN_00463c00 unit_allegiance_change")
    if args.mutation_check:
        for name in MUTATIONS:
            mutation = name
            try:
                check(emu.Emu(str(args.exe)), count)
            except CaseFailure as err:
                print(f"caught: {name} ({err})")
            else:
                print(f"NOT CAUGHT: {name}")
                raise SystemExit(1)


if __name__ == "__main__":
    main()