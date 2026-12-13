# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00411dc0 (a free-run coalescer into nine size-class lists) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python storm_free_run_coalesce.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00411dc0

`FUN_00411dc0` (0x411dc0..0x411ef2) takes its structure pointer in EAX and returns with a plain
`ret`; it makes zero calls. The struct fields it uses, read from the disassembly:

    [EAX+0x1c]  start of a run of blocks (a u16 size word at +0 per block, flags byte at +3)
    [EAX+0x20]  the sentinel address the walk stops at
    [EAX+0x24]  a dword cleared to 0 at the end
    [EAX+0x38 .. +0x5b]  nine dwords, one per size class (list heads / tail cursors)

A block with bit 1 of its flags byte set is free. The walk keeps one candidate pointer (ECX,
NULL at start) and visits blocks in address order:

- each visited free block gets its dword at +4 zeroed unconditionally;
- a free block adjacent to the candidate (candidate address plus its current header word equals
  the new block's address) merges into it while the summed u16 stays <= 0xFFFF — the merged size
  is stored into the candidate's header and the candidate pointer does not move;
- otherwise the candidate is inserted and the visited block becomes the new candidate. Insertion
  picks class = min(header >> 5, 8) and writes through the per-class cursor: a class with an
  unused cursor gets its struct dword (the head); once used, the cursor points at the last
  inserted block's +4, so later blocks of that class chain through it;
- after the walk a trailing candidate is flushed the same way, then each of the nine cursors
  writes a zero terminator: an unused class clears its struct dword, a used one re-zeroes the
  final link (which already holds 0). [EAX+0x24] is cleared to 0 afterwards.

Occupied blocks are skipped whole: neither their header nor their +4 dword is touched, and they
do not become the candidate, so adjacency is judged across them using the candidate's header.
The observable end state is therefore the nine head dwords, [EAX+0x24] = 0, each block's header
word (accumulated for merge survivors) and each block's +4 dword (a link to a following block
of the same class, 0 for a list tail, or the prefill pattern for occupied blocks).

The oracle runs the real function against a pre-filled run buffer — sizes are at least 8 so a
link write at +4 stays inside its own block — and compares that end state with a Python
simulation of the walk above. Four mutants are claimed: a merge guard that also accepts a sum of
exactly 0x10000, a class shift of 6 instead of 5, skipping the zeroing on visit (visible on blocks
absorbed by a merge), and dropping the trailing flush. Each is caught against the real run on the
default sweep; --mutation-check reports which case catches it.

TODO.md lists T341/FUN_00411dc0 with 2 callers and 0 internal calls, matching the zero-CALLs
shape seen in the disassembly.
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EIP

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x411DC0

PATTERN = 0x5A                # run-buffer prefill: an untouched dword is visible
PATTERN_DWORD = 0x5A5A5A5A


class CaseFailure(Exception):
    pass


def model(blocks, base, mutation=None):
    """What the run should look like: headers, per-block +4 dwords and the nine heads."""
    offs = []
    pos = 0
    for size, _ in blocks:
        offs.append(pos)
        pos += size
    hdr = [size for size, _ in blocks]          # accumulated header word per block
    link = {}                                   # block index -> block whose +4 points here
    slots = [("field", k) for k in range(9)]    # ("field", k) or ("link", block index)
    first_in = {}                               # class -> first block inserted

    def insert(idx):
        cls = hdr[idx] >> 5
        if mutation == "cls_shift6":            # planted: wrong shift
            cls >>= 1
        cls = min(cls, 8)
        tgt = slots[cls]
        if tgt[0] == "field":
            first_in.setdefault(cls, idx)
        else:
            link[tgt[1]] = idx                  # the chain write lands in prev block's +4
        slots[cls] = ("link", idx)

    cand = None
    z = set()                                   # indices whose +4 was zeroed on visit
    for i, (size, free) in enumerate(blocks):
        if not free:
            continue                            # occupied: no zeroing, candidate untouched
        if mutation != "no_visit_zero":         # planted: forget the zeroing on visit
            z.add(i)
        if cand is not None:
            adjacent = offs[i] == offs[cand] + hdr[cand]
            total = hdr[cand] + size
            allow = total < 0x10000
            if mutation == "merge_guard_ge":    # planted: <= instead of <
                allow = total <= 0x10000
            if adjacent and allow:
                hdr[cand] = total               # X absorbed; cand keeps its slot
                continue
            insert(cand)
        cand = i
    if cand is not None and mutation != "drop_final_flush":   # planted: skip the flush
        insert(cand)

    fields = [base + offs[first_in[k]] if k in first_in else 0 for k in range(9)]
    brows = []
    for i, (_, free) in enumerate(blocks):
        word = hdr[i] & 0xFFFF
        if not free:
            val = PATTERN_DWORD                 # skipped whole; +4 keeps the prefill
        elif i in link:
            val = base + offs[link[i]]
        elif i in z:
            val = 0                             # zeroed on visit (terminator is idempotent)
        else:
            val = PATTERN_DWORD                 # only reachable via the no_visit_zero mutant
        brows.append((base + offs[i], word, val))
    return {"clear": 0, "fields": fields, "blocks": brows}


