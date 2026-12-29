# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00547f70 (unit_stop_send) in stock game.exe 1.14d.

    cd tools/emu && ./.venv/bin/python unit_stop_send.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00547f70

`FUN_00547f70` (its last instruction a `RET` at `0x548006`, the epilogue
restoring EDI, ESI and EBX; the gap map lists it as 151 bytes) sends one unit's
stop to the client. ECX is the unit and EDX the client record it forwards. From
`Disasm.java 0x547f70..0x54800b` on 2026-12-22:

    00547f7a  the byte at [unit+0xb0] into a slot of its own frame, then
              FUN_00621f20(unit) — ECX the unit and that same unit pushed as
              its one stack word — into a second slot; one byte is written in
              each slot and nothing above it
    00547f8f  [unit+0] compared signed: 2 goes to the direct branch, so do
              values above 3 and up to 5; everything else, negatives included,
              goes to the getter branch. The direct branch takes its two
              coordinates out of the path at [unit+0x2c] with no null check:
              EDI = *(path+0x10) and EAX = *(path+0xc). The getter branch
              tests that pointer first, answers EDI from FUN_00648900
              (`path_get_y`, its word at +6) when it is set and 0 when it is
              not, and answers EAX later from FUN_006488c0 (`path_get_x`, its
              word at +2), each under the same test
    00547fe5  seven words for FUN_0053b4b0 (`scmd_unit_stop`, `RET 0x1c`):
              0, the dword at [unit+0xc], 0x13, EAX, EDI, the +0xb0 slot and
              the helper's slot; the client record arrives in ECX with only its
              low byte replaced by 0xd (`MOV DL,0xd`, after those pushes)

Its one caller is `FUN_00580860` (unit_state_burst) at `0x580945`: bit 15 of
[unit+0xc4] takes ECX the unit and EDX its own client record into it, so the
record it receives is what `scmd_unit_stop` queues against. Both getters raise
an internal error on a null path (lines 0x692 and 0x69d, collision.md), which
is why the getter branch tests the pointer; the direct branch leaves that to
its callers, so a unit with no path faults there instead of asking.

## The oracle

The function writes no memory of its own beyond those two frame slots, so every
callee is hooked at its entry and records its registers and stack words: what
`FUN_00621f20` is handed in ECX and on the stack, which coordinates the getters
are asked for and in which order, and all seven words with both registers of
the stop. Each run starts by filling the stack under the entry point with a
known value, so the upper three bytes of the two frame slots show: only their
low byte is written and both pushed dwords carry that fill above it. A case
whose direct branch meets a null path faults on the read, and the model expects
the fault.

Nine fixed cases cover type 0 with a path, types 2, 4 and 5 on the direct
branch, types 7 and -10 past either bound of the test, a negative type with no
path, a direct branch with no path (the fault), the getter branch's lower bound
with an answer of one byte, and another client value in EDX; random cases draw
types from around both bounds, paths present or not, fixture bytes and the
helper's answer. `--mutation-check` plants twelve model defects and requires a
run to catch one: `type_two_alone_takes_the_direct_branch`,
`the_types_above_five_take_the_direct_branch`, `x_and_y_trade_slots`,
`the_direct_coordinates_come_from_another_pair_of_offsets`,
`the_x_question_comes_first`, `the_null_path_check_is_dropped`,
`the_stop_code_is_another_number`, `the_id_comes_from_another_field`,
`the_helper_answer_is_passed_whole`,
`the_unit_byte_slot_is_read_as_a_whole_dword`,
`the_call_arguments_are_zero_above_their_low_byte` and
`the_client_register_takes_the_packet_id`.

