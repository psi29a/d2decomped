# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00467310 (cursor_between) in stock game.exe 1.14d.

    cd tools/emu && ./.venv/bin/python cursor_between.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00467310

`FUN_00467310` (`0x467310..0x4673b3`, one stack word and a unit in `ESI`; `RET 0x4`; the
twin of `cursor_not_between`, listed under frontier-ring.md) answers whether one unit
stands between two others as far as the cursor's pick is concerned. Read from
`Disasm.java 0x467310..0x4673c0` on 2026-12-23:

    00467316  ESI null, or its word at +0x10 clear, goes on; a unit with that word set
              answers 0 without another call (JZ / JNZ)
    00467326  FUN_00621b30(ESI), whose answer is kept in EDI across the calls below
    0046732d  FUN_00463dd0, the client player: its pair from FUN_00620870 into
              [EBP-0x8]/[EBP-0x4], or two zeroes into those words when it is null
    00467355  ESI's own pair into [EBP-0x18]/[EBP-0x14], then the stack unit's into
              [EBP-0x10]/[EBP-0xc]; each writes x at +0 and y at +4 (unit_pos)
    00467367  byte 1 at [EDI+0x13c] takes the y words, anything else the x words
    0046738a  1 when ESI's word lies strictly between the stack unit's and the client
              player's read as unsigned words, 0 for an endpoint equal or a word outside

The guard on `ESI` is the whole of the early exit: a null `ESI` reaches `FUN_00620870`,
which game.exe asserts inside (id 0x7ca) but which this oracle hooks, so a case may pass one.

## The oracle

Its three callees are hooked: `FUN_00621b30` hands back a fixture record whose byte at
`+0x13c` and its neighbour at `+0x13d` the case sets, `FUN_00463dd0` hands back a fixture
player or 0, and `FUN_00620870` writes the coordinates the case gave that unit. Every call
is recorded with the argument it was handed, and the answer diffed against a model that
transcribes those instructions. Twelve defects are planted in that model and each has to be
caught: `the_guard_takes_a_null_unit_too`, `the_guard_reads_another_offset`,
`the_row_flag_byte_comes_from_another_offset`, `the_coordinate_switch_is_inverted`,
`the_middle_is_the_stack_unit`, `the_middle_is_the_player`,
`the_strict_test_takes_an_equal_word`, `the_null_player_takes_the_stack_unit_pair`,
`the_call_order_puts_the_player_last`,
`the_position_call_of_the_flagged_unit_is_missing`,
`the_getter_is_asked_after_the_positions` and `the_flagged_unit_guard_is_dropped`.

Nine fixed cases cover the guard set and clear, a null `ESI`, two record bytes that differ
in what they say with the two axes ordering their words differently, two units on one word,
coordinates whose middle differs, no client player and a case where a pair of its own would
change the answer. Random cases draw those shapes: 1000 by default and
`--seed 7 --count 4000`.

Run it with `cd tools/emu && ./.venv/bin/python cursor_between.py --exe /path/to/game.exe`;
d2d picks the unit under the cursor in the same place, so this word is what to compare a
port of that row against.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x467310            # cursor_between: ESI a unit, one stack word another, RET 0x4
RECORD_GETTER = 0x621B30   # the flagged unit's record; its byte at +0x13c picks an axis
CLIENT_PLAYER = 0x463DD0  # 0 answers no player
POSITION = 0x620870        # unit_pos(unit, out x y)
RECORD_FLAG_AT = 0x13C     # and its neighbour, for the defect that reads it instead
RECORD_NEIGHBOUR_AT = 0x13D
UNIT_GUARD = 0x10          # a set word here answers 0 before anything is called
UNIT_OTHER_WORD = 0xC      # a word beside it, for the defect that guards on this one
UNIT_BLOCK = 0x40
CALL_LIMIT = 20_000


class CaseFailure(RuntimeError):
    """A run could not produce its answer."""


