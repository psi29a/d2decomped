#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00643200 (drlg_idle_level_sweep) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python drlg_idle_level_sweep.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00643200

FUN_00643200 takes the act object in ECX (94 bytes, 0x643200..0x64325d).
drlg.md's idle sweep: it walks the level list at act +0x47c (next +0x1ac),
keeps the pool word at act +0x478, and for every level with no rooms up
([+0xc] zero) but a room2 list ([+0x10] nonzero):

1. A non-zero idle counter [+0x1d4] is decremented by one.
2. At zero it calls FUN_00643060(level); a 1 answer rebuilds the level with
   FUN_00642010(pool_word, 1), and a 0 answer resets the counter to 10.

## The oracle

Each case plants an act block and up to six level nodes (rooms-up flag, room
list flag, idle counter) in one region and runs game.exe's own walk over
them; both callees are hooked to record and answer. The observations are
the recorded calls and every node's idle counter afterwards. Mutants
`counter_reset_is_nine`, `decrement_skipped`, `rebuild_flag_is_zero`,
`free_result_inverted`, `rooms_up_check_ignored` and
`next_offset_is_0x1b0` plant model faults; each is caught at the default
count and at `--count 1`. The +0x1b0 word beside every node's real next is
left zero, so that mutant stops the walk after the first node.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x643200
NAME = "drlg_idle_level_sweep"
FREE_TILES = 0x643060              # (level), stdcall RET 4: 0 while rooms block, else 1
REBUILD = 0x642010                 # (pool word, flag), stdcall RET 8
POOL_WORD = 0x9ABCDEF0             # what act +0x478 holds in every case
NODE_BYTES = 0x200                 # one node block per level; fields end at +0x1d8
MAX_NODES = 6
ACT_WORDS = 0x500
LIMIT = 20000
STOCK = ("56" "8b b1 7c 04 00 00" "85 f6" "57" "8b b9 78 04 00 00" "74 49"
         "83 7e 0c 00" "75 39" "83 7e 10 00" "74 33" "8b 86 d4 01 00 00"
         "85 c0" "74 0b" "83 c0 ff" "89 86 d4 01 00 00" "eb 1e" "56"
         "e8 27 fe ff ff" "85 c0" "74 0a" "6a 01" "57" "e8 cb ed ff ff"
         "eb 0a" "c7 86 d4 01 00 00 0a 00 00 00" "8b b6 ac 01 00 00"
         "85 f6" "75 b7" "5f" "5e" "c3")


def stock_bytes(machine):
    """The body the model rebuilds, so a patched exe claims nothing."""
    want = bytes.fromhex(STOCK.replace(" ", ""))
    got = bytes(machine.read(ADDR, len(want)))
    if got != want:
        raise SystemExit(f"FUN_{ADDR:08x} does not carry the {len(want)} body this oracle "
                         f"reads: {got.hex()}")


class Rig:
    """One emulator with both callees hooked and one fixed node region."""

    def __init__(self, exe):
        self.machine = machine = emu.Emu(exe)
        stock_bytes(machine)
        self.act = machine.alloc(ACT_WORDS)
        self.nodes_base = machine.alloc(MAX_NODES * NODE_BYTES)
        self.planted = []                    # (address, counter) of this case's nodes
        self.calls = []
        self.free_answer = 0

        def on_free(e):
            self.calls.append(("free_tiles", e.arg(0)))
            return self.free_answer

        def on_rebuild(e):
            self.calls.append(("rebuild", e.arg(0), e.arg(1)))
            return 0

        machine.hook(FREE_TILES, on_free, 1)
        machine.hook(REBUILD, on_rebuild, 2)

    def run(self, case):
        (nodes, free_answer) = case
        machine = self.machine
        self.calls = []
        self.free_answer = free_answer & 0xFFFFFFFF
        machine.w32(self.act + 0x478, POOL_WORD)
        addresses = [self.nodes_base + index * NODE_BYTES for index in range(len(nodes))]
        self.planted = []
        for index, (rooms_up, has_rooms, counter) in enumerate(nodes):
            node = addresses[index]
            machine.w32(node + 0xC, rooms_up & 0xFFFFFFFF)
            machine.w32(node + 0x10, has_rooms & 0xFFFFFFFF)
            nxt = addresses[index + 1] if index + 1 < len(addresses) else 0
            machine.w32(node + 0x1AC, nxt)
            machine.w32(node + 0x1D4, counter & 0xFFFFFFFF)
            self.planted.append((node, counter))
        machine.w32(self.act + 0x47C, addresses[0] if addresses else 0)
        machine.call(ADDR, ecx=self.act, limit=LIMIT)
        counters = tuple(machine.r32(node + 0x1D4) for (node, _) in self.planted)
        return {"calls": tuple(self.calls), "counters": counters}


def model(rig, case, mutation=None):
    """What FUN_00643200 should leave: the calls and every counter."""
    (nodes, free_answer) = case
    addresses = [rig.nodes_base + index * NODE_BYTES for index in range(len(nodes))]
    counters = [counter & 0xFFFFFFFF for (_, _, counter) in nodes]
    calls = []
    walk = range(len(nodes))
    if mutation == "next_offset_is_0x1b0":
        walk = walk[:1]                          # the +0x1b0 word is zero: one node only
    for index in walk:
        (rooms_up, has_rooms, _) = nodes[index]
        eligible = has_rooms != 0 and (
            rooms_up == 0 or mutation == "rooms_up_check_ignored")
        if not eligible:
            continue
        if counters[index] != 0:
            if mutation != "decrement_skipped":
                counters[index] -= 1
            continue
        calls.append(("free_tiles", addresses[index]))
        answer = free_answer & 0xFFFFFFFF
        hit = (answer != 0) != (mutation == "free_result_inverted")
        if hit:
            flag = 0 if mutation == "rebuild_flag_is_zero" else 1
            calls.append(("rebuild", POOL_WORD, flag))
        else:
            counters[index] = 9 if mutation == "counter_reset_is_nine" else 10
    return {"calls": tuple(calls), "counters": tuple(counters)}


def fixed_cases():
    """((rooms up, room list, idle counter) per node, the free answer)."""
    return [
        ([], 1),                                 # an empty list: no visit at all
        ([(0, 1, 5)], 1),                        # eligible with a counter: one less
        ([(0, 1, 0)], 1),                        # at zero and free answers 1: rebuild
        ([(0, 1, 0)], 0),                        # at zero and free answers 0: reset to 10
        ([(1, 1, 7), (0, 1, 3)], 1),             # rooms up skips the first; second counts
        ([(0, 0, 9), (0, 1, 2)], 0),             # no room list skips the first
        ([(0, 1, 0), (0, 1, 0)], 1),             # two rebuilds in one walk
    ]


def random_case(rng):
    nodes = [(rng.choice((0, 0, 1, rng.getrandbits(32))),
              rng.choice((0, 1, rng.getrandbits(32))),
              rng.choice((0, 0, 1, 9, 10, rng.randrange(0, 20))))
             for _ in range(rng.randrange(0, MAX_NODES + 1))]
    free = rng.choice((0, 1, 1, rng.getrandbits(32)))
    return (nodes, free)


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first difference."""
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    rig.cases_run = len(cases)
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(rig, case, mutation)
        for key in ("calls", "counters"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{ADDR:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
    return None


MUTATIONS = ("counter_reset_is_nine", "decrement_skipped", "rebuild_flag_is_zero",
             "free_result_inverted", "rooms_up_check_ignored", "next_offset_is_0x1b0")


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