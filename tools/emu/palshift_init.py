# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_00476ea0 (palshift_init) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python palshift_init.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00476ea0

FUN_00476ea0 takes no arguments and ends in a plain `ret`; the only call site
`XrefsTo 0x476ea0` measured on 2026-12-19 is game_boot_init's boot sequence at
0044e2b9. Three blocks run in fixed order against a fake data-tables object:

* Block A reads the MonStats row count from [tables+0xa80] (tables = the pointer
  stored at 0x744304; collision.md line 1839 documents that word as the row
  count), asks the line-tagged allocator FUN_0040b380 for count*8 bytes with the
  source tag at 0x6d6f68 (".\GAME\PalShift.cpp") and line word 0x63, stores the
  answer over DAT_0x7b9578, zeroes it through the CRT memset (0x681ef0) and then
  writes the index into each entry's low dword — a table indexed by class.
* Block B clears the list head DAT_0x7b957c, asks file_open (FUN_00516e46) for
  "Data\Global\Monsters\RandTransforms.dat" (0x6d6fa0) with the stack words
  (&[EBP-4], mode 1), and when the open answers nonzero reads the open's word of
  the buffer at DAT_0x7b9580 in sizes of 0x1e00 through file_read_error_name
  (FUN_00516f85), closes the handle through file_close (FUN_00516e84) and sets
  the loaded flag DAT_0x7bb380 to 1. A zero open answer skips those three steps.
* Block C asks file_open for "Data\Global\Monsters\GreenBlood.dat" (0x6d6f7c)
  with (&[EBP-8], mode 1) and, on a nonzero answer, allocates 0x100 bytes with
  the same tag at line word 0x52 into DAT_0x7bb384, zeroes them, reads 0x100 of
  the open's word into them and closes. The flag keeps whatever value it had.

The fixed cases carry a count of 0 (the entry loop skips), counts that fill the
table, both opens succeeding, each failing alone and both failing — the four
combinations the two gates produce — plus wider tables. Random draws vary the
count and pick the open answers from the same pool. EDI/ESI/EBX come back as
they went in; EBP is the frame chain the harness seeded; ECX ends 0 on each
path (the open setups clear it); EDX ends on the last handle or, when GreenBlood
is missing, on its path pointer; EAX ends on whatever the last callee the path
ran returned. The oracle compares a call log, the planted words including each
global's before/after, both frame out slots, the entry table itself and those
final registers per case against a transcription of the instructions; ten
planted model defects are each caught by that run at the default count and at
`--count 1`.

