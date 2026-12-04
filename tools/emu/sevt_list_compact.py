# SPDX-License-Identifier: GPL-3.0-or-later
"""SEVT.CPP list-compact on game.exe 1.14d, against a model.

Run: cd tools/emu && .venv/bin/python sevt_list_compact.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00426cf0

A single `SOURCE/SEVT.CPP` function, read from the disassembly and run on
game.exe's own code.  It takes one argument in ECX (a pointer to a Storm
intrusive-list object).  The object's list head is at `+8`; each node keeps
its previous link at `+0` and its offset at `+4`.  The function walks the
list: for each node whose previous link is non-zero it computes a target
(`off + (node - elem[4])` when `off` is non-negative (signed), else `~off`), writes
the element pointer into the target, sets `elem[4] = off`, and zeroes the
node's two link fields.  Called by `FUN_00426d30` (which then re-links the
element at `obj+4` using `obj+8` as the offset and clears both) and by the
code at `0x6cb385` (global `0x7088e8`).  d2d has no port of this SEVT.CPP
helper.

The walk re-reads `obj+8` each pass and never writes it directly, so a live
list loops unless a store reaches `obj+8` through an alias (e.g. `elem = obj+4`
with offset `~elem`); the oracle's buffers are disjoint, so its live lists loop; a node whose previous link is zero also loops straight back to the head
read.  The oracle budgets exactly one pass (20 instructions) and compares the
four writes, plus the two returning shapes (head zero, head signed-negative)
and the zero-link shape (an endless loop that changes nothing, stopped only
by the budget).  Each live case pre-allocates a target buffer and
chooses the inputs so the computed target is exactly that buffer, keeping each
read mapped.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path
from unicorn import UcError
from unicorn.x86_const import UC_X86_REG_EIP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
M32 = 0xFFFFFFFF

# The whole function is 26 instructions; the walk is 21 of them
# (0x426cf2..0x426d28).  Its four data writes finish at 0x426d21.  From the
# entry (two pushes before 0x426cf2) that is the 20th instruction executed on
# the sub/add path (the NOT and JMP are skipped) and the 19th on the NOT path,
# so a budget of 20 observes the full write set on both.
ITER_BUDGET = 20


def signed(value):
    return value - (1 << 32) if value & 0x80000000 else value


class Rig:
    """An emulator that calls the list-compact."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)

    def run(self, this):
        """Call FUN_00426cf0 with ECX=this and a budget that covers exactly one
        walk iteration.  Returns EAX (undefined for the live lists here, which
        do not return: their buffers are disjoint from obj+8)."""
        return self.machine.call(0x426CF0, ecx=this, limit=ITER_BUDGET)


def target_of(off, node, elem4, m):
    """The walk's target address for the named mutation.  `elem4` is the value
    stored at `elem + 4` (the base pointer the walk subtracts)."""
    if m == "no_subadd":
        # bug: always take the complement path.
        return (~off) & M32
    if m == "no_not":
        # bug: always take the sub/add path (even for negative off).
        return (off + (node - elem4)) & M32
    if m == "zero_not":
        # bug: JG instead of JGE, so a zero offset takes the complement path.
        if signed(off) > 0:
            return (off + (node - elem4)) & M32
        return (~off) & M32
    if m == "wrong_base":
        # bug: base is the node, not elem[4].
        if signed(off) >= 0:
            return (off + (node - node)) & M32
        return (~off) & M32
    if signed(off) >= 0:
        return (off + (node - elem4)) & M32
    return (~off) & M32


def check_live(rig, rng, mutation, fixed_off=None):
    """One live-list case: one walk iteration, then compare the four writes.
    The target is pinned to a pre-allocated buffer so every read is mapped."""
    machine = rig.machine
    this = machine.alloc(16)
    node = machine.alloc(8)
    elem = machine.alloc(8)
    buf = machine.alloc(4)  # the walk's target, pinned here

    # Pin the target to buf by construction.  The walk subtracts elem[4];
    # a small k keeps node - elem[4] non-zero on some cases while keeping
    # off non-negative (signed).
    if fixed_off is not None:
        # Boundary offsets on the SUB/ADD side of the JGE (0, 1, 0x7fffffff):
        # pick elem[4] so that off + (node - elem[4]) == buf.
        off = fixed_off
        elem4 = (off + node - buf) & M32
    elif rng.getrandbits(1):
        # NOT path: target = ~off = buf  ->  off = ~buf
        off = (~buf) & M32
        elem4 = 0          # unused on this path
    else:
        # SUB/ADD path: target = off + (node - elem[4]) = buf.
        k = rng.choice((0, 1, 2, 3, 4))
        elem4 = (node - k) & M32
        off = (buf - k) & M32    # off + (node - (node - k)) == buf
        # buf is a low heap address, so off is non-negative (signed) and the
        # SUB/ADD branch is taken.
        assert not off & 0x80000000

    elem_val = rng.getrandbits(32)
    machine.w32(elem, elem_val)
    machine.w32(elem + 4, elem4)   # elem[4] is what the walk subtracts
    machine.w32(node, elem)
    machine.w32(node + 4, off)
    machine.w32(this + 8, node)

    rig.run(this)
    want_target = target_of(off, node, elem4, mutation)
    def read(a):
        try:
            return machine.r32(a)
        except UcError:
            # Unmapped read: the model points at a wrong (unwritten) address,
            # which is exactly what a mutation should produce.  Report 0.
            return 0
    got = {
        "target": read(want_target),
        "elem4": machine.r32(elem + 4),
        "node0": machine.r32(node),
        "node4": machine.r32(node + 4),
    }
    want = {
        "target": elem,
        "elem4": off,
        "node0": 0,
        "node4": 0,
    }
    for k in ("target", "elem4", "node0", "node4"):
        if got[k] != want[k]:
            return (f"case FUN_00426cf0 ({mutation}) {k} "
                    f"got={got[k]:08x} want={want[k]:08x} "
                    f"off={off:08x} node={node:08x} elem={elem:08x} "
                    f"elem4={elem4:08x} target_addr={want_target:08x}")
    return None


