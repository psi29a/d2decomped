# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005aa5b0 (ring_target_pick) in stock game.exe 1.14d.

    cd tools/emu && ./.venv/bin/python ring_target_pick.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005aa5b0

`FUN_005AA5B0` (`0x5AA5B0..0x5AA64A`, a `RET 0x4`; the gap map lists it as 157
bytes) takes a missile in EAX and one stack word, and picks a target around it. The
missile's row is what gates the run. From `Disasm.java 0x5AA5B0..0x5AA650` on
2026-12-23:

    005aa5b8  a null missile answers 1 at once
    005aa5ba  its row id (`+0x4`) signed below zero answers 1, as does an id above
              the count at [[DAT_00744304]+0xb6c] (`JGE`), and a zero record does too;
              the record is `[[DAT_00744304]+0xb64] + id * 0x1a4`, the Missiles.txt
              stride quake_decal_scatter uses against the same two words
    005aa5ea  the row's `+0x3c` goes into EBX, and FUN_0064a730 runs with the data
              tables pointer still in ECX and the missile as its stack word; a byte
              with bit 2 of that answer (`TEST AL,0x4`) answers 1
    005aa608  FUN_00552fd0 then runs on the stack word (ECX) and the missile (EDX),
              and an answer of zero answers 1 (`LEA EAX,[EDI + 0x1]`)
    005aa626  otherwise the missile's two coordinates come from FUN_0045ae20 and
              FUN_0045adf0, and FUN_0056bd10 runs with the stack word in ECX, that
              answer in EDX and six words — x, y, the row's `+0x3c`, 3, -1 and 0
    005aa63f  its answer goes as the one stack word of FUN_005aa460 (d2d_rules_ring_pick)
              and the run answers 0 whatever came of it

`XrefsTo 0x5aa5b0` lists one call site, `0x5aa6e8` in `FUN_005aa650`, which passes a
unit as that stack word and turns a zero answer into 4. names.tsv:2944 has it as "a
target in a ring around the unit (d2d_rules_ring_pick, FUN_005aa460, FUN_0064a730)",
and unnamed-frontier.md:330 repeats that from its calls. Which of those gates stops
the run, and what the pick is handed, is what this reads.

## The oracle

Every callee is hooked at its entry: the row getter answers from the case, the two
coordinate getters record which missile they were given, the bound-unit resolver
records both registers, the target pick records ECX, EDX and its six words, and the
ring pick records what it was handed. The observables are therefore the ordered calls
with their arguments and the answer over a case's missile, row count, flag byte, bound
answer, coordinates and stack word. Nine fixed cases cover a null missile, a negative
row id, an id above the count, the count read from the word beside it, the flag bit set
and another bit set instead, a resolver that answers nothing, two full runs — one on the first row past the null
one, whose marker shows which record it was read from, and one where only one of the
two coordinate getters has anything to answer. Random cases draw all of those. `--mutation-check` plants twelve model defects and
requires a run to catch one: `the_negative_row_is_taken`,
`the_row_count_comes_from_another_word`, `the_row_base_comes_from_another_field`,
`the_row_stride_is_four_bytes`, `the_flag_mask_is_another_bit`,
`the_bound_call_takes_the_other_two_registers`, `a_null_bound_still_picks`,
`the_pick_handed_the_bound_answer_in_ecx`,
`the_pick_words_carry_the_getter_answers_swapped`,
`the_pick_words_use_the_holder_for_the_row_field`, `the_ring_call_handed_another_word`
and `the_finish_answers_one`.

d2d has its own ring pick (`components/rules/`, names.tsv lists `d2d_rules_ring_pick`)
but nothing of these gates is ported: the original stops a run when a missile's row or
its bound unit is missing (not compared). Run it with `cd tools/emu && ./.venv/bin/python
ring_target_pick.py --exe /path/to/game.exe`.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5AA5B0            # ring_target_pick: EAX a missile, one stack word, RET 4
ROW_GETTER = 0x64A730      # the row's flag byte: the data tables in ECX, the missile as its word
BOUND_UNIT = 0x552FD0      # the bound-unit resolver: ECX the stack word, EDX the missile
POSITION_Y = 0x45AE20      # the missile's y, ECX the missile (blaze_state_missile_trigger.md)
POSITION_X = 0x45ADF0      # and its x
TARGET_PICK = 0x56BD10     # the target pick: ECX the stack word, EDX the bound unit, six words
RING_PICK = 0x5AA460       # d2d_rules_ring_pick: one stack word
DATA_TABLES = 0x744304     # DAT_00744304: the tables pointer whose +0xb64/+0xb6c gate the row
ROW_STRIDE = 0x1A4         # a Missiles.txt row
ROW_COUNT_WORD = 0xB6C     # how many rows there are
BEYOND_WORD = 0xB70        # the word after it, read by nothing here but kept for a defect
ROW_BASE_WORD = 0xB64      # and where they start
NEIGHBOUR_WORD = 0xB68     # the word beside it, read by nothing here but kept for a defect
FLAG_MASK = 0x4            # the bit of that answer that stops the run
PICK_WORDS = 3             # the constant third word after the row's field
ROW_FIELD = 0x3C           # the row field handed the pick as its third word
NEGATIVE_ONE = 0xFFFF_FFFF # the -1 word of that pick call
PAD_ROWS = 4               # record rows either side, so a negative id still reads one
CALL_LIMIT = 4000


