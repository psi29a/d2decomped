# SPDX-License-Identifier: GPL-3.0-or-later
"""Small helpers in the Archive-side 0x45b000 cluster on game.exe 1.14d,
against a model.

Run: cd tools/emu && .venv/bin/python archive_small.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0045bb50 FUN_0045bc90

Small `SOURCE` functions in the 0x45b000 cluster, read from the disassembly
and run on game.exe's own code:

  * FUN_0045bb50 archive_read_pos: stdcall `ret 0x4`; one stack argument and
    a register in ECX.  Let base be the argument when it is non-zero, else
    ECX + 4; the function reads the dword at `base + 4` and returns it when it
    is positive (signed), else 0 (`SETLE CL; SUB ECX,1; AND EAX,ECX`).  The
    32 bytes are identical to `FUN_00426bb0` (`sevt_read_pos`).  No callers
    in the image (XrefsTo: 0).
  * FUN_0045bc90 ptr_read: stdcall `ret 0x4`; one stack argument and a
    register in ECX.  If the argument is non-zero it returns the dword at
    `arg + 4`, else the dword at `ecx + 8`.  There is no clamp, so a
    negative value is returned as is.  No callers in the image (XrefsTo: 0).

Every case uses fresh random values (a few fixed edge cases come first where a
random value would almost never reach a branch).  The function runs on game.exe
and its observable result is compared with a model written from the disassembly.
`--mutation-check` plants one defect at a time in the model of each function
and requires each of them to be caught.  No callee is simulated.  Checks game.exe
only: d2d has no counterpart of these helpers.

The rows are table-driven: a row names the function and its kind, and the kind
decides the cases, the run and the mutants.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
M32 = 0xFFFFFFFF

# (name, func, kind, pops)
ROWS = [
    ("archive_read_pos", 0x45BB50, "read_pos", 0),
    ("ptr_read", 0x45BC90, "ptr_read", 0),
]
MUTS = {
    "read_pos": ("wrong_offset", "no_pos", "wrong_base", "always_zero"),
    "ptr_read": ("wrong_offset_a", "wrong_offset_b", "always_a",
                 "always_b", "wrong_base_a", "wrong_base_b"),
}


class Rig:
    """An emulator that calls one of the helpers and requires a clean return."""

    def __init__(self, exe, seed):
        self.machine = emu.Emu(exe)
        self.base = emu.STACK + emu.STACK_SIZE - 0x1000
        self.rng = random.Random(seed ^ 0x5EED)

    def run(self, address, pops, ecx=0, *args):
        """Call the function; require EIP at the return sentinel and the stack
        popped by `pops` words (machine.call already accounts for stdcall)."""
        machine = self.machine
        result = machine.call(address, *args, ecx=ecx, limit=100_000)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{address:08x} did not return within the budget")
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        expected = self.base - 4 * pops
        if esp != expected:
            raise SystemExit(
                f"FUN_{address:08x} left the stack dirty: {esp:08x} (want {expected:08x})")
        return result


def fixed_read_pos():
    # (value at base + 4 for path "a", value at base + 4 for path "b", path):
    # each path takes its boundary values in the value it reads
    return [(0x1234, 0x5555, "a"), (0x80000000, 0x5555, "a"), (0, 0x5555, "a"),
            (0x7FFFFFFF, 0x5555, "a"), (0xDEADBEEF, 0x5555, "a"),
            (0xFFFFFFFF, 0x5555, "a"),
            (0x5555, 0x1234, "b"), (0x5555, 0x80000000, "b"), (0x5555, 0, "b"),
            (0x5555, 0x7FFFFFFF, "b"), (0x5555, 0xDEADBEEF, "b"),
            (0x5555, 0xFFFFFFFF, "b")]


def random_read_pos(rng):
    value_a = rng.getrandbits(32)
    value_b = (value_a + 0x1234) & M32
    return (value_a, value_b, rng.choice(("a", "b")))


def clamp_pos(value):
    """The signed 32-bit value if positive, else 0 (what SETLE/SUB/AND give)."""
    if value >= 0x80000000:
        value -= 0x100000000
    return value if value > 0 else 0


def run_read_pos(rig, row, inputs, mutation):
    """Path "a": a non-zero argument points at buffer A.  Path "b": the argument
    is 0 and ECX + 4 points at buffer B.  Each buffer holds a random guard word
    at +0 and the value at +4."""
    name, func, kind, pops = row
    value_a, value_b, path = inputs
    machine = rig.machine
    buf_a = machine.alloc(8)
    buf_b = machine.alloc(8)
    guard_a = rig.rng.getrandbits(32)
    guard_b = rig.rng.getrandbits(32)
    machine.w32(buf_a, guard_a)
    machine.w32(buf_a + 4, value_a)
    machine.w32(buf_b, guard_b)
    machine.w32(buf_b + 4, value_b)
    if path == "a":
        got = rig.run(func, pops, buf_b - 4, buf_a)
        value, guard = value_a, guard_a
    else:
        got = rig.run(func, pops, buf_b - 4, 0)
        value, guard = value_b, guard_b
    if mutation == "wrong_offset":
        want = clamp_pos(guard)            # bug: reads base + 0
    elif mutation == "no_pos":
        want = value                       # bug: no clamp
    elif mutation == "wrong_base":
        want = clamp_pos(value_b)          # bug: always ECX + 4
    elif mutation == "always_zero":
        want = 0
    else:
        want = clamp_pos(value)
    return got, want




def fixed_ptr_read():
    # (value_a, value_b, path): path "a" reads *(arg+4)=value_a, path "b"
    # reads *(ecx+8)=value_b.  On path b, value_a is an unused decoy so
    # always_a / wrong_base_b are caught without reading emulator address 0.
    return [(0x1234, 0x5555, "a"), (0x80000000, 0x5555, "a"), (0, 0x5555, "a"),
            (0x7FFFFFFF, 0x5555, "a"), (0xDEADBEEF, 0x5555, "a"),
            (0xFFFFFFFF, 0x5555, "a"),
            (0x5555, 0x1234, "b"), (0x5555, 0x80000000, "b"), (0x5555, 0, "b"),
            (0x5555, 0x7FFFFFFF, "b"), (0x5555, 0xDEADBEEF, "b"),
            (0x5555, 0xFFFFFFFF, "b")]


def random_ptr_read(rng):
    value_a = rng.getrandbits(32)
    value_b = (value_a + 0x1234) & M32
    return (value_a, value_b, rng.choice(("a", "b")))


def run_ptr_read(rig, row, inputs, mutation):
    """Path "a": a non-zero argument (buf_a) points at value_a at +4; ECX =
    buf_b - 4 so ecx+8 is value_b.  Path "b": the argument is 0 and ECX + 8
    is value_b.  Guards sit at +0.  On path b, value_a is the unused buffer
    and is the decoy for always_a and wrong_base_b."""
    name, func, kind, pops = row
    value_a, value_b, path = inputs
    machine = rig.machine
    buf_a = machine.alloc(12)
    buf_b = machine.alloc(12)
    guard_a = rig.rng.getrandbits(32)
    guard_b = rig.rng.getrandbits(32)
    machine.w32(buf_a, guard_a)
    machine.w32(buf_a + 4, value_a)
    machine.w32(buf_b, guard_b)
    machine.w32(buf_b + 4, value_b)
    if path == "a":
        got = rig.run(func, pops, buf_b - 4, buf_a)
        correct = value_a
    else:
        got = rig.run(func, pops, buf_b - 4, 0)
        correct = value_b
    if mutation == "wrong_offset_a":
        want = guard_a if path == "a" else correct   # bug: reads arg + 0
    elif mutation == "wrong_offset_b":
        want = guard_b if path == "b" else correct   # bug: reads ecx + 4
    elif mutation == "always_a":
        want = value_a                               # bug: always arg + 4; path b uses the decoy buffer
    elif mutation == "always_b":
        want = value_b                               # bug: always ecx + 8
    elif mutation == "wrong_base_a":
        want = guard_b if path == "a" else correct   # bug: path a uses ecx + 4
    elif mutation == "wrong_base_b":
        want = value_a if path == "b" else correct   # bug: path b uses the other buffer
    else:
        want = correct
    return got, want


KINDS = {
    "read_pos": (fixed_read_pos, random_read_pos, run_read_pos),
    "ptr_read": (fixed_ptr_read, random_ptr_read, run_ptr_read),
}


def check_row(rig, seed, count, row, mutation=None):
    """Run one row over its fixed and random cases, with an optional planted
    mutation.  Returns None when every case matches, else a message."""
    name, func, kind = row[0], row[1], row[2]
    fixed, rand, run = KINDS[kind]
    rng = random.Random(seed)
    rig.rng.seed(seed ^ 0x5EED)
    cases = fixed()
    while len(cases) < count:
        cases.append(rand(rng))
    for number, inputs in enumerate(cases):
        got, want = run(rig, row, inputs, mutation)
        if got != want:
            return (f"case {number} FUN_{func:08x} ({name}) inputs={inputs!r} "
                    f"got={got:#010x} want={want:#010x}")
    return None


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
    rig = Rig(str(exe), args.seed)
    for row in ROWS:
        difference = check_row(rig, args.seed, args.count, row)
        if difference:
            raise SystemExit(f"FAIL {difference}")
    n = len(ROWS)
    print(f"ok: {args.count} cases for each of {n} Archive-side "
          f"function{'s' if n != 1 else ''}")
    if args.mutation_check:
        for row in ROWS:
            name, func, kind = row[0], row[1], row[2]
            for mutation in MUTS[kind]:
                caught = check_row(rig, args.seed, args.count, row, mutation)
                if not caught:
                    raise SystemExit(
                        f"FAIL mutation {mutation} (FUN_{func:08x}) not caught")
                print(f"caught {name}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
