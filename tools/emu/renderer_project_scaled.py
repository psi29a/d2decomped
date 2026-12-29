# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00478fa0's renderer sibling FUN_004f67c0 (renderer_project_scaled) in game.exe 1.14d.

    cd tools/emu && .venv/bin/python renderer_project_scaled.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004f67c0

FUN_004f67c0 takes six stack words and returns with `RET 0x18`. It tests the video mode at
`DAT_007c8cb0` against 4, 5, 7 and 6 in that order — four compares of one word, so a mode
outside them all takes the internal error path with line 0x98; then it tests the word at
`DAT_0072da48` for zero, which takes the same block with line 0x99 by jumping into it after
its own line push. Both go through `FUN_00408090`, `DAT_006cc837` to `FUN_00408a60`, then
-1 to the exit `FUN_00681e09`; nothing of the caller's words is touched on either.

Past them it reads the driver table at `[DAT_007c8cc0]` and calls its slot +0x68 with
`ECX` = its first word, `EDX` = its second, and four stack words: a literal 0 where its own
third word would have gone, then its fourth, fifth and sixth. Its third word is dropped.
Glide's entry for that slot is `0x510350`, a bare `RET 0x10` (Disasm 2026-12-22), so the
callee pops the four words itself.

The three call sites are 0x4dc8c5 in `FUN_004dc7b0`, 0x4c90c4 in `FUN_004c9060` and
0x4c9abe in `FUN_004c9990` (XrefsTo 2026-12-22), the three video-drivers.md names beside
slot +0x68; the one at 0x4dc8c5 pushes a flag, two addresses and a constant among them.

The oracle plants its own driver table — a pattern everywhere except slot +0x68, which
holds Glide's entry — sets the mode word, the ready word and the two words beside it, hands
six words of its own to the call, hooks the error block's three calls (the last one ends the
run where game.exe's own would not come back) and the driver slot itself, and runs a model
of the body. Comparables: the error calls with their line, tag and rendered site, or the
driver call with its two registers, its four stack words and what the table and those four
words hold at that moment; then either where the run stops (EAX, EBP, ESP) or the registers
at the return, which for a call that ran are its own two register words. Twelve bends of
`--mutation-check` each move one decision: `the_mode_test_accepts_directdraw_too`,
`the_ready_word_is_tested_for_one`, `the_second_check_reports_the_first_line`,
`the_tag_word_is_another_one`, `the_exit_code_is_zero`,
`the_dropped_word_goes_to_the_driver`, `the_two_register_words_change_places`,
`the_driver_pops_three_words_rather_than_four`, `the_returned_word_is_the_slot_pointer`,
`the_registers_come_back_as_they_came`, `the_ready_word_is_read_from_another_one` and
`the_mode_word_is_read_from_another_one`.

d2d is not compared for this row.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import x86_const

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4F67C0

MODE_WORD = 0x7C8CB0             # DAT_007c8cb0, the video mode
WINDOWED_WORD = 0x7C8CB4         # DAT_007c8cb4, the word after it
READY_WORD = 0x72DA48            # DAT_0072da48, tested for zero before the driver is used
NEIGHBOUR_WORD = 0x72DA4C        # DAT_0072da4c, read by FUN_004f51d0 beside it
TABLE_POINTER = 0x7C8CC0         # DAT_007c8cc0, the driver table
SLOT = 0x68                      # the slot this function calls through
DRIVER = 0x510350                # Glide's entry for it: a bare RET 0x10 (Disasm, 2026-12-22)
DRIVER_WORDS = 4                 # what that entry pops: its stack words

SITE_HELPER = 0x408090           # renders the address its own CALL leaves behind
REPORT = 0x408A60                # the report of an internal error
EXIT = 0x681E09                  # the fatal exit; game.exe never comes back from it
LINE_MODE = 0x98                 # the line word for a mode outside 4, 5, 6 and 7
LINE_READY = 0x99                # the line word for that ready word being zero
TAG_WORD = 0x6CC837              # DAT_006cc837, the tag beside it
EXIT_CODE = 0xFFFFFFFF           # the -1 it is given

TABLE_SIZE = 0x70                # a planted driver table, slot +0x68 and all
WORDS = 6                        # the stack words this function takes
LIMIT = 2000

MODES_TAKEN = (4, 5, 6, 7)       # the four compares of DAT_007c8cb0
TABLE_PATTERN = 0xD2D5           # the table's pattern, so a wrong slot shows up somewhere

SITE_ANSWER = 0x3C01D            # what the site helper hands back
DRIVER_ANSWER = 0xC411EAFE       # what the driver slot answers before it pops its words
FATAL_RETURN = 0xF00DBEEF        # what the exit hook hands back before it stops us

