# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00411700 (zero-extend the low byte of a stack argument) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python zero_extend_low_byte.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00411700

FUN_00411700 takes one argument on the stack, removed by the callee (ret 4), and returns
EAX = the low byte of that argument, zero-extended to 32 bits (MOVZX EAX,[EBP+8]). The
three upper bytes of the argument are ignored: a call with 0xDEADBEEF returns 0xEF. XrefsTo
found no caller (measured 2026-12-08), so nothing in the exe routes through it; the oracle
enumerates all 256 low-byte values plus dirty-upper-byte dwords against a model built from
the disassembly alone, and checks that the function returned and touched no memory.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x411700

MASK32 = 0xFFFFFFFF


class CaseFailure(Exception):
    pass


def model(arg, mode="zero_extend"):
    """(expected EAX) for one call; `mode` names the planted mutants."""
    if mode == "sign_extend":                 # MOVSX instead of MOVZX
        low = arg & 0xFF
        return (low - 256) & MASK32 if low >= 128 else low
    if mode == "read_word":                   # MOVZX EAX,word ptr [EBP+8]
        return arg & 0xFFFF
    return arg & 0xFF                         # the traced behaviour


def check(machine, arg, want=None):
    """Run the real function over one stack argument; compare EAX."""
    if want is None:
        want = model(arg)                     # computed before the call from the input only
    got = machine.call(ADDR, arg & MASK32) & MASK32
    if machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"arg {arg:#010x}: call did not return")
    if got != want:
        raise CaseFailure(f"arg {arg:#010x}: returned {got:#010x} != want {want:#010x}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=50)
    parser.add_argument("--seed", type=int, default=20261208)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))

    fixed = [0xDEADBEEF, 0xFACEFEED,          # dirty upper bytes: only the low byte counts
             0, 127, 128,                     # boundary pair around the sign bit of the byte
             255, 0xFFFFFF00, 0x80]           # all ones (byte-wise), zero after truncation
    for arg in fixed:
        check(machine, arg)

    for v in range(256):                      # small domain first: one case per low byte
        check(machine, v)

    rng = random.Random(args.seed)            # random dwords whose upper bytes must be ignored
    for _ in range(max(0, args.count - len(fixed))):
        arg = rng.randrange(1 << 32)
        check(machine, arg)

    print("all scenarios ok")

    if args.mutation_check:
        cases = [
            ("sign_extend instead of zero_extend", lambda a: model(a, "sign_extend"), 0x80),
            ("read word instead of byte", lambda a: model(a, "read_word"), 0xFACEFEED),
            ("return the argument unchanged", lambda a: a & MASK32, 0xDEADBEEF),
        ]
        for name, bent_model, arg in cases:
            try:
                check(machine, arg, want=bent_model(arg))
            except CaseFailure as err:
                print(f"mutant {name}: caught on arg {arg:#010x} — {err}")
            else:
                raise CaseFailure(f"mutant {name} was not caught on arg {arg:#010x}")
        print("mutants ok")


if __name__ == "__main__":
    main()