#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_006b1290 (implode_index) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python implode_index.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 006b1290

FUN_006b1290 is the range indexer of the PKWARE implode family
(implode-main-loop.md). Three stack words — the work record W, a start pointer and
an end argument — over three pushes and a plain RET, the callers inside
FUN_006b0a10 cleaning them with ADD ESP,0xc. It calls nothing and touches no
import, so no slot is needed.

Over a record image it does three passes:

  1. clears the 2304-word count array at W+0xdc8 (0x480 dwords, STOSD.REP);
  2. counts every byte pair (i, i+1) for i = start .. end-1 under the hash
     4*b0 + 5*b1, which is half of the byte offset 8*b0 + 10*b1 the code builds;
  3. turns those counts into inclusive running totals in place, then walks the
     same pairs from end-1 down to start, decrementing the running total of each
     hash and storing (i - W - 0x27cc) at positions[total-1], so a hash's
     positions come out ascending.

Both passes are do-while, so an empty or inverted range still processes exactly one
pair: the count pass at start and the position pass at end-1. The MOV CX at
0x6b1321 reloads ECX with the running total, so the slot index is that total less
one while the count bucket stays 4*b0 + 5*b1; the two are different calculations and
the oracle pins both as observed.

The oracle runs game.exe's own function against a Python model that replays the
same three passes over one mutable image of the record, so the order of the stores
is pinned too. The planted defects — the clear skipped or one dword long, the hash
factors changed or swapped, exclusive instead of inclusive running totals, the
running-total pass stopping a word early, the position pass run upwards, the slot
index left un-decremented or taken from the hash, the stored value left un-biased,
and the last counted pair dropped — diverge on the fixed cases. ESP stays where the
three stack words left it, EAX comes back holding the slot index of the last
position store, and the saved EBX/ESI/EDI/EBP are restored. Checks game.exe only:
d2d has no counterpart yet.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP
from unicorn.x86_const import UC_X86_REG_EDI, UC_X86_REG_ESI, UC_X86_REG_EIP
from unicorn.x86_const import UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x6B1290
ARG_WORDS = 3                             # the callers clean these up themselves
STACK_BASE = emu.STACK + emu.STACK_SIZE - 0x1000
COUNTS = 0xDC8                            # 2304 words, indexed by 4*b0 + 5*b1
POSITIONS = 0x49D0                        # word slots, indexed by 8*b0
DATA_OFF = 0x2DD0                         # where the indexed bytes sit in the image
DATA_LEN = 0x1000
W_SIZE = POSITIONS + 2 * 0xFFFF + 2      # the whole region the code can reach
SLACK = 0x10000                            # the model image grows past it on demand
RESTORED = {"ebx": UC_X86_REG_EBX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
            "ebp": UC_X86_REG_EBP}


class CaseFailure(Exception):
    pass


def fill(size, seed):
    """A record image with no zero word anywhere: a stale count or slot is visible."""
    return bytearray((((i * 11 + seed + (i >> 9)) & 0xFF) | 0x80) for i in range(size))


def hash_of(b0, b1, mutation):
    if mutation == "hash_second_factor_4":
        return 4 * b0 + 4 * b1
    if mutation == "hash_pair_swapped":
        return 4 * b1 + 5 * b0
    return 4 * b0 + 5 * b1


def model(rec, start, end, mutation):
    """The record image the function must leave behind, replayed in its own order."""
    work = bytearray(rec)

    def word(at):
        return work[at] | (work[at + 1] << 8)

    def put_word(at, value):
        # the record image carries slack past W_SIZE: a hash above 2303 stores past
        # the cleared region and the position slots reach 0x49d0 + 2*0xffff
        while at + 2 > len(work):
            work.append(0)
        work[at] = value & 0xFF
        work[at + 1] = (value >> 8) & 0xFF

    # pass 1: clear the count array, 0x1203 >> 2 dwords floored at one
    dwords = 0x1203 >> 2
    if dwords <= 1:
        dwords = 1
    if mutation == "clear_one_dword_long":
        dwords += 1
    if mutation != "counts_not_cleared":
        for i in range(dwords):
            put_word(COUNTS + 4 * i, 0)
            put_word(COUNTS + 4 * i + 2, 0)

    # pass 2: count the pairs, do-while so an empty range still counts one
    indices = list(range(start, end)) if end > start else [start]
    if mutation == "last_pair_dropped":
        indices.pop()
    for i in indices:
        bucket = hash_of(work[i], work[i + 1], mutation)
        put_word(COUNTS + 2 * bucket, word(COUNTS + 2 * bucket) + 1)

    # pass 3: running totals in place over the cleared region, inclusive by default
    total = 0
    last = COUNTS + 0x1200
    if mutation == "prefix_one_word_short":
        last -= 2
    at = COUNTS
    while True:
        count = word(at)
        total = (total + count) & 0xFFFF
        put_word(at, (total - count) & 0xFFFF if mutation == "prefix_exclusive" else total)
        at += 2
        if at >= last:
            break

    # pass 4: fill the position slots from the end of the range down. The MOV CX at
    # 0x6b1321 reloads ECX with the count, so the slot index is that count less one.
    order = list(range(end - 1, start - 1, -1)) if end > start else [end - 1]
    if mutation == "positions_ascending":
        order = list(range(start, end)) if end > start else [start]
    for i in order:
        bucket = hash_of(work[i], work[i + 1], mutation)
        old = word(COUNTS + 2 * bucket)
        put_word(COUNTS + 2 * bucket, (old - 1) & 0xFFFF)
        index = old if mutation == "slot_index_not_decremented" else (old - 1) & 0xFFFF
        if mutation == "slot_index_is_hash":
            index = bucket
        value = (i - 0x27CC) & 0xFFFF
        if mutation == "value_not_biased":
            value = i & 0xFFFF
        put_word(POSITIONS + 2 * index, value)
        last = (old - 1) & 0xFFFF

    return bytes(work), last


