# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00647e00 (skill_mastery_calc) of game.exe 1.14d against a model
written from its disassembly.

Run: cd tools/emu && .venv/bin/python skill_mastery_calc.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00647e00

FUN_00647e00 (0x647e00..0x647ed5) takes four stack words at [EBP+8],
[EBP+0xc], [EBP+0x10] and [EBP+0x14] and pops them itself (callee-cleanup,
RET 0x10). It picks the passive calc for a
skill's mastery stat. Its caller FUN_00646460 calls it three times per cast, so
the doc entry in skills.md frames it as the math / madm / macr passive (the
to-hit / damage / crit mastery stat, melee codes 0x156..0x158 and throw
codes 0x159..0x15b).

    param_1 = a unit (passed through to skill_calc_at)
    param_2 = the Skills.txt row index
    param_3 = the level
    param_4 = which mastery stat, 0 / 1 / 2

The body, seen in the disassembly of 0x647e00..0x647ed5 (DumpBytes and a
Ghidra decompile on 2026-12-14):

    00647e00  PUSH EBP; PUSH ESI                    ; frame + the kept row pointer
    00647e04  MOV ESI,[EBP+0xc]                     ; sidx = param_2 (the row index)
    00647e07  TEST ESI,ESI; JL ret0                 ; sidx < 0 -> 0
    00647e0b  MOV EAX,[0x744304]                    ; the shared table base
    00647e10  CMP ESI,[EAX+0xba0]; JGE ret0         ; sidx >= count -> 0
    00647e18  IMUL ESI,ESI,0x23c; ADD ESI,[EAX+0xb98]   ; the row, stride 0x23c
    00647e24  JNZ scan                              ; a null row -> 0
    00647e2d  CMP dword[EBP+0x10],0; JLE ret0       ; level <= 0 -> 0
    00647e33  ... param_4 in {0,1,2} picks the code pair; else -> 0
              sel 0 -> (0x156, 0x159); sel 1 -> (0x157, 0x15a); sel 2 -> (0x158, 0x15b)
    00647e6d  EDI = code0 (melee), [EBP+0x14] = code1 (throw)
    00647e73  EAX = 0; ECX = row + 0x98             ; scan five words, stride two bytes
              while word != EDI and word != EBX: EAX++, ECX += 2, while EAX < 5
    00647ea3  a match found in the five -> if index < 5 ...
    00647eb1  skill_calc_at(param_1, [row + 0xa4 + idx*4], param_2, param_3)
              (callee-cleanup, RET 0x10); its result is returned.
    otherwise the scan runs out -> return 0.

The oracle builds a synthetic table at the pointer in 0x744304 (+0xb98 the row
block base, +0xba0 the count), fills the selected row's five +0x98 words and its
+0xa4 dword block, runs game.exe's own code and hooks skill_calc_at (0x646ca0) as
a recorder that returns a sentinel. The observables are the value FUN_00647e00
returns (the sentinel when it reached skill_calc_at, else 0) and the full
skill_calc_at call (unit, calc offset +0xa4 + idx*4, skill index, level), which
pins the matched tag index and the arguments handed over. A
mutant plants one wrong rule in the model and is caught when the run disagrees on
a case. Checks game.exe only; d2d has no counterpart yet.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu

FUNC = 0x647E00
NAME = "skill_mastery_calc"
SKILL_CALC_AT = 0x646CA0        # skill_calc_at(unit, offset, skill, level); callee-cleanup, RET 0x10
GLOBAL = 0x744304              # the shared table-base pointer
BASE_FIELD = 0xB98            # +0xb98 the Skills.txt row-block base
COUNT_FIELD = 0xBA0           # +0xba0 the number of rows
STRIDE = 0x23C                # one Skills.txt record
TAGS_OFF = 0x98               # five mastery-tag words, two bytes each
OFFSET_BASE = 0xA4            # five calc offsets, four bytes each (offset_base + idx*4)
TBL_SIZE = 0x1000
SENTINEL = 0x1234ABCD         # what the hooked skill_calc_at hands back
UNIT_MAGIC = 0x2A100000       # a unit value passed straight through to skill_calc_at
CALL_LIMIT = 200_000

PAIRS = {0: (0x156, 0x159), 1: (0x157, 0x15A), 2: (0x158, 0x15B)}


def _offsets(seed):
    """Five distinct calc offsets for a fixed case."""
    return [(0x2000 + i * 0x100 + seed) & 0xFFFFFFFF for i in range(5)]


def fixed_cases():
    """Cases that pin each guard and the tag scan; each also drives at least one
    mutant to disagree with the run."""
    o = _offsets
    return [
        # sel 0 finds the melee tag at index 1: offset_ignores_index diverges here.
        {"skill_idx": 1, "level": 3, "selector": 0, "count": 4,
         "tags": [0x0100, 0x0156, 0x9999, 0x7777, 0x8888], "offsets": o(1)},
        # sel 2 finds the throw tag only at index 4: scan_limit_four diverges here.
        {"skill_idx": 2, "level": 1, "selector": 2, "count": 3,
         "tags": [0x0007, 0x0008, 0x0009, 0x000A, 0x015B], "offsets": o(2)},
        # sel 0 has the melee tag but not any of selector 1's codes:
        # selector_codes_swap diverges here.
        {"skill_idx": 0, "level": 2, "selector": 0, "count": 5,
         "tags": [0x0156, 0x4242, 0x4343, 0x4444, 0x4545], "offsets": o(3)},
        # level 0 with a matching tag: the real body returns 0; level_guard_drop diverges.
        {"skill_idx": 0, "level": 0, "selector": 0, "count": 3,
         "tags": [0x0156, 0x0202, 0x0303, 0x0404, 0x0505], "offsets": o(4)},
        # index one past the count: the real body returns 0; count_guard_off_by_one diverges.
        {"skill_idx": 3, "level": 2, "selector": 0, "count": 3,
         "tags": [0x0156, 0x0202, 0x0303, 0x0404, 0x0505], "offsets": o(5)},
        # selector 3 is out of range: the real body returns 0; invalid_selector_passes diverges.
        {"skill_idx": 1, "level": 2, "selector": 3, "count": 4,
         "tags": [0x0100, 0x0200, 0x0300, 0x0158, 0x9999], "offsets": o(6)},
        # a row with no matching tag anywhere: the scan runs out -> 0.
        {"skill_idx": 0, "level": 1, "selector": 1, "count": 2,
         "tags": [0x0111, 0x2222, 0x3333, 0x4444, 0x5555], "offsets": o(7)},
    ]


