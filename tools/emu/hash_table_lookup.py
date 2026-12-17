#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0052e650: the hash-table lookup of the server game list (and its twins).

    cd tools/emu && .venv/bin/python hash_table_lookup.py \
        --exe ../../../deps/bin/game.exe --mutation-check

The reading (Ghidra `Disasm 0x52e650 0x52e6b0`, 2026-12-17; net-join.md
"the server's game list", celcmp.md) is: fastcall **ECX** the table, stack
the key and a second word the body does not read, `RET 8`. The bucket is
`key & [ECX+0x24]`, 12 bytes per bucket in `[ECX+0x1c]`: the link offset at
+0, a word at +4 the body skips, the record head at +8. A head that is 0 or
negative (signed) answers 0 (EDX 0). Otherwise the walk compares each record's +0
word with the key — a hit answers the record — and takes the next record
from `[offset + record + 4]`, continuing while that is positive (signed);
a non-positive next answers 0. EDX at the return: -1 when the first record
hits, otherwise the last `offset + record` sum computed. The same code is
the CELLIST lookup (`FUN_006030e0`/`FUN_00603250`, celcmp.md) and this
table's copy is `FUN_0052e6b0`. Re-check with

    tools/ghidra/project D2Decomp -process game.exe -noanalysis -readOnly \
        -scriptPath tools/ghidra/scripts -postScript Disasm 0x52e650 0x52e6b0 /tmp/d.txt

# gaps-runs: 0052e650
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBP, UC_X86_REG_EBX,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

CLAIMS = (
    "head_low_returns_head",
    "guard_edx_wrong",
    "first_match_edx_wrong",
    "miss_edx_wrong",
    "key_test_dropped",
    "key_test_inverted",
    "next_offset_wrong",
    "walk_stops_at_first",
    "mask_offset_wrong",
    "base_offset_wrong",
    "answer_is_key",
)

FUNC = 0x52E650
NAME = "hash_table_lookup"
TABLE_SIZE = 0x30
TABLE_BASE = 0x1C                                   # the bucket array pointer
TABLE_BASE_ALT = 0x18                               # a word the body skips
TABLE_MASK = 0x24                                   # the bucket mask
TABLE_MASK_ALT = 0x20                               # a word the body skips
BUCKET_SIZE = 12
BUCKET_OFFSET = 0x0                                 # the link offset added to a record
BUCKET_HEAD = 0x8                                   # the first record
RECORD_BLOCK = 0x20
RECORD_SPAN = 8                                     # the record sits at block + 8
MASK32 = 0xFFFFFFFF
EBX_KEEP = 0xEB3EB3EB
ESI_KEEP = 0xE51E51E5
EDI_KEEP = 0xED1ED1ED
ARG_BYTES = 8                                       # the key and the skipped word
ENTRY_BYTES = 4 + ARG_BYTES
CALL_LIMIT = 200000


class CaseFailure(Exception):
    pass


def pattern(size):
    return bytes(((i * 17 + 3) & 0xFF) for i in range(size))


def s32(value):
    return value - (1 << 32) if value & 0x80000000 else value


