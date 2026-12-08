# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_006504f0 (mode_path_flag_gate) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python mode_path_flag_gate.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 006504f0

FUN_006504f0 is a leaf thiscall (plain RET, XrefsTo found nothing, measured
2026-12-05). ECX is a pointer P, EDX the unit U. With m = P ? *P : 6:
m == 0 returns the path-flag bit 4 of U (+0x34 & 0x10) itself; m == 1 returns
0 only when that flag is set AND bit 21 of P+0xC4 is clear (a null P cannot
reach this branch); every other m returns 1 unconditionally. The path-flag
byte at +0x34 is the one path_flag_8 (0x6505c0) and path_follow_unit
(0x6505e0) read bits of. The oracle enumerates both modes against flag/bit-21
combinations plus a null P, and random full-field combinations.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x6504F0

MASK32 = 0xFFFFFFFF
PAD = 16


class CaseFailure(Exception):
    pass


def expected(m_value, flag_bit4, bit21):
    """The truth table read off the disassembly."""
    if m_value == 0:
        return 1 if flag_bit4 else 0
    if m_value == 1:
        return 0 if (flag_bit4 and not bit21) else 1
    return 1


def mutated_expected(name, m_value, flag4, bit21):
    """The same grid but with one rule bent; returns None for cases a mutant cannot see."""
    if name == "null_mode_default_zero":            # null P would default to mode 0
        return expected(0 if m_value is None else m_value, flag4, bit21)
    if name == "mode_one_inverts_bit21":            # m == 1 with the flag would flip the bit-21 test
        if m_value == 1 and flag4:
            return 0 if bit21 else 1
        return expected(m_value, flag4, bit21)
    if name == "mode_zero_ignores_flag":            # m == 0 would always pass
        return 1 if m_value == 0 else expected(m_value, flag4, bit21)
    raise ValueError(name)


def scenario_blocks(machine, m_value, flag4, bit21):
    """P (null when m_value is None) and the path B with the requested fields."""
    p = 0 if m_value is None else machine.alloc(0xC8 + 2 * PAD)     # null P means m defaults to 6
    if p:
        machine.mu.mem_write(p, b"\xc3" *  (0xC8 + 2 * PAD))
        gate = machine.view("mode_gate", p + PAD)                   # docs/research/re/structs.tsv
        gate.mode = m_value & MASK32                                # mode at *P
        gate.flags = (bit21 & 1) << 21                              # the test reads bit 21 of this dword
        p += PAD
    b = machine.alloc(0x40 + 2 * PAD)
    machine.mu.mem_write(b, b"\xc3" *  (0x40 + 2 * PAD))
    b += PAD
    machine.view("path", b).flags = ((flag4 & 1) << 4)              # path +0x34; only bit 4 is read
    return p, b


def check_case(machine, m_value, flag4, bit21):
    """Build the blocks, call, compare against the truth table."""
    p, b = scenario_blocks(machine, m_value, flag4, bit21)
    want = expected(m_value if m_value is not None else 6, flag4, bit21)
    got = machine.call(ADDR, ecx=p, edx=b) & MASK32
    if got != want:
        raise CaseFailure(f"m={m_value} flag4={flag4} bit21={bit21}: got {got}, model says {want}")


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

    fixed = []
    for m_value in (0, 1, 2, -1):                       # both special modes plus ordinary and negative others
        for flag4 in (0, 1):
            for bit21 in (0, 1):
                check_case(machine, m_value, flag4, bit21)
                fixed.append((m_value, flag4, bit21))
    for flag4 in (0, 1):                                # null P: mode defaults to 6 -> always 1
        check_case(machine, None, flag4, 0)
        fixed.append((None, flag4, 0))

    rng = random.Random(args.seed)
    while len(fixed) < args.count:                      # random modes, including far and negative ones
        m_value = rng.choice([rng.randrange(-(1 << 31), 1 << 31), rng.randrange(2)])
        check_case(machine, m_value, rng.randrange(2), rng.getrandbits(32) & 1)
        fixed.append((m_value, None, None))
    print(f"scenarios ok ({len(fixed)} cases)")

    if args.mutation_check:
        for name in ("null_mode_default_zero", "mode_one_inverts_bit21", "mode_zero_ignores_flag"):
            caught = False
            # one case each, chosen where the real answer disagrees with the bent rule
            m_value, flag4, bit21 = {"null_mode_default_zero": (None, 0, 0),
                                     "mode_one_inverts_bit21": (1, 1, 1),
                                     "mode_zero_ignores_flag": (0, 0, 0)}[name]
            p, u = scenario_blocks(machine, m_value, flag4, bit21)
            got = machine.call(ADDR, ecx=p, edx=u) & MASK32
            want = mutated_expected(name, m_value, flag4, bit21)
            if got != want:
                print(f"mutant {name}: caught — bent says {want}, real gives {got}")
                caught = True
            if not caught:
                raise CaseFailure(f"mutant {name} was not caught")
        print("mutants ok")


if __name__ == "__main__":
    main()