def check_empty(rig, rng, mutation):
    """Empty list: this+8 = 0, function must return with no side effects."""
    machine = rig.machine
    this = machine.alloc(16)
    decoy = machine.alloc(8)
    decoy_val = rng.getrandbits(32)
    machine.w32(decoy, decoy_val)
    machine.w32(this + 8, 0)
    rig.run(this)
    if machine.r32(this + 8) != 0:
        return "case FUN_00426cf0 empty this+8 changed"
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        return "case FUN_00426cf0 empty did not return within the budget"
    if machine.r32(decoy) != decoy_val:
        return "case FUN_00426cf0 empty decoy changed"
    return None


def check_negative(rig, rng, mutation):
    """Invalid list: this+8 signed-negative, function must return unchanged."""
    machine = rig.machine
    this = machine.alloc(16)
    decoy = machine.alloc(8)
    decoy_val = rng.getrandbits(32)
    machine.w32(decoy, decoy_val)
    neg = (1 << 31) + rng.getrandbits(31)  # signed-negative
    machine.w32(this + 8, neg)
    rig.run(this)
    if machine.r32(this + 8) != neg:
        return "case FUN_00426cf0 negative this+8 changed"
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        return "case FUN_00426cf0 negative did not return within the budget"
    if machine.r32(decoy) != decoy_val:
        return "case FUN_00426cf0 negative decoy changed"
    return None


def check_zero_link(rig, rng, mutation):
    """Live list whose first node has a zero previous link: the walk jumps back
    to the head read (an endless loop, nothing is written).  The budget stops
    it; verify the node is untouched."""
    machine = rig.machine
    this = machine.alloc(16)
    node = machine.alloc(8)
    elem = machine.alloc(8)
    elem_val = rng.getrandbits(32)
    next_val = rng.getrandbits(32)
    machine.w32(elem, elem_val)
    machine.w32(elem + 4, rng.getrandbits(32))
    machine.w32(node, 0)  # previous link zero -> skipped
    machine.w32(node + 4, next_val)
    machine.w32(this + 8, node)
    rig.run(this)
    if machine.r32(node) != 0:
        return "case FUN_00426cf0 zero-link node0 changed"
    if machine.r32(node + 4) != next_val:
        return "case FUN_00426cf0 zero-link node4 changed"
    return None


# Offsets at and just inside the non-negative side of the JGE test; the
# random live cases cover the negative (NOT) side.
BOUNDARY_OFFS = (0, 1, 0x7FFFFFFF)


def case_count(count):
    """Calls one check_row makes: the boundary cases, then four shapes per round."""
    return len(BOUNDARY_OFFS) + 4 * count


def check_row(rig, seed, count, mutation=None):
    """Run all four kinds of cases.  Returns None when all match, else a msg."""
    rng = random.Random(seed)
    for off in BOUNDARY_OFFS:
        diff = check_live(rig, rng, mutation, off)
        if diff:
            return f"boundary off={off:#x} {diff}"
    for number in range(count):
        for kind in ("live", "empty", "negative", "zero_link"):
            if kind == "live":
                diff = check_live(rig, rng, mutation)
            elif kind == "empty":
                diff = check_empty(rig, rng, mutation)
            elif kind == "negative":
                diff = check_negative(rig, rng, mutation)
            else:
                diff = check_zero_link(rig, rng, mutation)
            if diff:
                return f"case {number} {diff}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=200)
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
    diff = check_row(rig, args.seed, args.count, None)
    if diff:
        raise SystemExit(f"FAIL {diff}")
    print(f"ok: {case_count(args.count)} cases for FUN_00426cf0 across 4 list shapes")
    if args.mutation_check:
        for mutation in ("no_subadd", "no_not", "zero_not", "wrong_base"):
            caught = check_row(rig, args.seed, args.count, mutation)
            if caught is None:
                raise SystemExit(f"FAIL mutation {mutation} (FUN_00426cf0) not caught")
            print(f"caught list_compact.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()