The four callees are hooked with the stack shapes their real epilogues consume
(open two words, read two words, close none) and the allocator hands out
pre-assigned buffers filled with a stale word pattern, so a dropped memset or a
shifted index shows up as a word mismatch rather than as luck of the heap.
"""

import argparse
import hashlib
import os
import random
from collections import namedtuple
from pathlib import Path

from unicorn.x86_const import (
    UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP, UC_X86_REG_ECX, UC_X86_REG_EDX,
    UC_X86_REG_EIP, UC_X86_REG_EDI, UC_X86_REG_ESI, UC_X86_REG_ESP,
)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x476EA0
ALLOC = 0x40B380                    # the line-tagged allocator (celcmp.md), ret 8
OPEN = 0x516E46                     # file_open, ret 8; EDX the path, words (&out, mode)
READ = 0x516F85                     # file_read_error_name, ret 8; EDX the handle
CLOSE = 0x516E84                    # file_close, no stack word; EDX the handle
CLOSE_RET = 0xB00B_FACE             # the constant file_close's stub answers with

TABLES_GLOBAL = 0x744304            # the data-tables pointer (can-wear.md line 16)
G_TABLE = 0x7B9578                  # the class index table this function builds
G_LIST = 0x7B957C                   # the list head palshift_free releases
G_BUF = 0x7B9580                    # RandTransforms' read buffer
G_FLAG = 0x7BB380                   # "RandTransforms loaded" flag
G_BLOCK = 0x7BB384                  # GreenBlood's block

TAG_PALSHIFT = 0x6D6F68             # ".\\GAME\\PalShift.cpp" (game-strings.tsv line 802)
PATH_RAND = 0x6D6FA0                # "Data\\Global\\Monsters\\RandTransforms.dat"
PATH_GREEN = 0x6D6F7C               # "Data\\Global\\Monsters\\GreenBlood.dat"

LINE_A = 0x63                       # the allocation's source line word, Block A
LINE_C = 0x52                       # the allocation's source line word, Block C
SIZE_RAND = 0x1E00                  # RandTransforms' read size
SIZE_GREEN = 0x100                  # GreenBlood's block size
ROWS_A80 = 0xA80                    # the MonStats row count inside tables

STALE_WORD = 0xC3C3_C3C3            # what the buffers and globals hold before the call
EBX_IN = 0x0BAD_BEEF
ESI_IN = 0xDEAD_BEEF
EDI_IN = 0xFEED_FACE
CALL_LIMIT = 200_000

BASE = emu.STACK + emu.STACK_SIZE - 0x1000     # the harness's return-address slot minus one word
OUT_B = BASE - 12                              # &[EBP-4], Block B's out word
OUT_C = BASE - 16                              # &[EBP-8], Block C's out word

MUTATIONS = (
    "entries_stay_zero",            # the entry loop's index write does not land
    "entries_high_word_set",        # the index also lands in the entry's high word
    "memset_leaves_stale",          # the table keeps its stale pattern under the indices
    "flag_unconditional",           # DAT_0x7bb380 takes 1 even when the open failed
    "list_head_not_cleared",        # DAT_0x7b957c keeps the value it had
    "rand_read_size_wrong",         # RandTransforms' read asks for one more dword
    "green_alloc_line_wrong",       # GreenBlood's allocation is tagged line 0x53
    "green_store_missed",           # DAT_0x7bb384 keeps the value it had
    "close_returns_zero",           # the last close answers 0 and EAX ends there
    "tag_ptr_swapped",              # Block A's allocation is tagged with the GreenBlood path
)


Case = namedtuple("Case", "index rows h_b h_c table table_buf green initial")


def build_case(machine, index, rows, h_b, h_c):
    """One case: a fake tables object, pre-assigned buffers and each watched word planted."""
    case = Case(index, rows, h_b, h_c, None, None, None, {})
    table = machine.alloc(0xB00)                    # the fake data-tables object
    machine.w32(table + ROWS_A80, rows & 0xFFFF_FFFF)
    size = (rows * 8) & 0xFFFF_FFFF
    table_buf = machine.alloc(max(size, 1) + 0x20)  # what Block A's allocator will hand out
    green = machine.alloc(SIZE_GREEN + 0x20)        # what Block C's would hand out
    for buffer, span in ((table_buf, max(size, 1)), (green, SIZE_GREEN)):
        for word in range(span // 4):
            machine.w32(buffer + 4 * word, STALE_WORD)
    for address in (G_TABLE, G_LIST, G_BUF, G_FLAG, G_BLOCK):
        case.initial[address] = STALE_WORD
    case.initial[TABLES_GLOBAL] = table         # re-planted by each check below
    return case._replace(table=table, table_buf=table_buf, green=green)


class Rig:
    """Runs cases against the real code with the four callees scripted."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.alloc_queue = []
        machine.hook(ALLOC, self.on_alloc, 2)
        machine.hook(OPEN, self.on_open, 2)
        machine.hook(READ, self.on_read, 2)
        machine.hook(CLOSE, self.on_close, 0)

    def on_alloc(self, e):
        """The allocator: record size, tag pointer and line word; hand out the next buffer."""
        self.events.append(("alloc", e.mu.reg_read(UC_X86_REG_ECX),
                            e.mu.reg_read(UC_X86_REG_EDX), e.arg(0), e.arg(1)))
        return self.alloc_queue.pop(0)

    def on_open(self, e):
        """file_open: record path, mode and the out slot; answer from the case script."""
        n = sum(1 for ev in self.events if ev[0] == "open")     # B answers first, then C
        handle = self.pending[n] if n < len(self.pending) else 0
        self.events.append(("open", e.mu.reg_read(UC_X86_REG_EDX), e.arg(1), e.arg(0)))
        if handle:
            self.machine.w32(e.arg(0), handle)
        return handle

    def on_read(self, e):
        """file_read_error_name: record buffer, size and the handle word in EDX."""
        self.events.append(("read", e.arg(0), e.arg(1), e.mu.reg_read(UC_X86_REG_EDX)))
        return 0

    def on_close(self, e):
        """file_close: record the handle; its answer is what EAX ends on when a path runs it last."""
        self.events.append(("close", e.mu.reg_read(UC_X86_REG_EDX)))
        return CLOSE_RET