d2d has no counterpart of this function: sends belong to the netplay code, and
there is nothing here to port (not compared). Run it with `cd tools/emu &&
./.venv/bin/python unit_stop_send.py --exe /path/to/game.exe`.
"""
import argparse
import contextlib
import hashlib
import io
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x547F70            # unit_stop_send: ECX a unit, EDX the client record it forwards
HELPER = 0x621F20          # takes the unit in ECX and pushed as its one stack word; answers a byte here
GET_X = 0x6488C0           # path_get_x: the word at path +2, an internal error on a null path
GET_Y = 0x648900           # path_get_y: the word at path +6, the same on a null path
STOP = 0x53B4B0            # scmd_unit_stop: ECX the whole client value, EDX the packet id in its low byte, seven words, RET 0x1c
UNIT_SIZE = 0xC0           # the byte at +0xb0 sits inside it
PATH_SIZE = 0x40           # the direct branch reads +0xc and +0x10 out of it
ID_OFFSET = 0xC            # the unit id this function pushes
DIRTY = 0xDEADBEEF         # what a fixture is filled with before a case sets its fields
FRAME_FILL = 0xCACACACA    # what stands under the entry point: both frame slots keep it above their low byte
FRAME_WINDOW = 0x80        # bytes of that fill rewritten before every case
PACKET_ID = 0xD            # the byte `MOV DL,0xd` puts in EDX's low half; ECX keeps the whole client value
STOP_CODE = 0x13           # the third word scmd_unit_stop receives
CALL_LIMIT = 4000
FAULT = "fault"
FAULT_EIP = 0x547FB8       # the read through the null path at the direct branch


class CaseFailure(RuntimeError):
    """A run could not produce its events."""


def _u32(value):
    return value & 0xFFFFFFFF


def s32(value):
    plain = _u32(value)
    return plain - 0x1_0000_0000 if plain >> 31 else plain


class Rig:
    """Runs FUN_00547f70 on game.exe with each callee recorded."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.helper_answer = 0     # what FUN_00621f20 hands back this run
        self.get_x_answer = 0      # and the answers of the two coordinate getters
        self.get_y_answer = 0

    def install(self):
        machine = self.machine

        def helper(e):
            self.events.append(("helper", e.mu.reg_read(UC_X86_REG_ECX), machine.arg(0)))
            return self.helper_answer

        def getter(name, field):
            def hook(e):
                self.events.append((name, machine.arg(0)))
                return getattr(self, field)
            return hook

        def stop(e):
            words = tuple(machine.arg(index) for index in range(7))
            self.events.append(("stop", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX), words))
            return 0

        machine.hook(HELPER, helper, 1)
        machine.hook(GET_X, getter("get_x", "get_x_answer"), 1)
        machine.hook(GET_Y, getter("get_y", "get_y_answer"), 1)
        machine.hook(STOP, stop, 7)

    def write(self, case):
        """Put one case's fields where game.exe reads them."""
        machine = self.machine
        unit = case["unit"]
        for offset in range(0, UNIT_SIZE, 4):
            machine.w32(unit + offset, DIRTY)
        machine.w32(unit, case["kind"])
        machine.w32(unit + ID_OFFSET, case["id"])
        machine.w32(unit + 0x2C, case["path"] or 0)
        machine.w32(unit + 0xB0, case["unit_byte"])
        path = case["path"]
        if path:
            for offset in range(0, PATH_SIZE, 4):
                machine.w32(path + offset, DIRTY)
            machine.w32(path + 0xC, case["x_field"])
            machine.w32(path + 0x10, case["y_field"])

    def run(self, case):
        """Call the function over the fixture and hand back its events."""
        machine = self.machine
        entry = emu.STACK + emu.STACK_SIZE - 0x1000
        for offset in range(entry - FRAME_WINDOW, entry, 4):
            machine.w32(offset, FRAME_FILL)
        self.events.clear()
        self.helper_answer = case["helper_answer"]
        self.get_x_answer = case["get_x_answer"]
        self.get_y_answer = case["get_y_answer"]
        with contextlib.redirect_stdout(io.StringIO()):   # a fault is part of the claim, not news each run
            try:
                machine.call(FUNC, ecx=case["unit"], edx=case["client"], limit=CALL_LIMIT)
            except RuntimeError as err:
                at_fault = machine.mu.reg_read(emu.UC_X86_REG_EIP) == FAULT_EIP
                if not at_fault or list(self.events) != [("helper", case["unit"], case["unit"])]:
                    raise CaseFailure(f"unexpected fault: {err}") from None
                return FAULT                              # the direct branch reads through a null path
        if machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise CaseFailure(f"FUN_{FUNC:08x} did not return within the budget")
        return list(self.events)


