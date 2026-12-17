# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0044dff0 (net_join_deadline_expired) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python net_join_deadline_expired.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0044dff0

FUN_0044dff0 takes ECX a pair of dwords `{+0 base, +4 length}` and answers
whether the time in it has run out (net-join.md: "Returns 1 when the length is 0
or the time has run out (`base + length` at or below `GetTickCount`, unsigned);
then both dwords are cleared. Otherwise returns 0"). The oracle scripts GetTickCount
(`[0x6cc260]`, debug-overlay-frame.md) through a trampoline that loads the tick and
a call counter from fixed data cells, so the immediate stays put while each case
swaps in its own values. A zero length answers 1 before the tick is read and leaves
the pair untouched; otherwise `end = base + length` wraps in 32 bits and an unsigned
`tick >= end` clears both dwords and answers 1, while a live pair keeps its values
and answers 0 — the discarded `end - tick` the code computes and drops. The
pair's own fields, EDI and the stack are checked around each case. Only caller
FUN_00455510 (net-join.md). Checks game.exe only: d2d has no counterpart here.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EDI, UC_X86_REG_EIP, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x44DFF0
TICK_SLOT = 0x6CC260                 # the import pointer the code calls through
TRAMPOLINE = emu.STUB + 0x4000       # past the import-slot region of the stub page
CNT_CELL = emu.STUB + 0x4010         # how many times the trampoline ran
VAL_CELL = emu.STUB + 0x4014         # the tick it hands back
MASK32 = 0xFFFFFFFF
STACK_BASE = emu.STACK + emu.STACK_SIZE - 0x1000
EDI_IN = 0xFEEDFACE


class CaseFailure(Exception):
    pass


def build(machine, case):
    block = machine.alloc(8)
    machine.w32(block + 0, case["base"])
    machine.w32(block + 4, case["length"])
    # Fixed immediates in the trampoline; each case swaps the two cells.
    machine.w32(CNT_CELL, 0)
    machine.w32(VAL_CELL, case["tick"])
    machine.mu.mem_write(TRAMPOLINE, b"\xFF\x05" + struct.pack("<I", CNT_CELL)
                       + b"\xA1" + struct.pack("<I", VAL_CELL) + b"\xC3")
    machine.w32(TICK_SLOT, TRAMPOLINE)
    case["_block"] = block
    return block


def predict(case, mutation=None):
    """The answer and the pair afterwards; a bent defect only changes the model."""
    base, length = case["base"], case["length"]
    tick = case["tick"]
    end = (base + length) & MASK32
    if length == 0:
        # the zero path answers before reading the tick and leaves the pair alone
        pair = (0, 0) if mutation == "zero_length_cleared" else (base & MASK32, length)
        return {"eax": 1, "ticks": 0, "pair": pair}
    expired = tick >= end                          # unsigned; a tie expires
    if mutation == "boundary_strict":              # the tie keeps the pair alive
        expired = tick > end
    elif mutation == "comparison_signed":          # a signed reading of the same words
        def s(v):
            return v - MASK32 if v & 0x80000000 else v
        expired = s(tick) >= s(end)
    if expired:
        pair = (base & MASK32, length) if mutation == "expiry_does_not_clear" else (0, 0)
        return {"eax": 1, "ticks": 1, "pair": pair}
    if mutation == "live_path_stores_remaining":   # end - tick written back over base
        return {"eax": 0, "ticks": 1, "pair": ((end - tick) & MASK32, length)}
    return {"eax": 0, "ticks": 1, "pair": (base & MASK32, length)}


def run_one(machine, case):
    build(machine, case)
    mutation = case.get("mutation")
    machine.call(FUNC, ecx=case["_block"], limit=400, regs={"edi": EDI_IN})
    want = predict(case, mutation)
    diffs = []
    eax = machine.mu.reg_read(UC_X86_REG_EAX) & MASK32
    if eax != (want["eax"] & MASK32):
        diffs.append(f"EAX {eax:#x} != model {want['eax']:#x}")
    ticks = machine.r32(CNT_CELL)
    if ticks != want["ticks"]:
        diffs.append(f"the tick getter ran {ticks} times, the model says {want['ticks']}")
    got_base = machine.r32(case["_block"] + 0)
    got_length = machine.r32(case["_block"] + 4)
    if (got_base, got_length) != want["pair"]:
        diffs.append(f"the pair holds ({got_base:#x}, {got_length:#x}), "
                     f"the model says ({want['pair'][0]:#x}, {want['pair'][1]:#x})")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != STACK_BASE:
        diffs.append(f"ESP {esp:#x} != the entry stack {STACK_BASE:#x}")
    edi = machine.mu.reg_read(UC_X86_REG_EDI)
    if edi != EDI_IN:
        diffs.append(f"EDI changed: {edi:#x}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append("EIP is not the return magic")
    if diffs:
        raise CaseFailure(f"{mutation or 'model'} ({case['tag']}): " + "; ".join(diffs))


MUTATIONS = [
    ("zero_length_cleared", "the zero-length path clears the pair too"),
    ("boundary_strict", "a tick equal to end keeps the pair alive"),
    ("comparison_signed", "tick and end compare as signed words"),
    ("expiry_does_not_clear", "an expiry answers 1 but leaves the pair in place"),
    ("live_path_stores_remaining", "the live path writes end - tick back over base"),
]


def fixed_cases():
    """Each case names the bend it pins; each defect diverges on one of them."""
    return [
        {"tag": "zero length untouched", "base": 0x12345678, "length": 0, "tick": 0xDEADBEEF},
        {"tag": "the tie expires", "base": 0x2000, "length": 0x100, "tick": 0x2100},
        {"tag": "live pair keeps its values", "base": 0x100, "length": 0x400, "tick": 0x4FF},
        {"tag": "negative tick against a positive end", "base": 0x3FFFFFF0, "length": 0x10, "tick": 0xC0000000},
        {"tag": "end wraps above 0x80000000", "base": 0x7FFFFFFF, "length": 2, "tick": 0x7FFFFFFE},
        {"tag": "end wraps near zero", "base": 0xFFFFFFFF, "length": 0x20, "tick": 0x30},
    ]


def random_case(rng):
    base = rng.choice([rng.randrange(0, MASK32), rng.randrange(0, 0xFFFF), 0xFFFFFFF0])
    length = rng.choice([0, rng.randrange(1, 0x2000), rng.randrange(1, 0x10000)])
    end = (base + length) & MASK32
    if length == 0:
        tick = rng.randrange(0, MASK32)
    else:
        near = max(end - 1, 0)
        tick = rng.choice([near, end, (end + 1) & MASK32, rng.randrange(0, MASK32)])
    return {"tag": "random", "base": base, "length": length, "tick": tick}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=20261217)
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
    rng = random.Random(args.seed)
    cases = list(fixed_cases())
    while len(cases) < args.count:
        cases.append(random_case(rng))

    for case_index, case in enumerate(cases):
        try:
            run_one(machine, case)
        except CaseFailure as err:
            raise SystemExit(f"case {case_index} ({case['tag']}): FAIL: {err}") from None
    print(f"{len(cases)} cases ok for FUN_0044dff0 net_join_deadline_expired")

    if not args.mutation_check:
        return

    uncaught = []
    for name, _ in MUTATIONS:
        caught_at = None
        for case_index, case in enumerate(fixed_cases()):
            bent = dict(case)
            bent["mutation"] = name
            try:
                run_one(machine, bent)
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