def _u32(value):
    return value & 0xFFFFFFFF


def s32(value):
    plain = _u32(value)
    return plain - 0x1_0000_0000 if plain >> 31 else plain


class Rig:
    """Runs FUN_005aa5b0 on game.exe with each callee recorded."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.flags = 0                 # what the row getter answers this run
        self.bound = 0                 # and what the bound-unit resolver answers
        self.position = {}             # what each coordinate getter answers this run
        self.pick = 0                  # the target pick's answer

    def install(self):
        machine = self.machine

        def row_getter(e):
            self.events.append(("flags", e.mu.reg_read(emu.UC_X86_REG_ECX), machine.arg(0)))
            return self.flags

        def bound_unit(e):
            self.events.append(("bound", e.mu.reg_read(emu.UC_X86_REG_ECX),
                                e.mu.reg_read(emu.UC_X86_REG_EDX)))
            return self.bound

        def position(name):
            def handler(e):
                self.events.append(("position", name, e.mu.reg_read(emu.UC_X86_REG_ECX)))
                return _u32(self.position[name])
            return handler

        def target_pick(e):
            words = tuple(machine.arg(index) for index in range(6))
            self.events.append(("pick", e.mu.reg_read(emu.UC_X86_REG_ECX),
                                e.mu.reg_read(emu.UC_X86_REG_EDX), words))
            return self.pick

        def ring_pick(e):
            self.events.append(("ring", e.mu.reg_read(emu.UC_X86_REG_ECX),
                                e.mu.reg_read(emu.UC_X86_REG_EDX), machine.arg(0)))
            return 1

        machine.hook(ROW_GETTER, row_getter, 1)
        machine.hook(BOUND_UNIT, bound_unit, 0)
        machine.hook(POSITION_Y, position("y"), 0)
        machine.hook(POSITION_X, position("x"), 0)
        machine.hook(TARGET_PICK, target_pick, 6)
        machine.hook(RING_PICK, ring_pick, 1)


class World:
    """The tables and the record rows one case builds, in game.exe."""

    def __init__(self, machine, case):
        rows = case["count"] + 2 * PAD_ROWS + 2
        self.block = machine.alloc(rows * ROW_STRIDE, zero=False)
        for index in range(rows):
            marker = _u32(0xC0DE_0000 + (index - PAD_ROWS) * 0x11)
            block_at = self.block + index * ROW_STRIDE
            machine.mu.mem_write(block_at, (struct.pack("<I", marker) * ROW_STRIDE))
        self.base = self.block + PAD_ROWS * ROW_STRIDE

        self.tables = machine.alloc(ROW_BASE_WORD + 0x10)
        machine.w32(self.tables + ROW_BASE_WORD, _u32(self.base))
        machine.w32(self.tables + NEIGHBOUR_WORD, _u32(self.base - ROW_STRIDE))
        machine.w32(self.tables + ROW_COUNT_WORD, _u32(case["count"]))
        machine.w32(self.tables + BEYOND_WORD, _u32(case.get("count_beyond", case["count"])))
        machine.w32(DATA_TABLES, _u32(self.tables))

        self.missile = 0 if case["row_id"] is None else machine.alloc(0x40)
        if self.missile:
            machine.w32(self.missile + 0x4, _u32(case["row_id"]))


def mark_at(world, address):
    """What a read of this block gives at an address: the marker of the row covering it."""
    index = (address - world.block) // ROW_STRIDE
    return _u32(0xC0DE_0000 + (index - PAD_ROWS) * 0x11)


def walk(world, case, claim=None):
    """The ordered calls with what they are handed, and the answer.

    A model defect is applied to one of those; `claim` names it or is none.
    """
    events = []
    row = case["row_id"]
    negative_taken = claim == "the_negative_row_is_taken"
    if world.missile and (s32(row) >= 0 or negative_taken):
        word = BEYOND_WORD if claim == "the_row_count_comes_from_another_word" else ROW_COUNT_WORD
        count = s32(case.get("count_beyond", case["count"]) if word == BEYOND_WORD else case["count"])
        id_signed = s32(row)
        if id_signed < count:
            base = world.base - ROW_STRIDE if claim == "the_row_base_comes_from_another_field" \
                else world.base
            stride = 4 if claim == "the_row_stride_is_four_bytes" else ROW_STRIDE
            record = _u32(base + id_signed * stride)
            row_field = mark_at(world, record + ROW_FIELD)

            events.append(("flags", world.tables, world.missile))
            mask = 0x8 if claim == "the_flag_mask_is_another_bit" else FLAG_MASK
            if not (case["flags"] & mask):
                stack_word = (_u32(world.missile)
                              if claim == "the_bound_call_takes_the_other_two_registers"
                              else _u32(case["stack_word"]))
                events.append(("bound", stack_word, _u32(world.missile)))
                bound = case["bound"]
                if bound or claim == "a_null_bound_still_picks":
                    # the last word pushed before that call is FUN_0045adf0's answer, so x goes first
                    along, across = _u32(case["position"]["x"]), _u32(case["position"]["y"])
                    if claim == "the_pick_words_carry_the_getter_answers_swapped":
                        along, across = across, along
                    field = world.missile if claim == "the_pick_words_use_the_holder_for_the_row_field" \
                        else row_field
                    pick_ecx = bound if claim == "the_pick_handed_the_bound_answer_in_ecx" \
                        else case["stack_word"]
                    events.append(("position", "y", world.missile))
                    events.append(("position", "x", world.missile))
                    events.append(("pick", pick_ecx, bound,
                                   (along, across, _u32(field), PICK_WORDS, NEGATIVE_ONE, 0)))
                    handed = (case["pick"] if claim != "the_ring_call_handed_another_word" else along)
                    events.append(("ring", case["stack_word"], bound, handed))
                    return events, (1 if claim == "the_finish_answers_one" else 0)
    return events, 1


def make_case(rng):
    count = rng.randrange(6)
    row_id = None if rng.random() < 0.08 else rng.choice((rng.randrange(count + 2), -1, -2, count, count + 1))
    return {"row_id": row_id, "count": count, "flags": rng.choice((0, 4, 8, 0x44, 0xF7)),
            "bound": rng.choice((0, 0x3C00_0000 + rng.randrange(8), 1)),
            "position": {"x": rng.choice((0, rng.randrange(0x40), 0xFFFF_FFC0)),
                         "y": rng.choice((0, rng.randrange(0x40)))},
            "pick": rng.choice((0, 0x4C00_0000 + rng.randrange(8))),
            "stack_word": 0x2C00_0000 + rng.randrange(8)}


def fixed_cases():
    """Cases whose arguments make one model defect show."""

    def case(**overrides):
        base = {"row_id": 0, "count": 1, "flags": 0, "bound": 0x3C00_0000,
                "position": {"x": 0x11, "y": 0x22}, "pick": 0x4C00_0000, "stack_word": 0x2C00_0000}
        base.update(overrides)
        return base

    return [
        case(row_id=None),                            # a null missile answers before anything runs
        case(row_id=-1, count=4),                     # a negative row id
        case(row_id=5, count=3),                      # an id above the count
        case(flags=FLAG_MASK),                        # the bit that stops the run
        case(flags=0x8),                              # another bit of the same answer leaves it running
        case(bound=0),                                 # a resolver that answers nothing
        case(row_id=1, count=2),                       # a full run on the first row past the null one
        case(row_id=3, count=4, position={"x": 0x30, "y": 0}),   # one coordinate left empty
        case(row_id=2, count=1, count_beyond=5),                  # only the word beside it lets the row through
    ]


def check(rig, machine, case, claim):
    """Runs one case and diffs its calls against the model."""
    world = World(machine, case)
    rig.events.clear()
    rig.flags = case["flags"]
    rig.bound = case["bound"]
    rig.position = {"x": case["position"]["x"], "y": case["position"]["y"]}
    rig.pick = _u32(case["pick"])
    answer = machine.call(FUNC, case["stack_word"], regs={"eax": world.missile}, limit=CALL_LIMIT)
    if machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"FUN_{FUNC:08x} did not return within the budget")

    want_events, want_answer = walk(world, case, claim)
    if _u32(answer) != want_answer or rig.events != want_events:
        difference = (f"answered {_u32(answer):#x} where the model says {want_answer:#x}"
                      if _u32(answer) != want_answer else f"made the calls {rig.events}")
        return (f"row={case['row_id']} count={case['count']} flags={case['flags']:#x} "
                f"bound={case['bound'] and 1}: {difference}")
    return None


class CaseFailure(RuntimeError):
    """A run could not produce its calls."""


MUTATIONS = ("the_negative_row_is_taken", "the_row_count_comes_from_another_word",
             "the_row_base_comes_from_another_field", "the_row_stride_is_four_bytes",
             "the_flag_mask_is_another_bit", "the_bound_call_takes_the_other_two_registers",
             "a_null_bound_still_picks", "the_pick_handed_the_bound_answer_in_ecx",
             "the_pick_words_carry_the_getter_answers_swapped",
             "the_pick_words_use_the_holder_for_the_row_field", "the_ring_call_handed_another_word",
             "the_finish_answers_one")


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
    fixed = fixed_cases()
    cases = list(fixed)
    rng = random.Random(args.seed)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    def run(claim):
        for index, case in enumerate(cases):
            try:
                difference = check(rig, machine, case, claim)
            except CaseFailure as err:
                return f"case {index}: {err}"
            if difference:
                return f"case {index}: {difference}"
        return None

    difference = run(None)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} (ring_target_pick, {len(fixed)} of them fixed)")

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