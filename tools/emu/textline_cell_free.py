# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004fb870 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python textline_cell_free.py --exe /path/to/
game.exe --mutation-check (no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004fb870

`textline_cell_free` (the 154 bytes at 0x4fb870, plain `RET` at 0x4fb909;
ECX a kind-4 text box, EDX a line index): frontend-text-box.md:75 names it
"ECX box, EDX line (at most +0x54): frees the line's five cells (line 0x231)
and clears them. A line past the list's end is fatal", and its one caller is
FUN_004403f0 at 0x440571:

    a null box takes the assert triad at line 0x21d; [+0] must be 4 or line
        0x21e (the FUN_00408090 / FUN_00408a60 / FUN_00681e09 triad)
    a signed index above the line count at [+0x54] takes line 0x21f; then the
        walk from the first line at [+0x48] follows each line's next at +0x1c,
        one step per counter increment - an empty list with a positive index
        reads through the null pointer and faults instead
    the walk keeps its last line when the chain ends: landing on a null line
        takes 0x229 (only reachable with a null head), landing anywhere else
        without the counter reaching the index takes 0x22a (a negative index,
        or one past the last line); on arrival EAX equals the index
    then for i = 0..4: a non-null cell at [line + 4*i] goes to SMemFree
        FUN_0040b3c0 (ECX the cell, EDX the tag 0x6dc840 ".\\Src\\D2WinTextBox.cpp"
        read from the image, line 0x231, flag 0 - the callee pops its two words)
        and the slot is zeroed; null cells stay untouched
    EAX at the RET passes through the last SMemFree call when any cell was
        freed; with none, it keeps the walk counter (the index, or 0 for 0)

The assert triad hooks as in control6_key_trigger.py; SMemFree logs its cell,
tag string and words and pops two, as chatdlg_list_free_all.py does. The lines
carry no colour here, so the walk_uses_color_field mutant reads zeros. Fixed
cases cover index 0, a middle index with a mixed row, the last index with five
cells, a negative index, one equal to the count and above it, another kind, a
null box, an empty list at index 0 and below it, a positive index with count 1
that reads through the null pointer, and an all-null row; random cases vary
every planted value. Every mutant is caught by a fixed
case, so `--count 1` proves the same as the full run. The mutants:
bound_unsigned, type_check_dropped, line_gate_dropped, free_skipped,
cell_zero_skipped, three_cells_only, free_line_off_one, walk_uses_color_field,
answer_zeroed, null_walk_assert_dropped.

Re-check: Ghidra headless `Disasm 0x4fb870 0x4fb910`, `XrefsTo 0x4fb870`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import UC_HOOK_MEM_INVALID, UC_MEM_READ_UNMAPPED
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP

import emu

MASK = 0xFFFFFFFF
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4FB870                  # textline_cell_free
KIND = 4                         # the kind word the box's +0 must hold
LINE_NONE = 0x21D                # a null box
LINE_KIND = 0x21E                # a box of another kind
LINE_RANGE = 0x21F               # the index above the line count
LINE_EMPTY = 0x229               # the walk landed on a null line
LINE_MISS = 0x22A                # the counter never reached the index
OFF_TYPE = 0x0
OFF_HEAD = 0x48                  # the first line
OFF_COUNT = 0x54                 # the line count
OFF_COLOR = 0x14                 # a line's colour, read by one mutant as next
OFF_NEXT = 0x1C                  # a line's next pointer
FAULT_EIP = 0x4FB8B6             # mov ecx, [esi + 0x1c] with esi = 0
CELLS = 5                        # cells per line
MEM_FREE = 0x40B3C0              # SMemFree: cell, tag string, line, flag
FREE_TAG = ".\\Src\\D2WinTextBox.cpp"
FREE_LINE = 0x231
FREE_RET = 0x5A5A_5A5A           # the answer the SMemFree hook gives
ASSERT_LINE = 0x408090           # records the line number
ASSERT_TEXT = 0x408A60           # answers 0 against the empty string
EXIT_THUNK = 0x681E09            # does not return
CALL_LIMIT = 100_000

MUTATIONS = ("bound_unsigned", "type_check_dropped", "line_gate_dropped",
             "free_skipped", "cell_zero_skipped", "three_cells_only",
             "free_line_off_one", "walk_uses_color_field", "answer_zeroed",
             "null_walk_assert_dropped")

OBSERVABLES = ("events", "ret", "memory", "fault")


def s32(value):
    value &= MASK
    return value - 0x1_0000_0000 if value >= 0x8000_0000 else value


def plan(box, lines, cells, index, kind, count=None):
    """Plant one shape and return the case: the lines chain in list order."""
    nexts = {line: (lines[i + 1] if i + 1 < len(lines) else 0)
             for i, line in enumerate(lines)}
    return {"box": box & MASK, "lines": list(lines),
            "cells": {line: [None if cell is None else cell & MASK
                             for cell in cells[line]] for line in lines},
            "nexts": nexts,
            "head": (lines[0] & MASK) if lines else 0,
            "count": (len(lines) if count is None else count) & MASK,
            "index": index & MASK, "kind": kind & MASK}


def fixed_cases(box, lines, pool):
    """The covering configurations; see the module docstring."""
    lines = lines[:4]
    l0, l1, l2, l3 = lines[:4]
    blank = {line: [None] * CELLS for line in lines}
    return [
        plan(box, lines, {**blank,
                          l0: [None] * CELLS,
                          l1: [pool[0], pool[1], 0, pool[2], None],
                          l2: [pool[3]] * CELLS,
                          l3: [pool[4], pool[5], pool[6], pool[7], pool[8]]},
             1, KIND),
        # index 0 clears the first line's two cells
        plan(box, lines, {**blank,
                          l0: [pool[9], None, pool[10], None, None]}, 0, KIND),
        # the last line, all five cells
        plan(box, lines, {**blank,
                          l3: [pool[4], pool[5], pool[6], pool[7], pool[8]]},
             3, KIND),
        # a negative index misses the walk without matching it
        plan(box, lines, {**blank, l1: [pool[0], None, None, None, None]},
             -1, KIND),
        # one past the last line ends on the last line and misses
        plan(box, lines, {**blank, l1: [pool[1], None, None, None, None]},
             4, KIND),
        # above the count takes the range assert before any walk
        plan(box, lines, blank, 6, KIND),
        # another kind takes the kind assert
        plan(box, lines, {**blank, l1: [pool[2], None, None, None, None]},
             1, 5),
        # a null box takes the first assert
        plan(0, lines, blank, 1, KIND),
        # an empty list at index 0 takes the empty-list assert
        plan(box, [], {}, 0, KIND),
        # an empty list with count 1 and a positive index reads through the null pointer
        plan(box, [], {}, 1, KIND, count=1),
        # a negative index on an empty list takes the same assert
        plan(box, [], {}, -2, KIND),
        # a row whose cells are all null frees nothing
        plan(box, lines[:2], {**blank, l0: [pool[0], None, None, None, None]},
             1, KIND)]


def random_case(rng, box, lines, pool):
    """A random shape within the bounds the fixed cases cover."""
    count = rng.randrange(0, 4)
    used = lines[:count]
    cells = {line: [rng.choice(pool + [None, None]) for _ in range(CELLS)]
             for line in used}
    index = rng.choice((0, 1, -1, count, count + 1, count + 2,
                        rng.getrandbits(8)))
    return plan(box, used, cells, index,
                KIND if rng.random() < 0.85 else rng.getrandbits(32))


class Rig:
    """One emulator; each case plants its box and line blocks. SMemFree logs
    every call and pops its two words; a null-pointer read faults the run, and
    the fault is an observable like any other."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        box_area = machine.alloc(0x2000)
        self.box = box_area
        self.line_base = box_area + 0x400
        self.pool = [machine.alloc(16) for _ in range(16)]
        self.events = []
        self.lines_seen = []
        self.fault = None
        machine.mu.hook_add(UC_HOOK_MEM_INVALID, self.on_bad)
        machine.hook(MEM_FREE, self.on_free, 2)
        machine.hook(ASSERT_LINE, self.on_line, 0)
        machine.hook(ASSERT_TEXT, lambda current: 0, 0)
        machine.hook(EXIT_THUNK, self.on_exit, 0)

    def on_bad(self, mu, access, address, size, value, _user):
        """Record the first invalid access; Emu.call wraps the UcError."""
        if self.fault is None:
            self.fault = (access, address, size, value,
                          mu.reg_read(UC_X86_REG_EIP) & MASK)
        return False

    def on_line(self, c):
        """The assert's line recorder; the answer feeds the next push."""
        self.lines_seen.append(c.arg(0) & MASK)
        return 0

    def on_exit(self, c):
        """The exit thunk: it does not return."""
        raise SystemExit("exit thunk")

    def on_free(self, c):
        """SMemFree: log the cell in ECX, the tag string and the two words."""
        self.events.append(("free",
                            c.mu.reg_read(UC_X86_REG_ECX) & MASK,
                            c.arg(0) & MASK, c.arg(1) & MASK,
                            c.cstr(c.mu.reg_read(UC_X86_REG_EDX))[:64]))
        return FREE_RET

    def setup(self, case):
        """Write the box and every line block from the case."""
        machine = self.machine
        self.events = []
        self.lines_seen = []
        self.fault = None
        if case["box"]:
            machine.w32(case["box"] + OFF_TYPE, case["kind"])
            machine.w32(case["box"] + OFF_HEAD, case["head"])
            machine.w32(case["box"] + OFF_COUNT, case["count"])
        for i, line in enumerate(case["lines"]):
            address = self.line_base + 0x100 * i
            assert address == line, "the plan must use this rig's lines"
            for offset in range(CELLS):
                cell = case["cells"][line][offset]
                machine.w32(address + 4 * offset, cell if cell is not None else 0)
            machine.w32(address + OFF_NEXT, case["nexts"][line])
            machine.w32(address + OFF_COLOR, 0)

    def run(self, case):
        """Call FUN_004fb870 with the box in ECX and the index in EDX."""
        machine = self.machine
        try:
            eax = machine.call(FUNC, ecx=case["box"], edx=case["index"],
                               limit=CALL_LIMIT)
        except SystemExit as err:
            if "exit thunk" not in str(err):
                raise
            line = self.lines_seen[-1] if self.lines_seen else -1
            return {"events": tuple(self.events) + (("assert", line),),
                    "ret": 0, "memory": self.memory(case), "fault": False}
        except RuntimeError as err:            # Emu.call wraps a null-pointer read fault
            if self.fault is None or not str(err).startswith("emu fault at "):
                raise
            access, address, size, _value, eip = self.fault
            if (access, address, size, eip) != (
                    UC_MEM_READ_UNMAPPED, OFF_NEXT, 4, FAULT_EIP):
                raise RuntimeError(
                    f"unexpected emu fault at {eip:08x}: access={access} "
                    f"address=0x{address:08x} size={size}; {err}") from None
            return {"events": tuple(self.events), "ret": 0,
                    "memory": self.memory(case), "fault": True}
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise RuntimeError("did not return")
        return {"events": tuple(self.events), "ret": eax & MASK,
                "memory": self.memory(case), "fault": False}

    def memory(self, case):
        """The five cell words of every line, read back after the run."""
        machine = self.machine
        return tuple(sorted((line + 4 * offset, machine.r32(line + 4 * offset))
                            for line in case["lines"] for offset in range(CELLS)))


def model(case, mutation=None):
    """The observables from the case and the disassembly alone."""
    index = s32(case["index"])
    count = s32(case["count"])

    def result(events=(), ret=0, memory=None, fault=False):
        initial = {line + 4 * offset: (case["cells"][line][offset] or 0) & MASK
                   for line in case["lines"] for offset in range(CELLS)}
        if memory:
            initial.update(memory)
        return {"events": tuple(events), "ret": ret, "fault": fault,
                "memory": tuple(sorted(initial.items()))}

    if case["box"] == 0:
        return result([("assert", LINE_NONE)])
    if (case["kind"] & MASK) != KIND and mutation != "type_check_dropped":
        return result([("assert", LINE_KIND)])
    above = index > count
    if mutation == "bound_unsigned":
        above = (case["index"] & MASK) > (case["count"] & MASK)
    if above and mutation != "line_gate_dropped":
        return result([("assert", LINE_RANGE)])

    head = case["head"] & MASK
    if index > 0:
        if head == 0:
            return result(fault=True)           # the walk reads [0 + next]
        line = head
        counter = 0
        while True:
            nxt = case["nexts"][line]
            if mutation == "walk_uses_color_field":
                nxt = 0                         # the lines carry no colour here
            if nxt == 0:
                break                           # the last line stays
            counter += 1
            line = nxt
            if counter >= index:
                break
    else:
        line, counter = head, 0

    if mutation == "null_walk_assert_dropped" and line == 0:
        return result(fault=True)               # clearing reads through null
    if line == 0:
        return result([("assert", LINE_EMPTY)])
    if counter != index:
        return result([("assert", LINE_MISS)])

    events = []
    written = {}
    bound = 3 if mutation == "three_cells_only" else CELLS
    for offset in range(bound):
        cell = case["cells"][line][offset] or 0
        if cell != 0:
            line_no = FREE_LINE - 1 if mutation == "free_line_off_one" \
                else FREE_LINE
            if mutation != "free_skipped":
                events.append(("free", cell, line_no, 0, FREE_TAG))
            if mutation != "cell_zero_skipped":
                written[line + 4 * offset] = 0
    # EAX passes through the last SMemFree call when one ran; without any it
    # keeps the walk counter
    if mutation == "answer_zeroed":
        ret = 0
    elif events:
        ret = FREE_RET
    else:
        ret = counter
    return result(events, ret & MASK, written)


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    lines = [rig.line_base + 0x100 * i for i in range(8)]
    pool = rig.pool
    cases = fixed_cases(rig.box, lines, pool)
    while len(cases) < count:
        cases.append(random_case(rng, rig.box, lines, pool))
    rig.cases_run = len(cases)                      # what the ok line reports
    for number, case in enumerate(cases):
        try:
            rig.setup(case)
            got = rig.run(case)
        except RuntimeError as err:
            return f"case {number} FUN_{FUNC:08X}: {err}"
        want = model(case, mutation)
        for name in OBSERVABLES:
            if got[name] != want[name]:
                brief_got = brief(got[name])
                brief_want = brief(want[name])
                return (f"case {number} FUN_{FUNC:08X} {name}: "
                        f"got={brief_got} want={brief_want} "
                        f"spec={brief(case)}")
    return None


def brief(value, limit=240):
    """A bounded repr, so a long value still fits in one message."""
    text = repr(value)
    return text if len(text) <= limit else text[:limit] + "...)"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08X} textline_cell_free")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08X}.{mutation}: {caught}")


if __name__ == "__main__":
    main()