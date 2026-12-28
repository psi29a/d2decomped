#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0047a070 (roster_hostile_or_unknown) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python roster_hostile_or_unknown.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0047a070

FUN_0047a070 takes two player ids, ECX and EDX (80 bytes, 0x47a070..0x47a0bf).
Its callers build name labels and the pet/hostile checks (cursor-units.md,
pet_is_hostile_to_unit): the result is the label's "hostile or unknown" flag.
Measured body:

1. Each id goes through `roster_find` (FUN_004792e0). When either record is
   missing the answer is 1 — unknown counts as hostile (cursor-units.md).
2. Both records share an area word (+0x22) that is not 0xffff: same party,
   the answer is 0 and nothing else runs.
3. Otherwise the relation query FUN_004dc440(first record's id, second
   record's id, mask 8 — hostile, party.md) answers; the NEG/SBB/NEG tail
   collapses any nonzero answer to 1 and zero to 0.

## The oracle

Each case plants two fake roster records (id at +0x10, area word at +0x22),
seeds which lookups find them and what the relation query returns, then calls;
the observations are EAX, EIP, ESP and the query's captured ids and mask.
Mutants `missing_returns_zero`, `party_gate_dropped`, `wrong_area_sentinel`,
`swapped_query_ids`, `wrong_hostile_mask` and `relation_sign_kept` plant
model faults; each is caught at the default count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x47A070
NAME = "roster_hostile_or_unknown"
FIND = 0x4792E0               # roster_find: the id in EDX, plain RET, record or 0 out
QUERY = 0x4DC440              # relation read: ECX mine's id, EDX other's id, mask on stack
ID_A = 0xABCD0001             # what the first fake record holds at +0x10
ID_B = 0x9999FFFE             # and the second
RECORD_WORDS = 0x40           # enough of a record for +0x10 and +0x22
AREA_SENTINEL = 0xFFFF        # "no area": two records there still run the query
HOSTILE_MASK = 8              # the relation bit 8 (party.md)
LIMIT = 2000
STOCK = ("56" "57" "8b fa" "8b d1" "e8 65 f2 ff ff" "8b d7" "8b f0"
         "e8 5c f2 ff ff" "85 f6" "74 30" "85 c0" "74 2c" "0f b7 4e 22"
         "66 3b 48 22" "75 0c" "66 81 f9 ff ff" "74 05" "5f" "33 c0" "5e"
         "c3" "8b 50 10" "8b 4e 10" "6a 08" "e8 91 23 06 00" "f7 d8"
         "1b c0" "5f" "f7 d8" "5e" "c3" "5f" "b8 01 00 00 00" "5e" "c3")


def stock_bytes(machine):
    """The body the model rebuilds, so a patched exe claims nothing."""
    want = bytes.fromhex(STOCK.replace(" ", ""))
    got = bytes(machine.read(ADDR, len(want)))
    if got != want:
        raise SystemExit(f"FUN_{ADDR:08x} does not carry the {len(want)} body this oracle "
                         f"reads: {got.hex()}")


class Rig:
    """One emulator; each case seeds two lookups and the relation answer."""

    def __init__(self, exe):
        self.machine = machine = emu.Emu(exe)
        stock_bytes(machine)
        self.record_a = machine.alloc(RECORD_WORDS)
        self.record_b = machine.alloc(RECORD_WORDS)
        self.lookups = []
        self.queries = []

        def on_find(e):
            return self.lookups.pop(0)

        self.relation = [0]

        def on_query_value(e):
            self.queries.append((e.mu.reg_read(UC_X86_REG_ECX),
                                 e.mu.reg_read(UC_X86_REG_EDX), e.arg(0)))
            return self.relation[0]

        machine.hook(FIND, on_find, 0)
        machine.hook(QUERY, on_query_value, 1)

    def run(self, case):
        (found_a, found_b, area_a, area_b, relation) = case
        machine = self.machine
        for record, area in ((self.record_a, area_a), (self.record_b, area_b)):
            machine.w32(record + 0x10, ID_A if record is self.record_a else ID_B)
            machine.mu.mem_write(record + 0x22,
                                  bytes([area & 0xFF, (area >> 8) & 0xFF]))
        self.lookups = [self.record_a if found_a else 0,
                        self.record_b if found_b else 0]
        self.queries = []
        self.relation[0] = relation & 0xFFFFFFFF
        result = machine.call(ADDR, ecx=0x11, edx=0x22, limit=LIMIT)
        return {"eax": result & 0xFFFFFFFF,
                "eip": machine.mu.reg_read(UC_X86_REG_EIP),
                "esp": machine.mu.reg_read(UC_X86_REG_ESP),
                "queries": tuple(self.queries)}


def model(rig, case, mutation=None):
    """What FUN_0047a070 should answer: the hostile-or-unknown flag."""
    (found_a, found_b, area_a, area_b, relation) = case
    if not found_a or not found_b:
        answer = 0 if mutation == "missing_returns_zero" else 1
        return {"eax": answer & 0xFFFFFFFF, "eip": emu.RET_MAGIC,
                "esp": emu.STACK + emu.STACK_SIZE - 0x1000, "queries": ()}
    shared = area_a == area_b
    sentinel = 0 if mutation == "wrong_area_sentinel" else AREA_SENTINEL
    same_party = shared and (mutation == "party_gate_dropped" or area_a != sentinel)
    queries = ((ID_B, ID_A, HOSTILE_MASK) if mutation == "swapped_query_ids"
               else (ID_A, ID_B, 1 if mutation == "wrong_hostile_mask" else HOSTILE_MASK))
    if same_party:
        return {"eax": 0, "eip": emu.RET_MAGIC,
                "esp": emu.STACK + emu.STACK_SIZE - 0x1000, "queries": ()}
    answer = (relation & 0xFFFFFFFF) if mutation == "relation_sign_kept" \
        else (1 if relation & 0xFFFFFFFF else 0)
    return {"eax": answer & 0xFFFFFFFF, "eip": emu.RET_MAGIC,
            "esp": emu.STACK + emu.STACK_SIZE - 0x1000,
            "queries": ((queries[0], queries[1], queries[2]),)}


def fixed_cases():
    """(found_a, found_b, area_a, area_b, relation): every branch at count 1."""
    return [
        (True, False, 3, 4, 8),                  # no second record: unknown, 1
        (False, True, 1, 2, -1),                 # no first record: 1 before anything reads
        (True, True, 5, 5, 8),                   # same area: same party, 0
        (True, True, 0, 0, 8),                   # the same at area 0, not the sentinel
        (True, True, AREA_SENTINEL, AREA_SENTINEL, 8),  # two records "nowhere": query
        (True, True, 7, 8, 0),                   # areas differ, relation clear: 0
        (True, True, 2, 3, -5),                  # a negative relation answer is still hostile
    ]


def random_case(rng):
    area = rng.choice((rng.getrandbits(16), AREA_SENTINEL, 0))
    other = rng.choice((area, AREA_SENTINEL, 0, rng.getrandbits(16)))
    relation = rng.choice((0, HOSTILE_MASK, -1, rng.getrandbits(32)))
    return (rng.choice((True, False)), rng.choice((True, False)), area, other, relation)


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first difference."""
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    rig.cases_run = len(cases)
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(rig, case, mutation)
        for key in ("eax", "eip", "esp", "queries"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{ADDR:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
    return None


MUTATIONS = ("missing_returns_zero", "party_gate_dropped", "wrong_area_sentinel",
             "swapped_query_ids", "wrong_hostile_mask", "relation_sign_kept")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{ADDR:08x} {NAME}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{ADDR:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()