class Case:
    """One lookup: the table, its buckets, the record rows and the head spec."""

    def __init__(self, machine, mask=7, mask_alt=3, link_off=0, key=0x104,
                 second=0x77777777, head="first", rows=((0x999, 1), (0x104, None))):
        self.mask = mask
        self.mask_alt = mask_alt
        self.link_off = link_off
        self.key = key
        self.second = second
        self.rows = tuple(rows)
        self.head_spec = head
        self.table = machine.alloc(TABLE_SIZE)
        machine.mu.mem_write(self.table, pattern(TABLE_SIZE))
        self.base = machine.alloc(BUCKET_SIZE * (mask + 1))
        self.base_alt = machine.alloc(BUCKET_SIZE * (mask + 1))
        machine.mu.mem_write(self.base, pattern(BUCKET_SIZE * (mask + 1)))
        machine.mu.mem_write(self.base_alt, pattern(BUCKET_SIZE * (mask + 1)))
        addrs = []
        for _key, _link in self.rows:
            block = machine.alloc(RECORD_BLOCK)
            machine.mu.mem_write(block, pattern(RECORD_BLOCK))
            addrs.append(block + RECORD_SPAN)
        self.entries = tuple((addrs[i], rkey, addrs[link] if link is not None else 0)
                             for i, (rkey, link) in enumerate(self.rows))
        self.bucket_heads = {}
        self.bucket_heads_alt = {}
        for b in range(mask + 1):
            machine.w32(self.base + BUCKET_SIZE * b + BUCKET_OFFSET, link_off & MASK32)
            machine.w32(self.base + BUCKET_SIZE * b + BUCKET_HEAD, 0)
            machine.w32(self.base_alt + BUCKET_SIZE * b + BUCKET_HEAD, 0)
        head_addr = 0
        if self.rows and self.head_spec == "first":
            head_addr = addrs[0]
        elif self.head_spec != "first":
            head_addr = self.head_spec & MASK32
        if head_addr or self.rows:
            self.bucket_heads[key & mask] = head_addr
        for b, addr in self.bucket_heads.items():
            machine.w32(self.base + BUCKET_SIZE * b + BUCKET_HEAD, addr)
        for addr, rkey, nxt in self.entries:
            machine.w32(addr, rkey)
            machine.w32(addr + link_off + 4, nxt)
        machine.w32(self.table + TABLE_BASE_ALT, self.base_alt)
        machine.w32(self.table + TABLE_BASE, self.base)
        machine.w32(self.table + TABLE_MASK_ALT, mask_alt & MASK32)
        machine.w32(self.table + TABLE_MASK, mask & MASK32)


def entry_stack():
    """The ESP machine.call starts FUN_0052e650 at."""
    return emu.STACK + emu.STACK_SIZE - 0x1000 - ENTRY_BYTES


def simulate(case, claim=None):
    """The answer (EAX) and EDX at the return, from the case data alone."""
    mask = case.mask_alt if claim == "mask_offset_wrong" else case.mask
    heads = case.bucket_heads_alt if claim == "base_offset_wrong" else case.bucket_heads
    head = heads.get(case.key & mask, 0)
    if s32(head) <= 0:
        if claim == "head_low_returns_head":
            return head, 0
        if claim == "guard_edx_wrong":
            return 0, MASK32
        return 0, 0
    nodes = {addr: (rkey, nxt) for addr, rkey, nxt in case.entries}
    p = head
    prev = 0
    first = True
    offset = case.link_off
    while True:
        rkey, nxt = nodes[p]
        hit = rkey == case.key
        if claim == "key_test_dropped":
            hit = True
        elif claim == "key_test_inverted":
            hit = rkey != case.key
        if hit:
            if first and claim == "first_match_edx_wrong":
                edx = (offset + p) & MASK32
            else:
                edx = MASK32 if first else (offset + prev) & MASK32
            return (case.key if claim == "answer_is_key" else p), edx
        if claim in ("next_offset_wrong", "walk_stops_at_first"):
            return 0, (offset + p) & MASK32
        if s32(nxt) <= 0:
            if claim == "miss_edx_wrong":
                return 0, 0
            return 0, (offset + p) & MASK32
        prev = p
        p = nxt
        first = False