class Rig:
    """Runs FUN_00467310 with its three callees answered from a fixture."""

    def __init__(self, machine):
        self.machine = machine
        self.calls = []
        self.record = 0
        self.player = 0
        self.coordinates = {}

    def install(self):
        machine = self.machine
        machine.hook(RECORD_GETTER, lambda e: self.getter(e), 1)
        machine.hook(CLIENT_PLAYER, lambda e: self.player_call(), 0)
        machine.hook(POSITION, lambda e: self.position(e), 2)

    def getter(self, e):
        self.calls.append((RECORD_GETTER, e.arg(0)))
        return self.record

    def player_call(self):
        self.calls.append((CLIENT_PLAYER, 0))
        return self.player

    def position(self, e):
        unit, out = e.arg(0), e.arg(1)
        x, y = self.coordinates.get(unit, (0, 0))
        e.w32(out, x)
        e.w32(out + 4, y)
        self.calls.append((POSITION, unit))
        return x


def build(machine, case):
    """Gives a case its units, their words and the fixture record."""
    esi = machine.alloc(UNIT_BLOCK) if case["esi"] else 0
    stack = machine.alloc(UNIT_BLOCK)
    player = machine.alloc(UNIT_BLOCK) if case["player"] else 0
    for unit in (unit for unit in (esi, stack) if unit):
        machine.w32(unit + UNIT_GUARD, case["guard_word"])
        machine.w32(unit + UNIT_OTHER_WORD, 0x77)

    record = machine.alloc(0x200)
    machine.mu.mem_write(record + RECORD_FLAG_AT, bytes([case["record_byte"]]))
    machine.mu.mem_write(record + RECORD_NEIGHBOUR_AT, bytes([case["neighbour_byte"]]))

    coordinates = {}
    for unit, pair in ((esi, case["esi_pair"]), (stack, case["stack_pair"]),
                       (player, case["player_pair"])):
        if unit:
            coordinates[unit] = pair
    return {"esi": esi, "stack": stack, "player": player, "record": record,
            "coordinates": coordinates}


def model(machine, built, case, claim=None):
    """The calls and the answer this reading says the function produces."""
    guard_at = UNIT_OTHER_WORD if claim == "the_guard_reads_another_offset" else UNIT_GUARD
    guard_set = bool(built["esi"]) and bool(machine.r32(built["esi"] + guard_at))
    takes_a_null_too = claim == "the_guard_takes_a_null_unit_too"
    stops_before_calls = guard_set or (takes_a_null_too and not built["esi"])
    if claim != "the_flagged_unit_guard_is_dropped" and stops_before_calls:
        return [], 0                     # a unit whose guard word is set answers before calls

    getter_call = (RECORD_GETTER, built["esi"])
    late_getter = claim == "the_getter_is_asked_after_the_positions"

    flag_at = RECORD_NEIGHBOUR_AT \
        if claim == "the_row_flag_byte_comes_from_another_offset" else RECORD_FLAG_AT
    takes_y = machine.read(built["record"] + flag_at, 1)[0] == 1
    axis = (not takes_y) if claim == "the_coordinate_switch_is_inverted" else int(takes_y)

    def pair(unit):
        return built["coordinates"].get(unit, (0, 0))

    player_calls = [(CLIENT_PLAYER, 0)]          # asked whatever the answer is
    if built["player"]:
        player_calls.append((POSITION, built["player"]))
        player_word = pair(built["player"])[axis]
    elif claim == "the_null_player_takes_the_stack_unit_pair":
        player_word = pair(built["stack"])[axis]   # the zeroes read as another unit's pair
    else:
        player_word = 0                          # the two zeroes that branch writes

    middle_unit = {"the_middle_is_the_stack_unit": built["stack"],
                   "the_middle_is_the_player": built["player"]}.get(claim, built["esi"])
    under_test = pair(middle_unit)[axis]

    ends = sorted((pair(built["stack"])[axis], player_word))
    if claim == "the_strict_test_takes_an_equal_word":
        answer = int(ends[0] <= under_test <= ends[1])
    else:
        answer = int(ends[0] < under_test < ends[1])

    position_calls = [(POSITION, built["esi"]), (POSITION, built["stack"])]
    if claim == "the_position_call_of_the_flagged_unit_is_missing":
        position_calls = position_calls[1:]
    ordered = [getter_call] + player_calls + position_calls
    if late_getter:
        ordered.remove(getter_call)
        ordered.append(getter_call)
    if claim == "the_call_order_puts_the_player_last":
        ordered = [getter_call] + position_calls + player_calls
    return ordered, answer


