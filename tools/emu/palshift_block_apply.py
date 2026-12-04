# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00477060 (palshift_block_apply) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python palshift_block_apply.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00477060

FUN_00477060 takes an index in EAX and a struct pointer in EDX (the caller
FUN_00477170 at 0x4773f9 sets both right before the call) and ends in RET with
no meaningful return value. The header pointer P = DAT_0x744304 gates
everything; every compare is signed:

    r >= 0, r < signed(P+0xa80)
    v = int16 at P[+0xa78] + 0x18 + r*0x1a8, signed(v) >= 0
    signed(v) < signed(P+0xa98), rec = P[+0xa90] + v*0x134 nonzero
    byte [rec+0x11c] == 2

When a guard fails nothing happens. When all pass, the 0x800-byte region at
struct+0x804 is first overwritten with a copy of struct+4..struct+0x804
(REP MOVSD, 0x200 dwords), then for every byte j of that region c = T[copy[j]]
with T = DAT_0x7bb384 (read once); if c is nonzero, struct+0x804+j becomes c.
A zero lookup value leaves the copied byte in place and the source region is
never modified.

DAT_0x7bb384 is the PalShift lookup written by FUN_00476e30/FUN_00476ea0 and
freed by d2d_palshift_free; palshift_find sits at 0x477030 in the same module.

The harness builds a fake header, row table, record array (recbase aimed into
it so the flag byte read is deterministic), lookup table and struct on the
emulator heap, poisons every region with a pattern, then compares the whole
struct afterwards: dest region exactly as modelled, source band and outer
guard bands unchanged, and both the row table and record array untouched.
Draws put r outside the count on both sides, v at -1/0/limit-1/limit, flag
bytes 2 or not, and recbase 0 with v == 0 for the nonzero-rec guard.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x477060

HEADER_G = 0x744304            # DAT_0x744304: P pointer
TABLE_G = 0x7BB384             # DAT_0x7bb384: lookup table pointer
ROW_STRIDE = 0x1A8
REC_STRIDE = 0x134
BUF_LEN = 0x800
SRC_OFF = 4                    # struct+4..struct+0x804 is the source band
DST_OFF = 0x804                # struct+0x804..struct+0x1004 is the dest band


def s32(value):
    value &= 0xFFFFFFFF
    return value - 0x100000000 if value >= 0x80000000 else value


def i16(value):
    value &= 0xFFFF
    return value - 0x10000 if value >= 0x8000 else value


def passes_guards(r, count, v, limit, recbase, flag):
    """The asm guard chain; all comparisons signed, rec nonzero checked first."""
    if r < 0 or r >= s32(count):
        return False
    if v < 0 or v >= s32(limit):
        return False
    rec = (recbase + v * REC_STRIDE) & 0xFFFFFFFF
    if rec == 0:
        return False
    return flag == 2