def simulate(case, mutation=None):
    """A transcription of the instructions against a copy of the planted memory."""
    mem = dict(case.initial)

    def wr(addr, value):
        mem[addr] = value & 0xFFFF_FFFF

    events = []
    entries = []
    rows = case.rows & 0xFFFF_FFFF

    size = (rows * 8) & 0xFFFF_FFFF                 # count*8, the ESI of Block A
    tag = PATH_GREEN if mutation == "tag_ptr_swapped" else TAG_PALSHIFT
    events.append(("alloc", size, tag, LINE_A, 0))
    wr(G_TABLE, case.table_buf)                     # the store at 0x476ecf
    for index in range(rows):                       # the entry loop under a signed gate
        value = index if mutation != "entries_stay_zero" else 0
        entries.append((value, index if mutation == "entries_high_word_set" else (
            STALE_WORD if mutation == "memset_leaves_stale" else 0)))

    wr(G_LIST, STALE_WORD if mutation == "list_head_not_cleared" else 0)
    events.append(("open", PATH_RAND, 1, OUT_B))
    answer_b = case.h_b
    eax = 0
    if answer_b:
        events.append(("read", G_BUF, SIZE_RAND + (mutation == "rand_read_size_wrong"), answer_b))
        events.append(("close", answer_b))
        wr(G_FLAG, 1)                               # the store at 0x476f38
    elif mutation == "flag_unconditional":
        wr(G_FLAG, 1)

    events.append(("open", PATH_GREEN, 1, OUT_C))
    if case.h_c:                                    # a failed open skips to the epilogue
        line = LINE_C + (mutation == "green_alloc_line_wrong")
        events.append(("alloc", SIZE_GREEN, TAG_PALSHIFT, line, 0))
        if mutation != "green_store_missed":
            wr(G_BLOCK, case.green)
        events.append(("read", case.green, SIZE_GREEN, case.h_c))
        eax = CLOSE_RET if mutation != "close_returns_zero" else 0
        events.append(("close", case.h_c))

    return {"events": events, "mem": mem, "entries": entries,
            "regs": {"eax": eax & 0xFFFF_FFFF,
                     "edx": (case.h_c if case.h_c else PATH_GREEN) & 0xFFFF_FFFF}}