def verify(machine, case, claim=None):
    """One real lookup against the model, or against a bent model when claimed."""
    want_answer, want_edx = simulate(case, claim)
    diffs = []
    answer = machine.call(FUNC, case.key, case.second, ecx=case.table,
                          regs={"ebx": EBX_KEEP, "esi": ESI_KEEP, "edi": EDI_KEEP},
                          limit=CALL_LIMIT)
    mu = machine.mu
    if answer != want_answer & MASK32:
        diffs.append(f"EAX left at {answer:#x}, the model wants {want_answer & MASK32:#x}")
    for name, register, want in (("EBP", UC_X86_REG_EBP, 0), ("EBX", UC_X86_REG_EBX, EBX_KEEP),
                                 ("ESI", UC_X86_REG_ESI, ESI_KEEP), ("EDI", UC_X86_REG_EDI, EDI_KEEP),
                                 ("ECX", UC_X86_REG_ECX, case.table), ("EDX", UC_X86_REG_EDX, want_edx)):
        got = mu.reg_read(register)
        if got != want & MASK32:
            diffs.append(f"{name} left at {got:#x}, the model wants {want & MASK32:#x}")
    left = mu.reg_read(UC_X86_REG_ESP)
    if left != entry_stack() + ENTRY_BYTES:
        diffs.append(f"ESP left at {left:#x}, the model wants {entry_stack() + ENTRY_BYTES:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {mu.reg_read(UC_X86_REG_EIP):#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def fixed_cases(machine):
    """The cases that pin each part of the reading."""
    return [
        Case(machine),                                                           # 0 a miss then a hit
        Case(machine, rows=((0x104, 1), (0x204, None))),                         # 1 the first record hits
        Case(machine, rows=((0x999, 1), (0x888, None))),                         # 2 a miss through two records
        Case(machine, head=0),                                                   # 4 the head is 0
        Case(machine, head=0xFFFFFFFF),                                          # 5 the head is negative
        Case(machine, link_off=-8, rows=((0x999, 1), (0x104, None))),            # 6 a negative link offset
        Case(machine, rows=((0x104, None),)),                                    # 7 one record, it hits
        Case(machine, rows=((0x999, 1), (0x888, 2), (0x104, None))),             # 8 a hit two records deep
    ]


def random_cases(rng, machine, count):
    """Masks, offsets, rows and heads of other shapes."""
    cases = []
    for _ in range(count):
        mask = rng.choice((3, 7, 15))
        link_off = rng.choice((0, -8))
        rows = []
        for i in range(rng.randint(0, 3)):
            link = rng.randrange(i + 1) if i and rng.randrange(2) else None
            rows.append((rng.randrange(0, 0x1000), link))
        head = "first" if rng.randrange(4) else rng.choice((0, 0xFFFFFFFF))
        cases.append(Case(machine,
                          mask=mask,
                          mask_alt=rng.choice((mask + 8, mask ^ 4, 1)),
                          link_off=link_off,
                          key=rng.randrange(0, 0x1000),
                          second=rng.randrange(0, 1 << 32),
                          head=head,
                          rows=tuple(rows)))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    rows = ", ".join(f"(key {r[0]:#x}, link {r[1]})" for r in case.rows)
    return (f"key {case.key:#x}, mask {case.mask}, alt mask {case.mask_alt}, offset "
            f"{case.link_off}, head {case.head_spec}, rows [{rows}]")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261217)
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    cases = fixed_cases(machine)
    cases += random_cases(random.Random(args.seed), machine, max(0, args.count - len(cases)))
    for index, case in enumerate(cases):
        try:
            verify(machine, case)
        except (CaseFailure, RuntimeError) as exc:
            raise SystemExit(f"case {index} failed: {describe(case)}: {exc}") from None
        if args.count <= 20:
            print(f"case {index} ok")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} {NAME}")
    if args.mutation_check:
        for claim in CLAIMS:
            caught = None
            for index, case in enumerate(cases):
                try:
                    verify(machine, case, claim)
                except (CaseFailure, RuntimeError) as exc:
                    caught = f"case {index}: {exc}"
                    break
            if caught is None:
                raise SystemExit(f"UNCATCHED FUN_{FUNC:08x}.{claim}")
            print(f"caught FUN_{FUNC:08x}.{claim} — {caught}"[:190])
        print("mutants ok")


if __name__ == "__main__":
    main()
