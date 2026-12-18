# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0041d3b0 (sig_record_build) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python sig_record_build.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0041d3b0

FUN_0041d3b0 takes ECX the address of an out slot, EDX a data buffer and one
stack word (cleaned by RET 0x4), from the SSignature area —
the second allocation carries ".\\SOURCE\\SSignature.cpp" at 0x6cf388: it runs
storm_mem_alloc (FUN_00413020, chat-ignorelist.md:28 documents its
(size, file, line, flags) shape) with (0x78, "new" at 0x6cc82c, -1, 0), stores
the block into the out slot and fills it: +0 the data pointer, +4 the stack
word, +8 zero, +0xc data+4. Then a second storm_mem_alloc call (pushes three
words only — data+4, the SSignature string, line 0x57 — while the allocator
exits with RET 0x10; the oracle confirms the frame still balances) writes its
result into +0x10, and sha1_init (FUN_00425d90, names.tsv) initialises the
embedded region at block+0x18. The function returns whatever sha1_init leaves.
Callers: strong_sig_context_build FUN_0041d7d0 at 0x41d7e3 (named, names.tsv)
and an unnamed FUN_00415bb0 at 0x415c1a. The oracle hooks storm_mem_alloc and
sha1_init, scripts out-slot junk, data buffers and stack words, and compares
the allocation log with a Python model plus the filled fields of both blocks.
Six planted defects — a missing second allocation, an unstored out slot, the
stack word at the wrong offset, a tail link without the +4, sha1 initialised on
the block start and a wrong first-allocation size — each diverge on a fixed
case. Checks game.exe only; d2d has no counterpart yet.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x41D3B0
STORM_MEM_ALLOC = 0x413020      # (size, file, line, flags); exits RET 0x10
SHA1_INIT = 0x425D90            # ECX the region, no stack words
TAG_NEW = 0x6CC82C              # reads "new" — the first call's second argument
SIG_FILE = 0x6CF388             # reads ".\\SOURCE\\SSignature.cpp"
FIRST_SIZE = 0x78               # the record block size
FIRST_LINE = -1                 # signed, as the game pushes it
SECOND_LINE = 0x57              # the second call's line word
OUT_JUNK = 0xCACAAAAA           # pre-set out-slot value a warm run must replace
SHA1_RET = 0xDA0ABA            # what the sha1_init stub answers back — also the function's EAX
MASK32 = 0xFFFFFFFF

MUTATIONS = ("second_alloc_missing", "out_not_stored", "stack_word_offset_wrong",
             "tail_link_no_plus_four", "sha1_on_block_start", "first_size_wrong")

mutation = None


class CaseFailure(Exception):
    pass


def fixed_cases():
    """A normal word, the zero word and a high bit word; the out slot starts as junk."""
    return [
        {"stack_word": 0x55, "data_kind": 0},
        {"stack_word": 0, "data_kind": 1},
        {"stack_word": 0xF0F1F2F3, "data_kind": 0},
    ]


def random_case(rnd):
    """A random unsigned word and one of the two data buffers."""
    return {"stack_word": rnd.randrange(1 << 32), "data_kind": rnd.randrange(2)}


def model(case, state):
    """The allocation-log entries and the expected block fields for one scripted case."""
    data = state["buffers"][case["data_kind"]]
    b1, b2 = (block & MASK32 for block in state["blocks"])
    log = [("alloc", FIRST_SIZE if mutation != "first_size_wrong" else 0x70, TAG_NEW, FIRST_LINE & MASK32)]
    if mutation != "second_alloc_missing":
        log.append(("alloc", (data + 4) & MASK32, SIG_FILE, SECOND_LINE))
    log.append(("sha1_init", b1 if mutation == "sha1_on_block_start" else b1 + 0x18))
    fields = {
        0: data,
        4: case["stack_word"],
        8: 0,
        0xC: data + 4,
        0x10: b2,
    }
    if mutation == "tail_link_no_plus_four":
        fields[0xC] = data
    if mutation == "stack_word_offset_wrong":
        fields[8] = case["stack_word"]
        fields[4] = 0
    out_expect = OUT_JUNK if mutation == "out_not_stored" else b1
    return log, fields, out_expect


def check_one(machine, state, case):
    """Script one case, run the function and compare with the model."""
    out = state["out"]
    machine.w32(out, OUT_JUNK)
    state["blocks"].clear()
    state["log"].clear()
    got = machine.call(FUNC, case["stack_word"], ecx=out, edx=state["buffers"][case["data_kind"]], limit=2000)
    b1 = state["blocks"][0] & MASK32
    log, fields, out_expect = model(case, state)
    if state["log"] != log:
        raise CaseFailure(f"case {case!r}: alloc log {state['log']}, model {log}")
    for offset, value in fields.items():
        actual = machine.r32(b1 + offset) & MASK32
        if actual != value & MASK32:
            raise CaseFailure(f"case {case!r}: block+{offset:#x} is {actual:#x}, expected {value & MASK32:#x}")
    stored = machine.r32(out) & MASK32
    if stored != out_expect & MASK32:
        raise CaseFailure(f"case {case!r}: out slot holds {stored:#x}, expected {out_expect & MASK32:#x}")
    if got != SHA1_RET:
        raise CaseFailure(f"case {case!r}: returned {got:#x}, the sha1_init answer")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
        raise CaseFailure(f"case {case!r}: post-call ESP {esp:#x}")


def check(machine, count):
    """Run the fixed cases and random padding up to count; returns the case count."""
    state = {"log": [], "out": machine.alloc(8), "blocks": [],
             "buffers": [machine.alloc(0x40) for _ in range(2)]}

    def storm_mem_alloc(_emu):
        """The allocator: log its first three words and hand out the scripted blocks."""
        args = tuple(_emu.arg(i) & MASK32 for i in range(3))
        state["log"].append(("alloc",) + args)
        block = machine.alloc(0x90 if len(state["blocks"]) == 0 else 0x40)
        state["blocks"].append(block)
        return block

    def sha1_init(_emu):
        """sha1_init: log the region and answer a fixed word."""
        state["log"].append(("sha1_init", _emu.mu.reg_read(UC_X86_REG_ECX) & MASK32))
        return SHA1_RET

    machine.hook(STORM_MEM_ALLOC, storm_mem_alloc, 4)
    machine.hook(SHA1_INIT, sha1_init, 0)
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
    print(f"ok: {check(emu.Emu(str(args.exe)), count)} cases for FUN_0041d3b0 sig_record_build")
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