def random_case(rng):
    """A row index that may be negative or one past the count, a level of any
    sign, a selector in and out of range, and words drawn over the whole word."""
    count = rng.randrange(0, 8)
    style = rng.random()
    if style < 0.15:
        skill_idx = -rng.randrange(1, 4)                    # negative -> rejected
    elif style < 0.35:
        skill_idx = count                                   # the boundary index
    else:
        skill_idx = rng.randrange(0, max(count + 1, 1))     # in range
    level = rng.choice([0, -1, -5, 1, 2, 3, rng.getrandbits(8)])
    selector = rng.choice([0, 1, 2, 3, 4, rng.getrandbits(2), rng.getrandbits(3)])
    tags = [(rng.getrandbits(16) & 0xFFFF) for _ in range(5)]
    offsets = [rng.getrandbits(32) for _ in range(5)]
    return {"skill_idx": skill_idx, "level": level, "selector": selector,
            "count": count, "tags": tags, "offsets": offsets}


def want(case, mutation=None):
    """What the function should leave behind, from the disassembly and the case
    inputs only: the value it returns and the calc offset it hands to
    skill_calc_at. The offset stays None when skill_calc_at is never reached."""
    sidx = case["skill_idx"]
    count = case["count"]
    level = case["level"]
    selector = case["selector"]
    tags = case["tags"]
    offsets = case["offsets"]

    limit_index = count + 1 if mutation == "count_guard_off_by_one" else count
    if sidx < 0 or sidx >= limit_index:
        return (0, [])

    if selector in PAIRS:
        melee, throw = PAIRS[selector]
        if mutation == "selector_codes_swap" and selector == 0:
            melee, throw = PAIRS[1]
    elif mutation == "invalid_selector_passes":
        melee, throw = PAIRS[2]
    else:
        return (0, [])

    if level < 1 and mutation != "level_guard_drop":
        return (0, [])

    scan_stop = 4 if mutation == "scan_limit_four" else 5
    idx = None
    for i in range(scan_stop):
        if tags[i] == melee or tags[i] == throw:
            idx = i
            break
    if idx is None:
        return (0, [])

    off = offsets[0] if mutation == "offset_ignores_index" else offsets[idx]
    return (SENTINEL, [(UNIT_MAGIC, off, sidx, level)])


OBSERVABLES = ("ret", "calls")

MUTATIONS = ("count_guard_off_by_one", "level_guard_drop", "invalid_selector_passes",
             "scan_limit_four", "offset_ignores_index", "selector_codes_swap")


def describe(key, got, want_value):
    if isinstance(got, int) and isinstance(want_value, int):
        return f"got=0x{got:08x} want=0x{want_value:08x}"
    return f"got={got!r} want={want_value!r}"


class Rig:
    """One emulator; each case builds a fresh table and row block, then runs the
    real function with skill_calc_at hooked as a recorder."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.recorded = None
        self.machine.hook(SKILL_CALC_AT, self._calc, 4)   # four stack words, the callee pops them

    def _calc(self, e):
        self.recorded = (e.arg(0), e.arg(1), e.arg(2), e.arg(3))   # unit, offset, skill, level
        return SENTINEL

    def run(self, case):
        m = self.machine
        self.recorded = None
        tables = m.alloc(TBL_SIZE)
        n_rows = max(case["count"] + 1, 1)               # one extra so the boundary row exists
        rows = m.alloc(n_rows * STRIDE)
        m.w32(GLOBAL, tables)
        m.w32(tables + BASE_FIELD, rows)
        m.w32(tables + COUNT_FIELD, case["count"])
        sidx = case["skill_idx"]
        if 0 <= sidx < n_rows:
            row = rows + sidx * STRIDE
            m.mu.mem_write(row + TAGS_OFF, struct.pack("<5H", *(tag & 0xFFFF for tag in case["tags"])))
            m.mu.mem_write(row + OFFSET_BASE, struct.pack("<5I", *case["offsets"]))
        ret = m.call(FUNC, UNIT_MAGIC, sidx, case["level"], case["selector"], limit=CALL_LIMIT)
        if m.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{FUNC:08x} did not return within the budget")
        calls = [self.recorded] if self.recorded is not None else []
        return {"ret": ret & 0xFFFFFFFF, "calls": calls}


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want_ret, want_calls = want(case, mutation)
        expected = {"ret": want_ret, "calls": want_calls}
        for key in OBSERVABLES:
            if got[key] != expected[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"{describe(key, got[key], expected[key])}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=200)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != \
            "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf":
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    fixed = len(fixed_cases())
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:120]}")


if __name__ == "__main__":
    main()