def make_case(machine, rng):
    """One random case over types around both bounds of the test."""
    unit = _u32(machine.alloc(UNIT_SIZE))
    path = _u32(machine.alloc(PATH_SIZE)) if rng.random() < 0.7 else 0
    kind = rng.choice((rng.randrange(8), rng.choice((1, 2, 3, 4, 5, 6, 7)),
                       rng.choice((-1, -10, -0x8000)), rng.randrange(0xFFFFFFF0, 0xFFFFFFF6)))
    return {"unit": unit, "path": path, "kind": _u32(kind), "id": rng.getrandbits(32),
            "client": _u32(machine.alloc(0x20)), "unit_byte": rng.randrange(0x1_0000),
            "x_field": rng.getrandbits(32), "y_field": rng.getrandbits(32),
            "helper_answer": rng.choice((rng.getrandbits(32), rng.getrandbits(8))),
            "get_x_answer": rng.getrandbits(16), "get_y_answer": rng.getrandbits(16)}


def fixed_cases(machine):
    """Cases whose branch or field choice makes one model defect show."""
    first, second = _u32(machine.alloc(UNIT_SIZE)), _u32(machine.alloc(UNIT_SIZE))
    with_path, bare_path = _u32(machine.alloc(PATH_SIZE)), _u32(machine.alloc(PATH_SIZE))

    def case(**overrides):
        base = {"unit": first, "path": with_path, "kind": 0, "id": 0x1234_5678,
                "client": second, "unit_byte": 0x11, "x_field": 0xAA01, "y_field": 0xBB02,
                "helper_answer": 0xABCD_EF01, "get_x_answer": 0x0A0B, "get_y_answer": 0x0C0D}
        base.update(overrides)
        return base

    return [
        case(),                                                # a plain type: both getters asked for the path
        case(kind=2),                                          # the direct branch reads +0xc and +0x10
        case(kind=4, x_field=0x3F00, y_field=0x7C00),           # and so does a type above 3
        case(kind=5, id=0xFFFF_FFF0, unit_byte=0xFF),           # the bounds of both fields on that branch
        case(kind=7, path=bare_path),                           # past the upper bound: back to the getters
        case(kind=-10, path=None),                              # a negative type with no path asks nothing
        case(kind=2, path=None),                                # that branch on a null path reads page 0
        case(kind=3, id=7, helper_answer=0xFF),                 # the test's lower bound with an answer of one byte
        case(kind=-1, client=first + 0xF00),                    # another client value in EDX
    ]


def direct_branch(kind):
    """True for the [unit+0] values whose coordinates come straight out of a path."""
    signed = s32(kind)
    return signed == 2 or (signed > 3 and signed <= 5)


