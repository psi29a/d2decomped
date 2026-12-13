# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_004dc270 (player_list_head_new) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python player_list_head_new.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004dc270

FUN_004dc270 is the head allocator of collision.md's batch-25 pair (its sibling
FUN_004dc2b0 frees a chain): no arguments, it asks FUN_0040b380 for a 4-byte
block attributed to ".\UNIT\PlayerList.cpp" at line 0x25, a null answer reports
line 0x27 and exits, and the fresh head is stored 0 and returned.

The oracle hooks the allocator (two stack words, `RET 0x8`), the report and the
exit like the other fatal-path oracles do, and scripts the allocator's answer:
either a pointer into the STUB region pre-filled with a sentinel (so a skipped
zero shows up) or null. Observations are the call log — the size, the file
string, the line and its extra argument, then the report's line and text and
exit's code — plus EAX and the memory at the returned head on a normal run.
Two fixed cases walk a good answer and a null one; each planted defect diverges
on at least one of them.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x4DC270
ALLOC = 0x40B380                           # FUN_0040b380(size in ECX, file in EDX, line and extra on the stack; RET 0x8)
FORMATTER = 0x408090                        # FUN_00408090: the constant in, a site dword out
REPORT = 0x408A60                           # FUN_00408a60(text, site): the fatal report
EXIT = 0x681E09                             # FUN_00681e09(code): the game's exit path
TEXT = 0x6CC837                             # DAT_006cc837, the empty string
SITE_FAKE = 0x1234                          # what the hooked formatter hands back as a site
FILE_ADDR = 0x6DB9A4                        # ".\UNIT\PlayerList.cpp"
LINE = 0x25                                 # the allocation's line constant
FATAL_LINE = 0x27                           # the null allocation's report constant
EXIT_CODE = 0xFFFFFFFF                      # exit(-1), as an unsigned dword
SIZE = 4                                    # the head's size in dwords
SENTINEL = 0xDEADBEEF


class CaseFailure(Exception):
    pass


class World:
    def __init__(self, machine):
        self.machine = machine
        self.events = []                    # ("alloc", ecx, edx, line, extra) / ("fmt", line) / ("report", text, site) / ("exit", code)
        self.answer = 0                     # what the scripted allocator hands back
        self.exited = False
        machine.hook(ALLOC, self._alloc, 2)
        machine.hook(FORMATTER, self._fmt, 1)
        machine.hook(REPORT, self._report, 0)
        machine.hook(EXIT, self._exit, 0)

    def _alloc(self, e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF
        edx = e.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF
        self.events.append(("alloc", ecx, edx, e.arg(0), e.arg(1)))
        return self.answer

    def _fmt(self, e):
        self.events.append(("fmt", e.arg(0)))
        return SITE_FAKE

    def _report(self, e):
        self.events.append(("report", e.arg(0), e.arg(1)))
        return 0

    def _exit(self, e):
        self.exited = True
        self.events.append(("exit", e.arg(0)))
        e.mu.emu_stop()
        return 0


def build_ctx(machine, head_addr):
    """A case: the scripted allocator answer; a real head block is pre-filled with the sentinel."""
    if head_addr:
        machine.mu.mem_write(head_addr, struct.pack("<I", SENTINEL))
        answer = head_addr
    else:
        answer = 0
    return {"answer": answer}


def predict(ctx, mutation):
    """What a model of this entry emits for one case; `mutation` bends the logic
    and must diverge on some fixed case."""
    events = []
    size = 8 if mutation == "size_is_dwords" else SIZE
    line = 0x26 if mutation == "line_constant_off_by_one" else LINE
    file_addr = FILE_ADDR ^ 1 if mutation == "file_string_off_by_one_byte" else FILE_ADDR
    events.append(("alloc", size, file_addr, line, 0))
    if ctx["answer"] == 0 and mutation != "skips_null_check":
        events += [("fmt", FATAL_LINE), ("report", TEXT, SITE_FAKE)]
        if mutation != "no_exit_after_report":
            events.append(("exit", EXIT_CODE))
    return events


def check_case(world, ctx, mutation=None):
    world.answer = ctx["answer"]
    want = predict(ctx, mutation)
    machine = world.machine
    world.events = []
    world.exited = False
    eax = machine.call(ADDR, limit=200)
    halted = world.exited or machine.mu.reg_read(UC_X86_REG_EIP) == emu.RET_MAGIC
    got = list(world.events)
    if ctx["answer"]:
        got.append(("stored", machine.r32(ctx["answer"])))
        got.append(("eax", eax & 0xFFFFFFFF))
        want.append(("stored", 0))
        want.append(("eax", ctx["answer"]))
    diffs = []
    if not halted:
        diffs.append("instruction cap: the run neither returned nor exited")
    if got != want:
        diffs.append(f"observations: got {got}, model says {want}")
    if diffs:
        raise CaseFailure(f"{mutation or 'model'}: " + "; ".join(diffs))


# Fixed scenarios; each bend below must diverge from at least one of them.
FIXED_CASES = [
    (emu.STUB + 0x8000, SENTINEL),     # the allocation succeeds: a zeroed head returns
    (None, None),                      # a null answer: fatal line 0x27, report, exit(-1)
]

# Model defects; each must diverge from the real code on at least one fixed case.
MUTATIONS = [
    ("skips_null_check", "a null allocation is stored into instead of reported"),
    ("line_constant_off_by_one", "the allocation asks for line 0x26"),
    ("file_string_off_by_one_byte", "the file string's address loses one bit"),
    ("size_is_dwords", "the size passes as 8 dwords instead of 4"),
    ("no_exit_after_report", "the report runs without the exit(-1) that follows"),
]


def random_case(rng):
    if rng.random() < 0.5:
        return None, None
    offset = rng.randrange(0x1000, 0x8000) & ~0xF
    return emu.STUB + offset, SENTINEL


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=20261213)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    world = World(machine)
    rng = random.Random(args.seed)
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        head, _ = random_case(rng)
        cases.append((head, None))

    for case_index, (head, _) in enumerate(cases):
        ctx = build_ctx(machine, head)
        try:
            check_case(world, ctx)
        except CaseFailure as e:
            raise SystemExit(f"case {case_index}: FAIL: {e}") from None
    print(f"{len(cases)} cases ok")

    if not args.mutation_check:
        return

    uncaught = []
    for name, _ in MUTATIONS:
        caught_at = None
        for case_index, (head, _) in enumerate(FIXED_CASES):
            ctx = build_ctx(machine, head)
            try:
                check_case(world, ctx, mutation=name)
            except CaseFailure:
                caught_at = case_index
                break
        if caught_at is None:
            print(f"mutant {name}: NOT CAUGHT")
            uncaught.append(name)
        else:
            print(f"mutant {name}: caught by fixed case {caught_at}")

    if uncaught:
        raise SystemExit(f"mutants not caught: {', '.join(uncaught)}")


if __name__ == "__main__":
    main()