ENTRY_ESP = emu.STACK + emu.STACK_SIZE - 0x1000 - 4 * (1 + WORDS)   # its return word and its six
FINAL_ESP = ENTRY_ESP + 4 + 0x18            # RET 0x18 pops them all
# Measured: on an error path the run stops with ESP back on PUSH EBP's frame word, so the
# frame and the stack pointer both hold that address (Disasm of the block, 2026-12-22).
STOP_ESP = ENTRY_ESP - 4
KEEP = {"eax": 0xA11FA11F, "ebx": 0xEB3EB3EB, "ecx": 0xC0FFEE00, "edx": 0xD12ED12E,
        "esi": 0xE51E51E5, "edi": 0xED1ED1ED, "ebp": 0xBB11BB11}
REGISTERS = {name: getattr(x86_const, f"UC_X86_REG_{name.upper()}") for name in
             ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp", "esp", "eip")}


class Rig:
    """Hooks the error block's three calls and the driver slot; records each one."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = None
        machine.hook(SITE_HELPER, self.on_site, 0)
        machine.hook(REPORT, self.on_report, 0)
        machine.hook(EXIT, self.on_exit, 1)
        machine.hook(DRIVER, self.on_driver, DRIVER_WORDS)

    def begin(self, case):
        self.events = []
        self.case = case

    def on_site(self, machine):
        """The line it was handed: on both error paths that word is the only thing that differs."""
        self.events.append(("site", (machine.arg(0),), world_watch(machine, self.case)))
        return SITE_ANSWER

    def on_report(self, machine):
        """The report of an internal error: its tag, the rendered site and the line."""
        words = tuple(machine.arg(index) for index in range(3))
        self.events.append(("report", words, world_watch(machine, self.case)))
        return 0

    def on_exit(self, machine):
        """The exit's code; the run stops where game.exe's own would not come back."""
        self.events.append(("exit", (machine.arg(0),), world_watch(machine, self.case)))
        machine.w32(machine.mu.reg_read(x86_const.UC_X86_REG_ESP), emu.RET_MAGIC)
        return FATAL_RETURN

    def on_driver(self, machine):
        """The driver slot: its two registers and its four stack words."""
        ecx = machine.mu.reg_read(x86_const.UC_X86_REG_ECX)
        edx = machine.mu.reg_read(x86_const.UC_X86_REG_EDX)
        args = tuple(machine.arg(index) for index in range(DRIVER_WORDS))
        self.events.append(("driver", (ecx, edx, *args), world_watch(machine, self.case)))
        return DRIVER_ANSWER


def world_watch(machine, case):
    """The driver table and the four words this function tests; nothing here writes any of them."""
    return (("the driver table", machine.read(case["table"], TABLE_SIZE)),
            ("the mode word", machine.r32(MODE_WORD)),
            ("the word beside it", machine.r32(WINDOWED_WORD)),
            ("the ready word", machine.r32(READY_WORD)),
            ("its neighbour", machine.r32(NEIGHBOUR_WORD)))


class World:
    """Plants a driver table and sets the words this function reads."""

    def __init__(self, machine):
        self.machine = machine

    def plant(self, spec):
        mode, ready, neighbour, windowed, words = spec
        machine = self.machine
        table = machine.alloc(TABLE_SIZE)
        machine.mu.mem_write(table, table_image())
        machine.w32(TABLE_POINTER, table)
        machine.w32(MODE_WORD, mode)
        machine.w32(WINDOWED_WORD, windowed)
        machine.w32(READY_WORD, ready)
        machine.w32(NEIGHBOUR_WORD, neighbour)
        return {"words": tuple(words), "table": table, "mode": mode, "ready": ready,
                "neighbour": neighbour, "windowed": windowed}


def expected_of(case, bend=None):
    """What this call leaves: its calls in order with what each hook saw, then the registers."""
    words = case["words"]
    # Reading a word from beside the one it tests is a reading of its own: the value comes from
    # there too, so a case whose two differ shows which one game.exe really looked at.
    mode = case["windowed"] if bend == "the_mode_word_is_read_from_another_one" else case["mode"]
    ready = case["neighbour"] if bend == "the_ready_word_is_read_from_another_one" else case["ready"]
    taken = MODES_TAKEN + (3,) if bend == "the_mode_test_accepts_directdraw_too" else MODES_TAKEN
    if mode not in taken:
        return error_of(case, LINE_MODE, bend)
    passes = ready == 1 if bend == "the_ready_word_is_tested_for_one" else ready != 0
    if not passes:
        return error_of(case, LINE_READY, bend)

    # Its own third word is dropped and a literal 0 stands where it would have gone; the
    # fourth, fifth and sixth follow it. Nothing of these is written back after the call.
    stack_words = ((words[2], words[3], words[4], words[5])
                   if bend == "the_dropped_word_goes_to_the_driver"
                   else (0, words[3], words[4], words[5]))
    sent = ((words[1], words[0]) if bend == "the_two_register_words_change_places"
            else (words[0], words[1]))
    events = [("driver", (sent[0], sent[1], *stack_words), world_expectation(case))]
    pop_words = 3 if bend == "the_driver_pops_three_words_rather_than_four" else DRIVER_WORDS

    eax = (case["table"] + SLOT) if bend == "the_returned_word_is_the_slot_pointer" else DRIVER_ANSWER
    returned = sent if bend != "the_registers_come_back_as_they_came" else (KEEP["ecx"], KEEP["edx"])
    registers = {"eax": eax, "ebx": KEEP["ebx"], "ecx": returned[0], "edx": returned[1],
                 "esi": KEEP["esi"], "edi": KEEP["edi"], "ebp": KEEP["ebp"],
                 "esp": ENTRY_ESP + 4 + 0x18 - 4 * (DRIVER_WORDS - pop_words), "eip": emu.RET_MAGIC}
    return events, registers


def error_of(case, line, bend):
    """What the error block leaves: the three calls it makes and where the run stops in them."""
    tag = TAG_WORD + 4 if bend == "the_tag_word_is_another_one" else TAG_WORD
    code = 0 if bend == "the_exit_code_is_zero" else EXIT_CODE
    reported = LINE_MODE if bend == "the_second_check_reports_the_first_line" and line == LINE_READY else line
    events = [("site", (reported,), world_expectation(case)),
              ("report", (tag, SITE_ANSWER, reported), world_expectation(case)),
              ("exit", (code,), world_expectation(case))]
    registers = {"eax": FATAL_RETURN, "ebx": KEEP["ebx"], "ecx": KEEP["ecx"], "edx": KEEP["edx"],
                 "esi": KEEP["esi"], "edi": KEEP["edi"], "ebp": STOP_ESP,
                 "esp": STOP_ESP, "eip": emu.RET_MAGIC}
    return events, registers


def table_image():
    """A planted driver table: a pattern everywhere except the slot this function calls."""
    image = bytearray()
    for offset in range(0, TABLE_SIZE, 4):
        image += ((TABLE_PATTERN + offset * 7) & 0xFFFFFFFF).to_bytes(4, "little")
    slot_at = SLOT - (SLOT % 4)
    image[slot_at:slot_at + 4] = DRIVER.to_bytes(4, "little")
    return bytes(image)


def world_expectation(case):
    """What a hook sees on the model's reading: the table as planted and those four words."""
    return (("the driver table", table_image()), ("the mode word", case["mode"]),
            ("the word beside it", case["windowed"]), ("the ready word", case["ready"]),
            ("its neighbour", case["neighbour"]))


MUTATIONS = {
    "the_mode_test_accepts_directdraw_too": "video mode 3, DirectDraw, is taken as well as 4 to 7",
    "the_ready_word_is_tested_for_one": "the word at DAT_0072da48 has to be exactly 1 rather than any nonzero value",
    "the_second_check_reports_the_first_line": "the ready check reports line 0x98 rather than its own 0x99",
    "the_tag_word_is_another_one": "the report is given another tag word than DAT_006cc837",
    "the_exit_code_is_zero": "the exit is given 0 rather than -1",
    "the_dropped_word_goes_to_the_driver": "the third stack word reaches the driver instead of a literal 0",
    "the_two_register_words_change_places": "ECX and EDX are swapped on the way to the driver",
    "the_driver_pops_three_words_rather_than_four": "the driver entry pops three words rather than four",
    "the_returned_word_is_the_slot_pointer": "EAX comes back holding the slot it called rather than that call's answer",
    "the_registers_come_back_as_they_came": "ECX and EDX come back as they went in rather than the two words given to the driver",
    "the_ready_word_is_read_from_another_one": "the ready test reads DAT_0072da4c rather than DAT_0072da48",
    "the_mode_word_is_read_from_another_one": "the mode test reads DAT_007c8cb4 rather than DAT_007c8cb0",
}


def make_case(rng):
    """A mode, the two ready words and six words of its own; some take the error paths."""
    words = [rng.choice([rng.randrange(1 << 32), 0]) for _ in range(WORDS)]
    return [rng.choice(list(MODES_TAKEN) + [0, 1, 2, 3, 5, 7]),
            rng.choice([0, 1, 1, 2, rng.randrange(1 << 32)]),
            rng.choice([0, 1, rng.randrange(1 << 32)]),
            rng.choice(list(MODES_TAKEN) + [rng.randrange(8)]), words]


def fixed_cases():
    """One case per path and per interesting word.

    Each is a plant spec: the video mode, the ready word and its neighbour, the word beside
    the mode, then this function's own six words — distinct where the shuffle has to show.
    """
    base = (0x100, 0x200, 0x300, 0x400, 0x500, 0x600)
    return [
        (4, 1, 0, 4, base),                            # a Glide mode and a ready word: it calls the driver
        (5, 0xFB, 0, 5, (1, 2, 3, 4, 5, 6)),           # another mode taken, and a ready word that is not 1
        (7, 1, 1, 7, (0x7FFF_FFFE, 0xFFFF_FFFF, 0, 8, 9, 0xA)),
        (6, 0, 1, 6, base),                            # the ready word is zero: line 0x99
        (3, 1, 1, 4, base),                            # DirectDraw: line 0x98, and a windowed 4 beside it
        (1, 1, 1, 7, base),                            # the software GDI mode: line 0x98 as well
        (2, 0, 0, 2, base),                            # neither check passes either way
    ]


def run(machine, case):
    """One call over its six words; the registers where it ends, or that it faulted."""
    try:
        machine.call(FUNC, *case["words"], limit=LIMIT, regs=dict(KEEP))
    except RuntimeError as fault:
        return {"fault": str(fault)}
    got = {name: machine.mu.reg_read(register) for name, register in REGISTERS.items()}
    got["fault"] = ""
    return got


def describe(event):
    """One recorded call as words a reader can compare."""
    label, args, _watch = event
    if label == "site":
        return f"the site helper with line {args[0]:#x}"
    if label == "report":
        return f"the report of {args[0]:#x} at site {args[1]:#x}, line {args[2]:#x}"
    if label == "exit":
        return f"the exit with {args[0]:#x}"
    return (f"the driver slot with ECX {args[0]:#x}, EDX {args[1]:#x} and the words "
            + ", ".join(f"{value:#x}" for value in args[2:]))


def watch_notes(got, want):
    """Which of the watched items differ between two snapshots."""
    got_map, want_map = dict(got), dict(want)
    return [name for name in sorted(set(got_map) | set(want_map))
            if got_map.get(name) != want_map.get(name)]


def compare(case, rig, events, registers, machine, got):
    """Every observable that differs from the model."""
    diffs = []
    if got["fault"]:
        return [f"the call faults: {got['fault'][:120]}"]
    for index, (got_event, want_event) in enumerate(zip(rig.events, events, strict=False)):
        if got_event[1] != want_event[1]:
            diffs.append(f"the {index + 1}th call is {describe(got_event)}, want {describe(want_event)}")
        else:
            notes = watch_notes(got_event[2], want_event[2])
            if notes:
                diffs.append(f"the memory at the {index + 1}th call differs in {notes}")
    if len(rig.events) != len(events):
        diffs.append(f"{len(rig.events)} calls recorded, {len(events)} expected")
    for name, value in registers.items():
        if got[name] != value:
            diffs.append(f"{name.upper()} came back {got[name]:#010x}, want {value:#010x}")
    return diffs


def attempt(world, rig, machine, spec, bend=None):
    """Plant, work out the model's expectation and run the real thing."""
    case = world.plant(spec)
    events, registers = expected_of(case, bend)
    rig.begin(case)
    got = run(machine, case)
    return compare(case, rig, events, registers, machine, got), events[0][0] == "site"


def mutated_check(world, rig, machine, spec, bend):
    """One bent expectation against the real function; None when it matches."""
    diffs, _stopped = attempt(world, rig, machine, spec, bend)
    return "; ".join(diffs) if diffs else None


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
    world = World(machine)
    rig = Rig(machine)
    fixed = fixed_cases()
    cases = list(fixed)
    rng = random.Random(args.seed)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    stops = 0
    for index, spec in enumerate(cases):
        try:
            diffs, stopped = attempt(world, rig, machine, spec)
        except SystemExit as stop:
            raise SystemExit(f"case {index}: {stop}") from None
        stops += stopped
        if diffs:
            raise SystemExit(f"case {index}: {'; '.join(diffs)}")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} renderer_project_scaled "
          f"({len(fixed)} of them fixed, {stops} stopping in the error block)")

    if not args.mutation_check:
        return

    uncaught = []
    for name, reason in MUTATIONS.items():
        caught_at = None
        for index, spec in enumerate(cases[:len(fixed)]):
            problem = mutated_check(world, rig, machine, spec, name)
            if problem is not None:
                caught_at = f"fixed case {index} ({reason}): {problem}"
                break
        if caught_at is None:
            uncaught.append(name)
            print(f"NOT caught {name}: {reason}")
        else:
            print(f"caught {name}: {caught_at[:200]}")

    if uncaught:
        raise SystemExit("mutations not caught: " + ", ".join(uncaught))


if __name__ == "__main__":
    main()