def expect_dest(src_bytes, table, r, count, v, limit, recbase, flag, mutation):
    """None when a guard fails (nothing is written), else the 0x804-band bytes."""
    active = passes_guards(r, s32(count), v, s32(limit), recbase, flag)
    if mutation == "guard_count_permissive" and r == s32(count):   # bug: off-by-one on count
        active = True
    if not active:
        return None
    dest = bytearray(src_bytes)                 # REP MOVSD runs before any remap
    for j in range(BUF_LEN):
        idx = (src_bytes[j] + 1) if mutation == "idx_plus_one" else src_bytes[j]
        c = table[idx & 0xFF]
        if mutation == "no_remap":              # bug: copy only, never remap
            continue
        store = (c != 0) if mutation != "remap_inverted" else (c == 0)
        if store:
            dest[j] = c
    return bytes(dest)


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
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    rng = random.Random(args.seed)
    machine = emu.Emu(str(exe))
    cases = []
    for _ in range(args.count):
        count = rng.randrange(2, 8)
        limit = rng.choice((4, 8, 16, rng.randrange(2, 24)))
        r = rng.choice((-2, -1, 0, 1, 2, count - 1, count, count + 1, rng.randrange(0, 30)))
        v_pool = (-1, 0, 1, limit - 1, limit, limit + 5, rng.randrange(-3, limit + 6))
        v = rng.choice(v_pool) & 0xFFFF                     # stored as int16 in the row table
        flag = rng.choice((2, 2, 0, 1, 3, rng.randrange(256)))
        zero_rec = v == 0 and rng.random() < 0.2            # recbase 0 hits the rec!=0 guard
        cases.append((r & 0xFFFFFFFF, count, v, limit, flag, zero_rec))

    def run_one(r_bits, count, v16, limit, flag, zero_rec, mutation):
        v = i16(v16)
        rows_fit = max(count + 2, 8)                       # row slots the guard chain may read
        rowsz = rows_fit * ROW_STRIDE + 0x20
        recs = limit + 8                                   # every non-negative drawn v fits
        recsz = recs * REC_STRIDE + 0x200
        hdr = machine.alloc(0xB00, zero=True)
        rowb = machine.alloc(rowsz, zero=True)
        recb = machine.alloc(recsz, zero=True)
        table = machine.alloc(0x100, zero=False)
        sbuf = machine.alloc(DST_OFF + BUF_LEN + 0x40, zero=True)
        for base, size in ((hdr, 0xB00), (rowb, rowsz), (recb, recsz),
                           (table, 0x100), (sbuf, DST_OFF + BUF_LEN + 0x40)):
            for off in range(0, size - 3, 4):
                machine.w32(base + off, 0xA5A50000 ^ (off >> 2) ^ base)

        tab = bytes(rng.randrange(0x100) if rng.random() < 0.75 else 0 for _ in range(0x100))
        machine.mu.mem_write(table, tab)                    # biased non-zero: remap usually visible

        r = s32(r_bits)
        if 0 <= r < rows_fit:                              # only slots the guards can reach
            machine.mu.mem_write(rowb + 0x18 + r * ROW_STRIDE, struct.pack("<H", v16))

        recbase = 0 if zero_rec else recb                  # aim rec into the array; 0+v==0 skips the read
        if recbase != 0 and 0 <= v < recs:
            machine.mu.mem_write(recbase + v * REC_STRIDE + 0x11C, bytes([flag]))
        machine.w32(hdr + 0xA78, rowb)
        machine.w32(hdr + 0xA80, count & 0xFFFFFFFF)
        machine.w32(hdr + 0xA90, recbase)
        machine.w32(hdr + 0xA98, limit & 0xFFFFFFFF)
        machine.w32(HEADER_G, hdr)
        machine.w32(TABLE_G, table)

        struct_before = bytes(machine.read(sbuf, DST_OFF + BUF_LEN + 0x40))
        src_bytes = bytes(machine.read(sbuf + SRC_OFF, BUF_LEN))
        recb_before = bytes(machine.read(recb, recsz))
        rows_before = bytes(machine.read(rowb, rowsz))

        machine.call(ADDR, edx=sbuf, regs={"EAX": r_bits}, limit=50_000)
        if machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{ADDR:08x} did not return within the budget")

        want_dest = expect_dest(src_bytes, tab, r, count, v, limit, recbase, flag, mutation)
        after = bytearray(struct_before)
        if want_dest is not None:
            after[DST_OFF:DST_OFF + BUF_LEN] = want_dest
        got = bytes(machine.read(sbuf, DST_OFF + BUF_LEN + 0x40))
        problems = []
        if got != bytes(after):
            for i, (a, b) in enumerate(zip(got, bytes(after))):
                if a != b:
                    problems.append(f"struct+{i:#x}: {a:#x} want {b:#x}")
                    break
        if bytes(machine.read(recb, recsz)) != recb_before:
            problems.append("record array was modified")
        if bytes(machine.read(rowb, rowsz)) != rows_before:
            problems.append("row table was modified")
        return problems

    for number, case in enumerate(cases):
        problems = run_one(*case, None)
        if problems:
            raise SystemExit(f"case {number}: r={case[0]:#x} count={case[1]} v={case[2]:#x} "
                             f"limit={case[3]}: " + "; ".join(problems))
    print(f"ok: {len(cases)} cases of FUN_00477060 (palshift_block_apply)")

    if args.mutation_check:
        for mutation in ("no_remap", "remap_inverted", "idx_plus_one", "guard_count_permissive"):
            caught = None
            for number, case in enumerate(cases):
                problems = run_one(*case, mutation)
                if problems:
                    caught = (number, problems[0])
                    break
            if caught is None:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: case {caught[0]} {caught[1]}")


if __name__ == "__main__":
    main()
