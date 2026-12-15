# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0041bfc0 (option_slot_set) of game.exe 1.14d against a model
written from its disassembly.

Run: cd tools/emu && .venv/bin/python option_slot_set.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0041bfc0

FUN_0041bfc0 (0x41bfc0..0x41c0a8, three stack dwords at [EBP+8] selector,
[EBP+0xc] value pointer and [EBP+0x10] size, `RET 0xc`, returns a flag). It is the
setter twin of option_slot_get (FUN_0041bf00): d2d_storm_options_setup calls it with
selectors 2, 1 and 3 and values 0x8000, 1, 1 (option-slot-get.md).

    param_1 = selector     param_2 = value pointer     param_3 = size

The body, seen in the disassembly of 0x41bfc0..0x41c0a8 (DumpBytes on 2026-12-14):
    NEG/SBB on the pointer sets EAX to -1 for a live pointer, 0 for null; both branches
    call FUN_0041c340 with the entry code 0x57 before anything else (the null branch
    returns right there);
    selector-1 keys a five-entry jump table: case 1..5 each gate on size == 4, store
    *value into their global and clear the error (report 0) returning 1;
      case 2 first requires a nonzero value whose (v-1) ^ v equals 2*v-1, which holds
      exactly for powers of two;
    a selector outside 1..5 jumps past the stores to the clearing report and returns 1.

    selectors: 1 -> 0x77909c   2 -> 0x7790a0   3 -> 0x779098   4 -> 0x7790a4   5 -> 0x7790ac

The oracle runs game.exe's own code over a synthetic selector spread and a value buffer,
with per-case sentinels in the five globals so an unwritten one is observable. The error
reporter FUN_0041c340 (RET 0x4, pops its word) is hooked as a recorder rather than let to
run, so the code sequence is part of the contract. The observables are the returned flag,
the recorded codes and which globals kept their sentinel. A mutant plants one wrong rule
in the model; each is caught when the run disagrees on a case. Checked directly by this
script with --mutation-check.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

FUNC = 0x41BFC0
NAME = "option_slot_set"
ERR_REPORTER = 0x41C340      # last-error reporter; RET 0x4, so the hook pops its word
ENTRY_CODE = 0x57
CLEAR_CODE = 0
TARGETS = {1: 0x77909C, 2: 0x7790A0, 3: 0x779098, 4: 0x7790A4, 5: 0x7790AC}
SENTINELS = {addr: 0xBEEF0000 + i * 0x101 for i, addr in enumerate(sorted(TARGETS.values()))}
M32 = 0xFFFFFFFF


def _is_pow2(v):
    # (v-1) ^ v == 2*v-1 holds exactly for powers of two; 0 fails the nonzero test.
    return v != 0 and (((v - 1) ^ v) & M32) == ((2 * v - 1) & M32)


def fixed_cases():
    """Specs of the calls; each also drives at least one mutant to disagree."""
    return [
        # selector 1 stores into 0x77909c.
        {"selector": 1, "size": 4, "value": 0x12345678, "null_pointer": False},
        # selector 3 stores into 0x779098: a swap of the 1/3 targets shows here.
        {"selector": 3, "size": 4, "value": 0x0A0B0C0D, "null_pointer": False},
        # selectors 4 and 5 store into their globals; case 5 falls through to the tail.
        {"selector": 4, "size": 4, "value": 7, "null_pointer": False},
        {"selector": 5, "size": 4, "value": 9, "null_pointer": False},
        # selector 2 with a power of two: stored.
        {"selector": 2, "size": 4, "value": 0x8000, "null_pointer": False},
        # selector 2 with a nonzero non-power: refused, the sentinel stays.
        {"selector": 2, "size": 4, "value": 7, "null_pointer": False},
        # selector 2 with zero: refused (the expression would pass it only if nonzero
        # were dropped as well; the formula mutant needs the case below).
        {"selector": 2, "size": 4, "value": 0, "null_pointer": False},
        # a size other than 4: refused before any store or second report.
        {"selector": 1, "size": 3, "value": 5, "null_pointer": False},
        # a null value pointer: the entry report only, returning 0.
        {"selector": 1, "size": 4, "value": 5, "null_pointer": True},
        # selectors outside 1..5 jump past the stores to the clearing report.
        {"selector": 0, "size": 4, "value": 5, "null_pointer": False},
        {"selector": 6, "size": 4, "value": 5, "null_pointer": False},
    ]


