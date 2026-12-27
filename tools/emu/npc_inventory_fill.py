# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005766d0 (npc_inventory_fill) in stock game.exe 1.14d.

    cd tools/emu && ./.venv/bin/python npc_inventory_fill.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005766d0

`FUN_005766D0` (`0x5766d0..0x57676c`, fastcall plus two stack words, `RET 0x8`) moves an
item into an NPC's inventory and, when the second stack word says so, marks it for
deletion. collision.md:3434 has it as `FillNpcInventory` from a decompile; what this
reads is its gates and its calls, from `Disasm.java 0x5766d0..0x576780` on 2026-12-23:

    005766df  three arguments are fatal when null, one line each: the first stack word at
              0x1a7 (its own PUSH before the report pair), the ECX argument at 0x1a8
              and the EDX argument at 0x1a9 (each a JMP back to that pair), all
              through the assert trio
    00576716  EAX = [EDX+0xc], then FUN_00560420 (c2s_19_to_cursor, itemmode.md:22)
              with ECX the first stack word and EDX the ECX argument, and six words:
              that field, a pointer to this frame's first stack slot, then four zeros
    0057672f  the second stack word decides. Zero goes to FUN_00557fd0 with ECX the
              first stack word and EDX the item block, and nothing else runs
    00576735  otherwise `[EDX+0xc8] |= 0x10`, then FUN_00621000 on the ECX argument
              with 1, FUN_0063cc70 (inv_changed_add) on `[ECX arg+0x60]` and that block,
              and FUN_00628170 on it with 1 and 1

`XrefsTo 0x5766d0` lists two call sites: `0x536999` in `FUN_005368f0`, which pushes an
item word then a zero, and `0x576fe4` in `FUN_00576f50`, which pushes an item then 1 —
so the second stack word is a delete flag both callers hand. The three arguments' roles
follow from what runs on them: the EDX argument is the item (its `+0xc` feeds the cursor
call, its `+0xc8` takes the mark, and it is what `FUN_00628170` acts on), while the first
stack word is only carried along in ECX. Which branch runs, and what each of them hands
its callees, is what this reads.

## The oracle

Every callee is hooked: the assert trio records its line, the report pair and the `-1`
divert so the run ends where the real exit would not return; `c2s_19_to_cursor` records
ECX, EDX and its six words, and a case can have it write a word through the pointer it
was handed, which lands on this function's first stack slot; the calls that follow record
what they are given. The item block's `+0xc8` is read back too, since the delete branch's
only trace of itself there is that OR. Nine fixed cases cover each of the three fatal
arguments in turn, both arguments null at once, the delete branch, the free branch, two
frames the cursor call writes through — one on each branch — and a queue call handed a
zero inventory word; random cases draw null arguments, item fields, flag words, both
branches and both kinds of write. `--mutation-check` plants twelve model defects and requires a run to catch one:
`the_first_assert_line_is_the_next_one`, `the_game_assert_comes_after_the_unit`,
`the_c2s_registers_are_swapped`, `the_frame_pointer_argument_points_one_slot_up`,
`the_item_field_comes_from_another_offset`, `the_second_stack_word_is_not_the_one_tested`,
`the_delete_bit_is_another_one`, `the_refresh_call_takes_the_other_words`,
`the_queue_call_takes_the_other_words`, `the_delete_command_loses_a_word`,
`the_zero_word_never_frees` and `the_free_branch_sets_the_flag_too`.

d2d has no server NPC inventory to compare (collision.md); run it with `cd tools/emu &&
./.venv/bin/python npc_inventory_fill.py --exe /path/to/game.exe`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5766D0            # npc_inventory_fill: fastcall, two stack words, RET 8
ASSERT_CALL = 0x408090     # hands back its [ESP]: the caller's return address
REPORT = 0x408A60          # the diagnostic pair (file name and call site)
FATAL_EXIT = 0x681E09      # FUN_00681e09; the stand-in diverts to RET_MAGIC
RET_SITE = 0x5766EB        # what the assert helper hands back on each of those three paths
EMPTY_FILE_ARG = 0x6CC837  # the empty file name the report pair carries
LINE_STACK_WORD, LINE_ECX_ARGUMENT, LINE_EDX_ARGUMENT = 0x1A7, 0x1A8, 0x1A9
CURSOR_MOVE = 0x560420     # c2s_19_to_cursor: ECX, EDX and six words (RET 0x18)
INVENTORY_REFRESH = 0x621000
QUEUE_CHANGE = 0x63CC70    # inv_changed_add (belt_column.py)
DELETE_COMMAND = 0x628170  # sets or clears bits of an item's +0x14 (items.md:31)
FREE_ITEM = 0x557FD0       # the branch a zero second word takes
ITEM_FIELD = 0xC           # the EDX argument's field that goes into the cursor call
ITEM_FLAG_WORD = 0xC8      # and the word of that same block the delete branch ORs into
INVENTORY_WORD = 0x60      # the word the queue call reads from the ECX argument
DELETE_BIT = 0x10
NEGATIVE_ONE = 0xFFFF_FFFF
STACK_WORDS = 2            # what this function takes, so its frame sits at a known address
CALL_LIMIT = 4000