def run_one(machine, case, seed, mutation):
    """One real call plus the model replay on identical images; compares everything."""
    W = machine.alloc(W_SIZE)
    rec = fill(W_SIZE, seed)
    for i, byte in enumerate(case["data"]):
        rec[DATA_OFF + i] = byte
    machine.mu.mem_write(W, bytes(rec))

    start, end = case["start"] + DATA_OFF, case["end"] + DATA_OFF
    before = bytes(machine.mu.mem_read(W, W_SIZE))
    incoming = {"ebx": 0x2468ACE0, "esi": 0x13579BDF, "edi": 0xDECD0DED, "ebp": 0xBADF00D1}

    # the three stack words are the record and the two range pointers, as at the call sites
    machine.call(FUNC, W, W + start, W + end, limit=2000000, regs=incoming)
    after = bytes(machine.mu.mem_read(W, W_SIZE))
    expected, slot = model(before, start, end, mutation)

    diffs = []
    for i in range(W_SIZE):
        if after[i] != expected[i]:
            diffs.append(f"byte {i:#06x}: real {after[i]:#02x} model {expected[i]:#02x}")
            break
    # EAX leaves holding the slot index of the last position store: MOV EAX,ECX at
    # 0x6b1329 reloads the decremented count, and the pops restore the rest
    eax_out = machine.mu.reg_read(UC_X86_REG_EAX)
    if eax_out != slot:
        diffs.append(f"EAX {eax_out:#x} != {slot:#x}, the last position slot index")
    for name, want in incoming.items():
        got = machine.mu.reg_read(RESTORED[name])
        if got != want:
            diffs.append(f"{name} not restored: {got:#x}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append("EIP is not the return magic")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != STACK_BASE - 4 * ARG_WORDS:
        diffs.append(f"ESP {esp:#x} != {STACK_BASE - 4 * ARG_WORDS:#x}, the three stack words left in place")
    if diffs:
        raise CaseFailure(f"{mutation or 'model'} ({case['tag']}): " + "; ".join(diffs))


MUTATIONS = [
    ("counts_not_cleared", "the count array is left as it was"),
    ("clear_one_dword_long", "the clear runs one dword past the count array"),
    ("hash_second_factor_4", "the hash uses 4*b1 instead of 5*b1"),
    ("hash_pair_swapped", "the hash takes the pair the other way round"),
    ("prefix_exclusive", "the running totals exclude their own count"),
    ("prefix_one_word_short", "the running-total pass stops one word early"),
    ("positions_ascending", "the position pass walks the range upwards"),
    ("slot_index_not_decremented", "the slot index keeps the running total undecremented"),
    ("slot_index_is_hash", "the slot index is the pair hash instead of the running total"),

    ("value_not_biased", "the stored value keeps no 0x27cc bias"),
    ("last_pair_dropped", "the count pass stops one pair early"),
]


def fixed_cases():
    """Ranges and layouts; each bend diverges on at least one of them."""
    return [
        {"tag": "repeated pair", "data": bytes([7, 9, 7, 9, 7, 9]), "start": 0, "end": 6},
        {"tag": "zero pair over a stale count", "data": bytes([0, 0, 1, 2]),
         "start": 0, "end": 4},
        {"tag": "empty range", "data": bytes([5, 6, 7, 8]), "start": 2, "end": 2},
        {"tag": "inverted range", "data": bytes([5, 6, 7, 8]), "start": 3, "end": 1},
        {"tag": "one pair only", "data": bytes([0x40, 0x80]), "start": 0, "end": 1},
        {"tag": "distinct first bytes", "data": bytes([1, 2, 3, 4, 5, 6]),
         "start": 0, "end": 6},
    ]


def random_case(rng):
    length = rng.choice([rng.randint(1, 0x40), rng.randint(1, 8), rng.randint(1, 0x200)])
    data = bytes(rng.randrange(0, 0x100) for _ in range(length))
    start = rng.randrange(0, length)
    end = rng.choice([start + rng.randint(0, length - start),
                      rng.randrange(0, length),
                      max(0, start - rng.randint(1, 4))])
    return {"tag": "random", "data": data, "start": start, "end": end}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=20261224)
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
    rng = random.Random(args.seed)
    cases = list(fixed_cases())
    while len(cases) < args.count:
        cases.append(random_case(rng))

    for case_index, case in enumerate(cases):
        try:
            run_one(machine, case, 0x1000 * (case_index + 1), None)
        except CaseFailure as err:
            raise SystemExit(f"case {case_index} ({case['tag']}): FAIL: {err}") from None
    print(f"{len(cases)} cases ok for FUN_006b1290 implode_index")

    if not args.mutation_check:
        return

    uncaught = []
    for name, _ in MUTATIONS:
        caught_at = None
        for case_index, case in enumerate(fixed_cases()):
            try:
                run_one(machine, case, 0x1000 * (case_index + 1), name)
            except CaseFailure:
                caught_at = case_index
                break
        if caught_at is None:
            print(f"mutant {name}: NOT CAUGHT")
            uncaught.append(name)
        else:
            print(f"mutant {name}: caught by fixed case {caught_at}")

    if uncaught:
        raise SystemExit(f"mutants not caught: {', '.join(uncaught)}")


if __name__ == "__main__":
    main()