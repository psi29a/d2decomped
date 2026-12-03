# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005174c0, a list-position helper in the 0x517xxx cluster,
in stock game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python archive_list_pos.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_005174c0

FUN_005174c0 (thiscall, `ret 4`): this = ECX (a node), arg = the one stack
argument.  Let `next` be `[this+4]` and `prev` be `[this]`.  When `next` is
negative (signed) EAX is `~next` and the function returns without using EDX
or `arg`.  Otherwise, when `arg` is negative, EAX is
`next + (this - [prev+4])`; otherwise EAX is `next + arg`.  The
negative-`arg` path is the only one that reads `[prev+4]`.  Two callers in
the image: `FUN_005174e2` and `FUN_0051755c`.  The oracle runs game.exe's
own code and compares EAX with a model written from the disassembly.
`--mutation-check` plants one defect at a time in the model and requires
each of them to be caught.  No callee is simulated.  Checks game.exe only:
d2d has no counterpart.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
NODE = 0x5174C0
M32 = 0xFFFFFFFF


class Rig:
    """Calls FUN_005174c0 and requires a clean return."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.base = emu.STACK + emu.STACK_SIZE - 0x1000

    def run(self, arg, ecx, edx):
        machine = self.machine
        result = machine.call(NODE, arg, ecx=ecx, edx=edx, limit=100_000)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{NODE:08x} did not return within the budget")
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        if esp != self.base:
            raise SystemExit(
                f"FUN_{NODE:08x} left the stack dirty: {esp:08x} (want {self.base:08x})")
        return result


def signed(v):
    v &= M32
    return v - 0x100000000 if v & 0x80000000 else v


def want(next_val, prev_next_val, arg, this, edx, mutation):
    """The model for FUN_005174c0, with an optional planted defect.

    The negative-next path returns ~next and does not add EDX or arg.
    """
    if signed(next_val) < 0:
        base = (~next_val) & M32
        if mutation == "no_not":
            return next_val                       # bug: forgets the NOT
        if mutation == "not_plus_edx":
            return (base + edx) & M32             # bug: adds incoming EDX
        if mutation == "not_plus_arg":
            return (base + arg) & M32             # bug: adds arg
        return base
    if signed(arg) < 0:
        base = (next_val + ((this - prev_next_val) & M32)) & M32
        if mutation == "prev_next_ignored":
            return (next_val + this) & M32        # bug: treats [prev+4] as 0
        return base
    base = (next_val + arg) & M32
    if mutation == "arg_plus_one":
        return (base + 1) & M32                   # bug: off by one
    if mutation == "arg_ignored":
        return next_val                           # bug: ignores arg
    if mutation == "next_ignored":
        return arg                                # bug: ignores next
    return base


def fixed_cases():
    # (next, prev_next, arg, edx): edx is non-zero on the negative-next
    # cases so a model that adds EDX is caught.  0x80000000 is the signed
    # sign-bit boundary.
    return [
        (0, 0, 0, 0x11111111),
        (5, 0, 0, 0x22222222),
        (5, 0, 1, 0x33333333),
        (M32, 0, 0, 0x44444444),             # next=-1 -> ~next=0, ignore edx
        (M32, 0, 5, 0x55555555),
        (0x80000000, 0, 0, 0x66666666),      # next = min signed
        (0, 0, M32, 0x77777777),             # arg=-1, next=0
        (7, 0, M32, 0x88888888),
        (7, 0x10, 0x80000000, 1),            # arg sign-bit, prev_next nonzero
        (0x7FFFFFFF, 0, 1, 3),
    ]


def random_cases(rng, n):
    out = []
    for _ in range(n):
        roll = rng.random()
        if roll < 0.6:
            next_val = rng.getrandbits(32) & 0x7FFFFFFF
            arg = rng.getrandbits(32) & 0x7FFFFFFF
        elif roll < 0.8:
            next_val = rng.getrandbits(32) & 0x7FFFFFFF
            arg = rng.getrandbits(32) | 0x80000000
        else:
            next_val = rng.getrandbits(32) | 0x80000000
            arg = rng.getrandbits(32)
        edx = rng.getrandbits(32)
        if edx == 0:
            edx = 1
        prev_next_val = rng.getrandbits(32)
        out.append((next_val, prev_next_val, arg, edx))
    return out


def check_case(rig, next_val, prev_next_val, arg, edx, mutation):
    """Allocate the node and (for the negative-arg path) its prev node, run
    FUN_005174c0, and compare EAX with the model."""
    machine = rig.machine
    prev = machine.alloc(8)
    machine.w32(prev, 0)
    machine.w32(prev + 4, prev_next_val)
    node = machine.alloc(8)
    machine.w32(node, prev)          # [this+0] = prev
    machine.w32(node + 4, next_val)  # [this+4] = next
    got = rig.run(arg, node, edx)
    return got, want(next_val, prev_next_val, arg, node, edx, mutation)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    rig = Rig(str(exe))
    rng = random.Random(args.seed)
    cases = list(fixed_cases())
    cases.extend(random_cases(rng, args.count - len(cases)))

    for number, (next_val, prev_next_val, arg, edx) in enumerate(cases):
        got, expected = check_case(rig, next_val, prev_next_val, arg, edx, None)
        if got != expected:
            raise SystemExit(
                f"case {number} FUN_{NODE:08x} next={next_val:#x} "
                f"prev_next={prev_next_val:#x} arg={arg:#x} edx={edx:#x} "
                f"got={got:#010x} want={expected:#010x}")
    print(f"ok: {len(cases)} cases of the 0x517xxx list-position "
          f"helper FUN_{NODE:08x}")
    if args.mutation_check:
        for mutation in (
            "arg_plus_one", "arg_ignored", "next_ignored",
            "prev_next_ignored", "no_not", "not_plus_edx", "not_plus_arg"):
            first_bad = None
            for number, (next_val, prev_next_val, arg, edx) in enumerate(cases):
                got, expected = check_case(
                    rig, next_val, prev_next_val, arg, edx, mutation)
                if got != expected:
                    first_bad = (number, next_val, prev_next_val, arg, edx, got, expected)
                    break
            if first_bad is None:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            number, next_val, prev_next_val, arg, edx, got, expected = first_bad
            print(
                f"caught {mutation}: case {number} next={next_val:#x} "
                f"prev_next={prev_next_val:#x} arg={arg:#x} edx={edx:#x} "
                f"got={got:#010x} want={expected:#010x}")


if __name__ == "__main__":
    main()