class CaseFailure(RuntimeError):
    """A run could not produce its calls."""


def _u32(value):
    return value & 0xFFFFFFFF


class Rig:
    """Runs FUN_005766d0 on game.exe with each callee recorded."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.frame_word = None         # what the cursor call writes through its pointer argument

    def install(self):
        machine = self.machine

        def assert_call(e):
            site = e.r32(e.mu.reg_read(emu.UC_X86_REG_ESP))     # the real helper's own answer
            self.events.append(("assert", machine.arg(0)))
            return site

        def report(e):
            self.events.append(("report", machine.arg(0), machine.arg(1)))
            return 0

        def fatal(e):
            self.events.append(("exit", e.arg(0) & NEGATIVE_ONE))
            e.w32(e.mu.reg_read(emu.UC_X86_REG_ESP), emu.RET_MAGIC)     # the real one never returns
            return 0xF00D_BEEF

        def cursor_move(e):
            words = tuple(machine.arg(index) for index in range(6))
            self.events.append(("cursor", e.mu.reg_read(emu.UC_X86_REG_ECX),
                                e.mu.reg_read(emu.UC_X86_REG_EDX), words))
            if self.frame_word is not None:
                machine.w32(_u32(machine.arg(1)), _u32(self.frame_word))     # the slot it was handed
            return 0

        def record(name, words):
            def handler(e):
                self.events.append((name, *(machine.arg(index) for index in range(words))))
                return 0
            return handler

        machine.hook(ASSERT_CALL, assert_call, 0)
        machine.hook(REPORT, report, 0)
        machine.hook(FATAL_EXIT, fatal, 1)
        machine.hook(CURSOR_MOVE, cursor_move, 6)
        machine.hook(INVENTORY_REFRESH, record("refresh", 2), 2)
        machine.hook(QUEUE_CHANGE, record("queue", 2), 2)
        machine.hook(DELETE_COMMAND, record("delete", 3), 3)
        machine.hook(FREE_ITEM, lambda e: self.events.append(
            ("free", e.mu.reg_read(emu.UC_X86_REG_ECX), e.mu.reg_read(emu.UC_X86_REG_EDX))) or 0, 0)


def seed(machine, case):
    """Build the two blocks this case's arguments point at; a null argument stays null.

    Each block is filled from `fill` and then carries the case's inventory word, its item
    field and its flag word, so a model that reads another offset shows.
    """
    built = dict(case)
    for name in ("ecx_argument", "edx_argument"):
        block = machine.alloc(0x100) if case[name] else 0
        if block:
            for offset in range(0, 0x100, 4):
                machine.w32(block + offset, _u32(case["fill"] + offset))
            machine.w32(block + INVENTORY_WORD, _u32(case["inventory"]))
            machine.w32(block + ITEM_FIELD, _u32(case["item_field"]))
            machine.w32(block + ITEM_FLAG_WORD, _u32(case["flags"]))
        built[name] = block
    return built


def frame_address():
    """Where this function's first stack slot sits: where `machine.call` leaves its words."""
    return emu.STACK + emu.STACK_SIZE - 0x1000 - 4 * (1 + STACK_WORDS) + 4


def walk(machine, case, claim=None):
    """The ordered calls with what they are handed, and the item's flag word afterwards.

    `claim` names one planted defect; none asks for the faithful transcription.
    """
    frame_at = _u32(frame_address())
    initial_flags = _read(machine, case["edx_argument"], ITEM_FLAG_WORD)
    tested = (case["second_word"] if claim != "the_second_stack_word_is_not_the_one_tested"
              else case["stack_word"])

    if case["stack_word"] == 0:
        line = LINE_ECX_ARGUMENT if claim == "the_first_assert_line_is_the_next_one" \
            else LINE_STACK_WORD
        return fatal_events(line), initial_flags

    order = ([LINE_EDX_ARGUMENT, LINE_ECX_ARGUMENT]
             if claim == "the_game_assert_comes_after_the_unit"
             else [LINE_ECX_ARGUMENT, LINE_EDX_ARGUMENT])
    for line in order:
        argument = case["ecx_argument"] if line == LINE_ECX_ARGUMENT else case["edx_argument"]
        if argument == 0:
            return fatal_events(line), initial_flags

    field_offset = 0x8 if claim == "the_item_field_comes_from_another_offset" else ITEM_FIELD
    pointer = frame_at + 4 if claim == "the_frame_pointer_argument_points_one_slot_up" else frame_at
    cursor_ecx, cursor_edx = _u32(case["stack_word"]), _u32(case["ecx_argument"])
    if claim == "the_c2s_registers_are_swapped":
        cursor_ecx, cursor_edx = cursor_edx, cursor_ecx
    field = _read(machine, case["edx_argument"], field_offset)
    events = [("cursor", cursor_ecx, cursor_edx, (_u32(field), _u32(pointer), 0, 0, 0, 0))]

    if tested == 0 and claim != "the_zero_word_never_frees":
        events.append(("free", _u32(case["stack_word"]), _u32(case["edx_argument"])))
        mark = DELETE_BIT if claim == "the_free_branch_sets_the_flag_too" else 0
        return events, _u32(initial_flags | mark)               # the free branch touches no word

    bit = 0x20 if claim == "the_delete_bit_is_another_one" else DELETE_BIT
    refresh = (field if claim == "the_refresh_call_takes_the_other_words"
               else case["ecx_argument"])
    events.append(("refresh", _u32(refresh), 1))
    queued = (_read(machine, case["edx_argument"], ITEM_FIELD)
              if claim == "the_queue_call_takes_the_other_words"
              else _read(machine, case["ecx_argument"], INVENTORY_WORD))
    events.append(("queue", _u32(queued), _u32(case["edx_argument"])))
    command = 0 if claim == "the_delete_command_loses_a_word" else 1
    events.append(("delete", _u32(case["edx_argument"]), command, command))
    return events, _u32(initial_flags | bit)