def make_cases(count):
    rng = random.Random(0x411DC0)
    fixed = [
        [],                                     # empty run: terminator only
        [(8, True)],                             # lone free block: flush alone inserts it
        [(16, False)],                           # occupied only: nothing happens
        [(16, True), (16, True)],                # adjacent merge -> class 1
        [(0x8000, True), (0x8000, True)],        # sum exactly 0x10000: guard blocks the merge
        [(16, True), (32, False), (16, True)],   # occupied breaks adjacency but not the chain
        [(8, True), (16, False), (24, True), (32, False), (40, True)],  # gaps: class mix
        [(0x1F0, True)],                         # single block clamps class at 8
        [(0x28, True), (0xF8, True)],            # merge across a boundary, then clamp
        [(8, True), (0x8000, True), (0x7FF8, True)],  # two merges, third blocked at 0x10000
        [(0x8000, True), (0x7FF8, True)],        # adjacent merge exactly at the 0xFFFF edge
        [(16, True), (16, False)],               # occupied trailing after a free block
    ]
    cases = list(fixed)                         # the hand cases always run, even at --count 1
    fixed_count = len(cases)
    sizes = [8, 16, 24, 32, 40, 48]
    while len(cases) < max(count, fixed_count):
        blocks = []
        for _ in range(rng.randrange(2, 7)):
            size = rng.choice(sizes + [0x7FF8, 0x8000]) if rng.randrange(10) == 0 else rng.choice(sizes)
            blocks.append((size, rng.random() < 0.65))
        cases.append(blocks)
    return cases[:max(count, fixed_count)]


def check(rig, blocks, mutation=None):
    got = rig.run(blocks)
    want = model(blocks, rig.buf, mutation=mutation)
    problems = [f"{k}: {got[k]!r} != {want[k]!r}" for k in want if got[k] != want[k]]
    if problems:
        raise CaseFailure(f"blocks {blocks}: " + "; ".join(problems))


class Rig:
    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.buf = 0

    def run(self, blocks):
        """blocks: list of (size u16 >= 8, free bool). Returns the observable end state."""
        m = self.machine
        total = sum(size for size, _ in blocks)
        struct = m.alloc(0x100)
        buf = m.alloc(total + 16)
        self.buf = buf
        m.mu.mem_write(buf, bytes([PATTERN]) * (total + 16))
        addr = buf
        metas = []
        for size, free in blocks:
            m.mu.mem_write(addr, size.to_bytes(2, "little"))
            m.mu.mem_write(addr + 3, bytes([0x02 if free else 0x00]))
            metas.append((addr, size))
            addr += size
        sentinel = buf + total
        m.w32(struct + 0x1C, buf)
        m.w32(struct + 0x20, sentinel)
        m.w32(struct + 0x24, 0x11223344)        # nonzero: the clear must show
        for i in range(9):
            m.w32(struct + 0x38 + 4 * i, 0xCC00CC00 | i)   # not a valid pointer
        m.call(FUNC, regs={"EAX": struct})
        if m.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise CaseFailure("did not return cleanly")
        out = {
            "clear": m.s32(struct + 0x24),
            "fields": [m.r32(struct + 0x38 + 4 * i) for i in range(9)],
            "blocks": [(a, m.r16(a), m.r32(a + 4)) for a, _ in metas],
        }
        return out


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path)
    parser.add_argument("--count", type=int, default=26)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")

    exe = args.exe
    if exe is None:
        import os
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    rig = Rig(str(exe))
    cases = make_cases(args.count)
    for blocks in cases:
        check(rig, blocks)
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} storm_free_run_coalesce")

    if args.mutation_check:
        mutants = [
            ("merges a run that reaches exactly 0x10000", "merge_guard_ge"),
            ("buckets by size >> 6 instead of >> 5", "cls_shift6"),
            ("leaves visited free blocks unzeroed", "no_visit_zero"),
            ("skips the trailing flush", "drop_final_flush"),
        ]
        for name, mutation in mutants:
            caught = False
            for blocks in cases:
                try:
                    check(rig, blocks, mutation=mutation)
                except CaseFailure as err:
                    print(f"mutant {name}: caught - {err}")
                    caught = True
                    break
            if not caught:
                raise SystemExit(f"mutant {name} was not caught on any case")
        print("mutants ok")


if __name__ == "__main__":
    main()