def check(machine, rig, built, case, claim):
    """Runs one case and diffs its call list and answer against the model."""
    rig.record = built["record"]
    rig.player = built["player"]
    rig.coordinates = built["coordinates"]
    rig.calls.clear()
    answer = machine.call(FUNC, built["stack"], regs={"esi": built["esi"]}, limit=CALL_LIMIT)
    if machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"FUN_{FUNC:08x} did not return within the budget")

    want_calls, want_answer = model(machine, built, case, claim)
    if answer != want_answer:
        return (f"guard={case['guard_word']:#x} flag={case['record_byte']:#x}: "
                f"the answer is {answer:#x} where the model says {want_answer:#x}")
    if rig.calls != want_calls:
        position = next((index for index in range(max(len(want_calls), len(rig.calls)))
                         if index >= len(want_calls) or index >= len(rig.calls)
                         or want_calls[index] != rig.calls[index]), 0)
        return (f"guard={case['guard_word']:#x} flag={case['record_byte']:#x}: "
                f"call {position} is {fmt(rig.calls[position] if position < len(rig.calls) else None)} "
                f"where the model says "
                f"{fmt(want_calls[position] if position < len(want_calls) else None)}")
    return None


def fmt(call):
    if call is None:
        return "none"
    name, argument = call
    return f"{name:#x}({argument:#x})"


MUTATIONS = ("the_guard_takes_a_null_unit_too", "the_guard_reads_another_offset",
             "the_row_flag_byte_comes_from_another_offset", "the_coordinate_switch_is_inverted",
             "the_middle_is_the_stack_unit", "the_middle_is_the_player",
             "the_strict_test_takes_an_equal_word",
             "the_null_player_takes_the_stack_unit_pair",
             "the_call_order_puts_the_player_last",
             "the_position_call_of_the_flagged_unit_is_missing",
             "the_getter_is_asked_after_the_positions", "the_flagged_unit_guard_is_dropped")


def make_case(rng):
    def words():
        return (rng.choice((0, 1, 2, 3, 8, 0x7FFF_FFFF, 0x8000_0000, 0xFFFF_FFFE, 0xFFFF_FFFF)),
                rng.choice((0, 1, 2, 3, 8, 0x7FFF_FFFF, 0x8000_0000, 0xFFFF_FFFE, 0xFFFF_FFFF)))

    return {"esi": rng.random() < 0.9, "player": rng.random() < 0.85,
            "record_byte": rng.choice((0, 1, 1, 2)), "neighbour_byte": rng.choice((0, 1, 2)),
            "esi_pair": words(), "stack_pair": words(), "player_pair": words(),
            "guard_word": rng.choice((0, 0, 0, 0x11))}


def fixed_cases():
    """Cases whose coordinates or record bytes make one model defect show."""

    def case(**overrides):
        base = {"esi": True, "player": True, "record_byte": 0, "neighbour_byte": 0,
                "esi_pair": (7, 8), "stack_pair": (3, 4), "player_pair": (11, 12),
                "guard_word": 0}
        base.update(overrides)
        return base

    return [
        case(),                                                          # ESI between: 1
        case(esi_pair=(3, 8)),                                           # an endpoint equal
        case(stack_pair=(7, 4)),                                         # outside both ends
        case(record_byte=1, neighbour_byte=0, esi_pair=(2, 50),          # the two axes differ
             stack_pair=(3, 4), player_pair=(11, 60)),
        case(record_byte=1),                                             # the y words take over
        case(player=False, esi_pair=(2, 8)),                             # no client player
        case(esi_pair=(5, 8), stack_pair=(3, 4), player_pair=(11, 12)),   # another middle
        case(guard_word=0x11),                                           # the guard set
        case(esi=False),                                                 # a null ESI
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=20261223)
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

    def build_case(overrides):
        case = dict(overrides)
        return case, build(machine, case)

    fixed = [build_case(case) for case in fixed_cases()]
    cases = list(fixed)
    rng = random.Random(args.seed)
    while len(cases) < args.count:
        cases.append(build_case(make_case(rng)))

    def run(claim):
        for index, (case, built) in enumerate(cases):
            try:
                difference = check(machine, rig, built, case, claim)
            except CaseFailure as err:
                return f"case {index}: {err}"
            if difference:
                return f"case {index}: {difference}"
        return None

    difference = run(None)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} (cursor_between, "
          f"{len(fixed)} of them fixed)")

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