def fatal_events(line):
    """The three calls a null argument produces: the line, the report pair, then -1."""
    return [("assert", line), ("report", EMPTY_FILE_ARG, RET_SITE), ("exit", NEGATIVE_ONE)]


def _read(machine, address, offset):
    """A word of game.exe memory: the fixture keeps its blocks readable."""
    return machine.r32(_u32(address) + offset) if address else 0


def make_case(rng):
    return {"stack_word": rng.choice((rng.randrange(0x4000), 0)),
            "ecx_argument": rng.choice((0, 0x1A00_0000 + rng.randrange(4))),
            "edx_argument": rng.choice((0, 0x2B00_0000 + rng.randrange(4))),
            "second_word": rng.choice((0, 1, rng.getrandbits(8))),
            "item_field": rng.getrandbits(32), "flags": rng.choice((0, DELETE_BIT, rng.getrandbits(32))),
            "inventory": rng.choice((0, 0x3C00_0000 + rng.randrange(4))),
            "fill": rng.randrange(0x40), "write": rng.choice((None, 0, 1, rng.getrandbits(16)))}


def fixed_cases():
    """Cases whose arguments make one model defect show."""

    def case(**overrides):
        base = {"stack_word": 0x1234_0000, "ecx_argument": 0x1A00_0000, "edx_argument": 0x2B00_0000,
                "second_word": 1, "item_field": 0x5C00_0000, "flags": 0, "inventory": 0x3C00_0000,
                "fill": 0, "write": None}
        base.update(overrides)
        return base

    return [
        case(stack_word=0),                                # the first stack word itself is fatal
        case(ecx_argument=0),                              # then the ECX argument
        case(edx_argument=0),                              # then the EDX argument
        case(ecx_argument=0, edx_argument=0),              # both null: which line comes first
        case(),                                            # the delete branch
        case(second_word=0),                               # and the free branch
        case(write=1),                                     # a frame the cursor call writes through
        case(write=1, second_word=0),                      # that write on the free branch too
        case(inventory=0),                                 # a queue call handed nothing
    ]


def check(rig, machine, case, claim):
    """Runs one case and diffs its calls and the item's flag word against the model."""
    built = seed(machine, case)
    flags_at = _u32(built["edx_argument"] + ITEM_FLAG_WORD) if built["edx_argument"] else 0
    rig.events.clear()
    rig.frame_word = case["write"]
    machine.call(FUNC, case["stack_word"], case["second_word"], ecx=built["ecx_argument"],
                 edx=built["edx_argument"], limit=CALL_LIMIT)
    if machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"FUN_{FUNC:08x} did not return within the budget")

    want_events, want_flags = walk(machine, built, claim)
    got_flags = machine.r32(flags_at) if flags_at else 0
    if got_flags != want_flags:
        return (f"stack={case['stack_word']:08x} second={case['second_word']}: the item's +0xc8 word "
                f"is {got_flags:#x} where the model says {want_flags:#x}")
    if rig.events != want_events:
        index = next((position for position in range(max(len(rig.events), len(want_events)))
                      if position >= len(rig.events) or position >= len(want_events)
                      or rig.events[position] != want_events[position]), 0)
        got = rig.events[index] if index < len(rig.events) else "no such call"
        want = want_events[index] if index < len(want_events) else "no such call"
        return (f"stack={case['stack_word']:08x} second={case['second_word']} write={case['write']}: "
                f"call {index} was {got} where the model says {want}")
    return None


MUTATIONS = ("the_first_assert_line_is_the_next_one", "the_game_assert_comes_after_the_unit",
             "the_c2s_registers_are_swapped", "the_frame_pointer_argument_points_one_slot_up",
             "the_item_field_comes_from_another_offset", "the_second_stack_word_is_not_the_one_tested",
             "the_delete_bit_is_another_one", "the_refresh_call_takes_the_other_words",
             "the_queue_call_takes_the_other_words", "the_delete_command_loses_a_word",
             "the_zero_word_never_frees", "the_free_branch_sets_the_flag_too")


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
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} (npc_inventory_fill, {len(fixed)} of them fixed)")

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