def check(number, machine, rig, case, mutation):
    """Plant, simulate the claim, run the real code and demand agreement."""
    for addr, value in case.initial.items():
        machine.w32(addr, value)
    for addr in (OUT_B, OUT_C):                     # stale under both frame out slots
        machine.w32(addr, STALE_WORD)
    want = simulate(case, mutation)
    rig.events = []
    rig.pending = [case.h_b, case.h_c]
    rig.alloc_queue = [case.table_buf, case.green]
    try:
        machine.call(ADDR, limit=CALL_LIMIT,
                     regs={"ebx": EBX_IN, "esi": ESI_IN, "edi": EDI_IN})
    except RuntimeError as err:
        raise SystemExit(f"case {number}: emu fault at tables {case.table:#x}: {err}") from None
    if list(rig.events) != want["events"]:
        raise SystemExit(f"case {number}: call log {list(rig.events)}, want {want['events']}")
    for addr in case.initial:
        expected = want["mem"].get(addr, case.initial[addr]) & 0xFFFF_FFFF
        got = machine.r32(addr)
        if got != expected:
            raise SystemExit(f"case {number}: word at {addr:#x} is {got:#x}, want {expected:#x}")
    for addr, answer in ((OUT_B, case.h_b), (OUT_C, case.h_c)):
        expected = STALE_WORD if not answer else answer & 0xFFFF_FFFF
        got = machine.r32(addr)
        if got != expected:
            raise SystemExit(f"case {number}: out word at {addr:#x} is {got:#x}, want {expected:#x}")
    for index, (low, high) in enumerate(want["entries"]):
        s = (case.table_buf + 8 * index) & 0xFFFF_FFFF
        got_low, got_high = machine.r32(s), machine.r32(s + 4)
        if got_low != low or got_high != high:
            raise SystemExit(f"case {number}: entry {index} is ({got_low:#x}, {got_high:#x}), "
                             f"want ({low:#x}, {high:#x})")
    registers = (("eax", UC_X86_REG_EAX, want["regs"]["eax"]),
                 ("ecx", UC_X86_REG_ECX, 0),               # the open setups clear it
                 ("edx", UC_X86_REG_EDX, want["regs"]["edx"]),
                 ("esp", UC_X86_REG_ESP, BASE),
                 ("ebp", UC_X86_REG_EBP, 0),
                 ("ebx", UC_X86_REG_EBX, EBX_IN),
                 ("esi", UC_X86_REG_ESI, ESI_IN),
                 ("edi", UC_X86_REG_EDI, EDI_IN))
    for name, register, expected in registers:
        got = machine.mu.reg_read(register)
        if got != expected:
            raise SystemExit(f"case {number}: final {name.upper()} is {got:#x}, want {expected:#x}")
    eip = machine.mu.reg_read(UC_X86_REG_EIP)
    if eip != emu.RET_MAGIC:
        raise SystemExit(f"case {number}: eip is {eip:#x}, not the return magic")


def fixed_cases(machine):
    """The shapes that pin each claim, so `--count 1` proves the same ground."""
    cases = []
    cases.append(build_case(machine, 0, 4, 0xBEEF_0001, 0xFACE_0002))   # both opens run
    cases.append(build_case(machine, 1, 3, 0xBEEF_0003, None))          # GreenBlood missing
    cases.append(build_case(machine, 2, 2, None, 0xFACE_0004))          # RandTransforms missing
    cases.append(build_case(machine, 3, 1, None, None))                 # both missing
    cases.append(build_case(machine, 4, 0, 0xBEEF_0005, 0xFACE_0006))   # an empty table
    cases.append(build_case(machine, 5, 16, None, 0xFACE_0007))         # a wider table
    return cases


def random_case(machine, rng, index):
    """A random draw from the same pools."""
    return build_case(machine, index, rng.randrange(0, 25),
                      rng.choice((None, 0xBEEF_0100 + index)),
                      rng.choice((None, 0xFACE_0200 + index)))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261219)
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0 (the fixed cases run regardless)")

    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    cases = fixed_cases(machine)
    rng = random.Random(args.seed)
    while len(cases) < args.count:
        cases.append(random_case(machine, rng, len(cases)))

    for number, case in enumerate(cases):
        check(number, machine, rig, case, None)
    print(f"ok: {len(cases)} cases for FUN_{ADDR:08x} (palshift_init)")

    if args.mutation_check:
        caught = 0
        for mutation in MUTATIONS:
            bad = None
            for number, case in enumerate(cases):
                try:
                    check(number, machine, rig, case, mutation)
                except SystemExit as err:
                    bad = str(err)
                    break
            if bad is None:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            caught += 1
            print(f"caught FUN_{ADDR:08x}.{mutation}: {bad}")
        print(f"ok: {caught} mutations caught for FUN_{ADDR:08x}")


if __name__ == "__main__":
    main()