def model(machine, case, claim=None):
    """The expected events for one case: the three calls with what they are handed."""
    unit = case["unit"]
    path = case["path"]
    use_direct = direct_branch(case["kind"])
    if claim == "type_two_alone_takes_the_direct_branch":
        use_direct = s32(case["kind"]) == 2
    elif claim == "the_types_above_five_take_the_direct_branch":
        use_direct = s32(case["kind"]) > 3

    events = [("helper", unit, unit)]
    if path:
        names = () if use_direct else ("get_y", "get_x")
        if claim == "the_x_question_comes_first" and names:
            names = ("get_x", "get_y")
        events.extend((name, path) for name in names)
    elif use_direct:
        return FAULT                                   # the read at [0 + 0xc] is past the mapped page 0
    elif claim == "the_null_path_check_is_dropped":
        events.extend((("get_y", 0), ("get_x", 0)))

    helper_word = (FRAME_FILL & 0xFFFFFF00) | (_u32(case["helper_answer"]) & 0xFF)
    byte_word = (FRAME_FILL & 0xFFFFFF00) | (machine.read(unit + 0xB0, 1)[0])
    if claim == "the_helper_answer_is_passed_whole":
        helper_word = _u32(case["helper_answer"])
    if claim == "the_unit_byte_slot_is_read_as_a_whole_dword":
        byte_word = machine.r32(unit + 0xB0)
    if claim == "the_call_arguments_are_zero_above_their_low_byte":
        helper_word &= 0xFF
        byte_word &= 0xFF

    if use_direct:
        x_offset, y_offset = 0xC, 0x10
        if claim == "the_direct_coordinates_come_from_another_pair_of_offsets":
            x_offset, y_offset = 0x18, 0x1C
        path_word = machine.r32(unit + 0x2C)
        x_value, y_value = machine.r32(path_word + x_offset), machine.r32(path_word + y_offset)
    elif not path:
        x_value, y_value = 0, 0
    else:
        x_value, y_value = _u32(case["get_x_answer"]), _u32(case["get_y_answer"])
        if claim == "x_and_y_trade_slots":
            x_value, y_value = y_value, x_value

    code = STOP_CODE if claim != "the_stop_code_is_another_number" else 0x14
    ident = machine.r32(unit + ID_OFFSET)
    if claim == "the_id_comes_from_another_field":
        ident = machine.r32(unit + ID_OFFSET + 4)
    client = _u32(case["client"])               # `MOV DL,0xd` runs before `MOV ECX,EBX`, so it stays whole
    if claim == "the_client_register_takes_the_packet_id":
        client = client & 0xFFFFFF00 | PACKET_ID
    register = (FRAME_FILL & 0xFFFFFF00) | PACKET_ID      # EDX is the +0xb0 slot with its low byte replaced
    events.append(("stop", client, register,
                   (0, ident, code, x_value, y_value, byte_word, helper_word)))
    return events


def check(machine, rig, case, claim):
    """Runs one case and returns a description of the difference, or None."""
    rig.write(case)
    want = model(machine, case, claim)
    got = rig.run(case)
    if got == FAULT:
        return None if want == FAULT else f"the run faulted where the model expected {want}"
    if want == FAULT:
        return f"the model expected a fault and got {got}"
    if got != want:
        return f"type={s32(case['kind'])} path={'set' if case['path'] else 'null'}: events {got} != expected {want}"
    return None


MUTATIONS = ("type_two_alone_takes_the_direct_branch", "the_types_above_five_take_the_direct_branch",
             "x_and_y_trade_slots", "the_direct_coordinates_come_from_another_pair_of_offsets",
             "the_x_question_comes_first", "the_null_path_check_is_dropped",
             "the_stop_code_is_another_number", "the_id_comes_from_another_field",
             "the_helper_answer_is_passed_whole", "the_unit_byte_slot_is_read_as_a_whole_dword",
             "the_call_arguments_are_zero_above_their_low_byte",
             "the_client_register_takes_the_packet_id")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=20261222)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")

    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rig.install()
    fixed = fixed_cases(machine)
    cases = list(fixed)
    rng = random.Random(args.seed)
    while len(cases) < args.count:
        cases.append(make_case(machine, rng))

    def run(claim):
        for index, case in enumerate(cases):
            try:
                difference = check(machine, rig, case, claim)
            except CaseFailure as err:
                return f"case {index}: {err}"
            if difference:
                return f"case {index}: {difference}"
        return None

    difference = run(None)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} (unit_stop_send, {len(fixed)} of them fixed)")

    if not args.mutation_check:
        return
    for mutation in MUTATIONS:
        caught = run(mutation)
        if not caught:
            raise SystemExit(f"FAIL mutation {mutation} was not caught")
        print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:150]}")
    print(f"ok: {len(MUTATIONS)} mutations for FUN_{FUNC:08x}")


if __name__ == "__main__":
    main()