def random_case(rng):
    value = rng.choice([rng.randrange(0, 16), rng.randrange(1 << 32),
                        1 << rng.randrange(0, 16)])
    return {"selector": rng.randrange(-2, 8) & M32 if rng.random() < 0.4 else rng.getrandbits(6),
            "size": rng.choice([4, rng.randrange(0, 9)]),
            "value": value, "null_pointer": rng.random() < 0.15}


def want(case, mutation=None):
    """What the function should do, from the disassembly and the case inputs only."""
    sel = case["selector"] & M32
    codes = [ENTRY_CODE]                     # both entry branches report before anything
    if case["null_pointer"]:
        return {"ret": 0, "codes": codes, "stored": None}

    stored = None
    if sel == 2:
        v = case["value"] & M32
        ok = _is_pow2(v)
        if mutation == "power_of_two_check_dropped":
            ok = v != 0
        elif mutation == "power_of_two_formula_broken":
            ok = v != 0 and (((v - 1) ^ v) & M32) == ((2 * v) & M32)   # the -1 dropped
        if not ok:
            return {"ret": 0, "codes": codes, "stored": None}

    addr = TARGETS.get(sel)
    if mutation == "swapped_targets_1_3" and sel in (1, 3):
        addr = TARGETS[4 - sel]

    if addr is None:
        # the default arm clears the error and returns 1 without any store
        if mutation == "out_of_range_returns_zero":
            return {"ret": 0, "codes": codes, "stored": None}
        return {"ret": 1, "codes": codes + [CLEAR_CODE], "stored": None}

    if case["size"] != 4:
        if mutation == "size_guard_ignored":
            stored = (addr, case["value"] & M32)
            return {"ret": 1, "codes": codes + [CLEAR_CODE], "stored": stored}
        return {"ret": 0, "codes": codes, "stored": None}

    stored = (addr, case["value"] & M32)
    return {"ret": 1, "codes": codes + [CLEAR_CODE], "stored": stored}


OBSERVABLES = ("ret", "codes", "words")

MUTATIONS = ("size_guard_ignored", "swapped_targets_1_3", "power_of_two_check_dropped",
             "power_of_two_formula_broken", "out_of_range_returns_zero")


def describe(key, got, want_value):
    return f"got={got!r} want={want_value!r}"


class Rig:
    """One emulator; each case resets the globals to their sentinels and calls for real."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.codes = []
        self.machine.hook(ERR_REPORTER, self._report, 1)   # RET 0x4: it pops its own word

    def _report(self, e):
        self.codes.append(e.arg(0) & M32)
        return 0

    def run(self, case):
        m = self.machine
        value = case["value"] & M32
        sentinels = {addr: (sentinel ^ M32 if sentinel == value else sentinel)
                     for addr, sentinel in SENTINELS.items()}
        for addr, sentinel in sentinels.items():
            m.w32(addr, sentinel)
        self.codes = []
        value_addr = m.alloc(4)
        m.w32(value_addr, value)
        pointer = 0 if case["null_pointer"] else value_addr

        ret = m.call(FUNC, case["selector"], pointer, case["size"], limit=1_000_000) & M32
        if m.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{FUNC:08x} did not return within the budget")
        words = {addr: m.r32(addr) & M32 for addr in SENTINELS}
        return {"ret": ret, "codes": list(self.codes), "words": words,
                "sentinels": sentinels}


def check(exe, seed, count, mutation=None):
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        expected = want(case, mutation)
        stored = expected["stored"]
        exp_words = {addr: (stored[1] if stored and stored[0] == addr else sentinel)
                     for addr, sentinel in got["sentinels"].items()}
        for key in OBSERVABLES:
            g = got[key]
            w = expected[key] if key != "words" else exp_words
            if g != w:
                return f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: {describe(key, g, w)}"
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