# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0064efe0 (class_token_reset_to_hth) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python class_token_reset_to_hth.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0064efe0

FUN_0064efe0 is a leaf thiscall (one stack dword, ret 4; XrefsTo found
nothing, measured 2026-12-05). ECX is the unit; the stack dword is a mode.
With mode == 11 it reads the class token at +0 and, when that token is not
one of the six composit tokens {1hs , 1ht , 1js , 1jt , 1ss , 1st } (the same
set tools/emu/composit_cof.py defines), stores "hth " (0x20687468, the token
compcode.md gives for a null weapon class). Any other mode writes nothing.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x64EFE0

MASK32 = 0xFFFFFFFF
MODE_HTH = 0xB
HTH = 0x20687468
COMPOSIT_TOKENS = {0x20736831, 0x20746831, 0x20736A31, 0x20746A31,
                   0x20737331, 0x20747331}
UNIT_SIZE = 0x40                # a canary block around the token word
PAD = 16


class CaseFailure(Exception):
    pass


def scenario_unit(machine, token):
    """A canary-filled unit with the given token at +0; returns its base."""
    block = machine.alloc(UNIT_SIZE + 2 * PAD)
    start = block + PAD
    machine.mu.mem_write(start, b"\xc3" *  UNIT_SIZE)
    machine.w32(start, token & MASK32)
    return start


def check_call(machine, unit, mode, want):
    """Call once; the token word must become want and bytes 4.. end stay intact."""
    before = machine.read(unit + 4, UNIT_SIZE - 4)
    machine.call(ADDR, mode, ecx=unit)
    got_token = machine.r32(unit) & MASK32
    if got_token != (want & MASK32):
        raise CaseFailure(f"mode {mode:#x}: token {got_token:#010x}, model says {want & MASK32:#010x}")
    after = machine.read(unit + 4, UNIT_SIZE - 4)
    if after != before:
        raise CaseFailure(f"mode {mode:#x}: bytes past +0 changed")


def mutated_check(machine, name, token, mode):
    """One bent-expectation run; a description when the real code catches it."""
    unit = scenario_unit(machine, token)
    machine.call(ADDR, mode, ecx=unit)
    got = machine.r32(unit) & MASK32

    if name == "mode_ignored":                         # hth would be stored for every non-composit token
        want = HTH if token not in COMPOSIT_TOKENS else token
    elif name == "composit_check_dropped":             # the six-token test would not protect anything
        want = HTH
    else:                                              # mode 12 treated like 11
        want = HTH if (token not in COMPOSIT_TOKENS and mode in (MODE_HTH, MODE_HTH + 1)) else token
    if got != (want & MASK32):
        return f"mode {mode:#x} token {token:#010x}: real left/changed to {got:#010x}, bent model says {want & MASK32:#010x}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=50)
    parser.add_argument("--seed", type=int, default=20261205)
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

    for token in sorted(COMPOSIT_TOKENS | {HTH}):      # the six composit tokens and hth itself
        check_call(machine, scenario_unit(machine, token), MODE_HTH, token)   # kept as-is
        other_modes = [0, 1, 10, 12, 0xFFFFFFFF]       # every mode but 11 leaves the token alone
        for mode in other_modes:
            check_call(machine, scenario_unit(machine, token), mode, token)

    for token in (0x00000000, 0x12345678, HTH ^ 1):    # non-composit tokens get reset to hth
        check_call(machine, scenario_unit(machine, token), MODE_HTH, HTH)

    rng = random.Random(args.seed)
    cases = list(COMPOSIT_TOKENS | {0, 0xFFFFFFFF})
    while len(cases) < args.count:
        token = rng.getrandbits(32)
        if token in COMPOSIT_TOKENS or token == HTH:
            continue                                   # the fixed sets already cover those; keep random misses only
        mode = rng.choice([MODE_HTH, MODE_HTH + 1, MODE_HTH - 1, rng.randrange(0x100)])
        if mode == MODE_HTH:
            check_call(machine, scenario_unit(machine, token), mode, HTH)
        else:
            check_call(machine, scenario_unit(machine, token), mode, token)
        cases.append(len(cases))
    print("all scenarios ok")

    if args.mutation_check:
        mutants = [
            ("mode_ignored", 0x12345678, 0),           # real leaves it; bent wants hth
            ("composit_check_dropped", 0x20736831, MODE_HTH),   # real keeps the token; bent wants hth
            ("mode_off_by_one", 0x12345678, MODE_HTH + 1),      # real leaves it at mode 12; bent writes
        ]
        for name, token, mode in mutants:
            note = mutated_check(machine, name, token, mode)
            if not note:
                raise CaseFailure(f"mutant {name} was not caught")
            print(f"mutant {name}: caught — {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()