# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004790b0 (pet list key pair lookup) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python pet_list_key_pair.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004790b0

FUN_004790b0 is a stdcall leaf (RET 0x4); the code and dword scanner and
Ghidra XrefsTo all find no callers. It walks the client's pet list head
DAT_0x7bb5bc through node +0x30 looking for the first node whose +0x8 field
equals ECX, then writes two output dwords:

    match:   [EDX] = [node+0x14], *([ebp arg]) = [node+0x18]
    no match (or null head): both outputs become 0

Both paths always store, so preloaded junk in the outputs must be gone.
Pet-list node layout per game-frontier.md: +4 PetType row, +8 unit id,
+0xc owner id, +0x24 colour record, +0x30 next; +0x14/+0x18 are not named
anywhere yet.

The harness builds chains of fake nodes (0 to 4) on the emulator heap with a
decoy dword at +0x4 and zero kept at +0x28, preloads both outputs with junk,
restores DAT_0x7bb5bc afterwards, then checks: model result for both output
dwords and node memory untouched. Mutants: walk as if every next were null,
compare the +0x4 field, swap the two stored dwords, and skip the no-match
store to out1; each must fail some case.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x4790B0

LIST_G = 0x7BB5BC              # DAT_0x7bb5bc: pet list head
NODE_STRIDE = 0x38             # node block (fields to +0x18, next at +0x30)


def s32(value):
    value &= 0xFFFFFFFF
    return value - 0x100000000 if value >= 0x80000000 else value


def build_node(machine, base, key, d4, a, b):
    """Junk-fill the node block, then place the fields the function reads."""
    junk = struct.pack("<" + "I" * (NODE_STRIDE // 4), *(0xA5A50000 ^ i for i in range(NODE_STRIDE // 4)))
    machine.mu.mem_write(base, junk)
    machine.w32(base + 0x4, d4 & 0xFFFFFFFF)      # decoy compare field
    machine.w32(base + 0x8, key & 0xFFFFFFFF)     # real compare field
    machine.w32(base + 0x14, a & 0xFFFFFFFF)
    machine.w32(base + 0x18, b & 0xFFFFFFFF)
    machine.w32(base + 0x28, 0)                   # kept null: wrong_next mutant reads this as next
    machine.w32(base + 0x30, 0)                   # set to the following node by the caller


def run_case(machine, key_bits, descs, junk1, junk2, mutation):
    """descs: list of (key, d4, a, b) tuples. Returns problem list."""
    key = s32(key_bits)

    # model first, from the description alone
    walk = descs if mutation != "next_via_zero" else descs[:1]   # next always null: only head seen
    hit = None
    for (k, d4, a, b) in walk:
        field = s32(k) if mutation != "compare_field_4" else s32(d4)
        if field == key:
            swap = mutation == "outputs_swapped"
            hit = ((b if swap else a) & 0xFFFFFFFF, (a if swap else b) & 0xFFFFFFFF)
            break
    want = hit if hit is not None else (0, 0)
    if mutation == "no_zero_store" and hit is None:              # bug: out1 keeps its junk on miss
        want = (junk1 & 0xFFFFFFFF, 0)

    # build the same structure in memory
    head = machine.alloc(NODE_STRIDE * max(len(descs), 1), zero=True) if descs else 0
    bases = []
    nxts = []
    for i, (k, d4, a, b) in enumerate(descs):
        base = head + i * NODE_STRIDE
        build_node(machine, base, k, d4, a, b)
        machine.w32(base + 0x30, head + (i + 1) * NODE_STRIDE if i + 1 < len(descs) else 0)
        bases.append(base)
        nxts.append(head + (i + 1) * NODE_STRIDE if i + 1 < len(descs) else 0)
        if i + 1 < len(descs):
            machine.w32(base + 0x30, base + NODE_STRIDE)         # real chain next
    out1b = machine.alloc(8, zero=False)
    out2b = machine.alloc(8, zero=False)
    machine.w32(out1b, junk1)
    machine.w32(out2b, junk2)

    saved_head = machine.r32(LIST_G)
    try:
        machine.w32(LIST_G, head if descs else 0)
        machine.call(ADDR, out2b, ecx=key_bits, edx=out1b, limit=5_000)
        if machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{ADDR:08x} did not return within the budget")
    finally:
        machine.w32(LIST_G, saved_head)

    got = (machine.r32(out1b), machine.r32(out2b))
    problems = []
    if got != want:
        problems.append(f"outputs ({got[0]:#x}, {got[1]:#x}) want ({want[0]:#x}, {want[1]:#x})")
    for i, (k, d4, a, b) in enumerate(descs):                    # node blocks must be untouched
        blob = bytes(machine.read(bases[i], NODE_STRIDE))
        if blob != machine_snapshot(k, d4, a, b, nxts[i]):
            problems.append(f"node {i} was modified")
    return problems


def machine_snapshot(k, d4, a, b, next):
    junk = struct.pack("<" + "I" * (NODE_STRIDE // 4), *(0xA5A50000 ^ i for i in range(NODE_STRIDE // 4)))
    node = bytearray(junk)
    node[0x4:0x8] = struct.pack("<I", d4 & 0xFFFFFFFF)
    node[0x8:0xC] = struct.pack("<I", k & 0xFFFFFFFF)
    node[0x14:0x18] = struct.pack("<I", a & 0xFFFFFFFF)
    node[0x18:0x1C] = struct.pack("<I", b & 0xFFFFFFFF)
    node[0x28:0x2C] = struct.pack("<I", 0)
    node[0x30:0x34] = struct.pack("<I", next & 0xFFFFFFFF)
    return bytes(node)


MUTATIONS = ("next_via_zero", "compare_field_4", "outputs_swapped", "no_zero_store")


def draw_cases(rng, count):
    keys_pool = (0, -1, 1, 0x7FFFFFFF, -0x80000000)
    cases = []
    for _ in range(count):
        n = rng.choice((0, 0, 1, 2, 3, 4))
        key = rng.choice(keys_pool + (rng.randrange(-5, 5),)) if n else rng.randrange(0, 3)
        descs = []
        match_at_head = rng.random() < 0.5
        for i in range(n):
            k = key if (i == 0 and match_at_head) or (descs and i > 0 and rng.random() < 0.2) \
                else rng.randrange(-3, 3)
            d4 = rng.choice((k, rng.randrange(-3, 3), rng.randrange(0x100)))  # decoy sometimes equals a key
            a = rng.choice((-1, 1, -2, 0x7FFFFFFF, -0x80000000, rng.randrange(0, 10)))
            b = rng.choice((-1, 1, 0x7FFFFFFF, a, a + rng.randrange(1, 5), rng.randrange(-4, 4)))
            descs.append((k, d4, a, b))
        cases.append((key & 0xFFFFFFFF, descs,
                      rng.randrange(0, 0x100000000), rng.randrange(0, 0x100000000)))
    return cases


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

    fixed = [
        (0x123, [], 0xBEEF, 0xFACE),                                # null head: both outputs zeroed
        (7, [(3, 3, 11, 22)], 0xDEAD, 0xBEEF),                      # single node, no match
        (7, [(9, 5, 1, 2), (7, 6, -5, 6)], 0x11, 0x22),             # match on the second node
        (3, [(3, 4, 4, 4), (8, 9, 9, 9)], 0x55, 0x66),              # match with a == b
        (-1, [(-1, 7, 0x7FFFFFFF, -0x80000000), (2, -1, 3, 4)], 0x99, 0xAA),
        (5, [(6, 5, 1, 2), (7, 7, 3, 4)], 0x77, 0x88),              # decoy +4 of node 0 equals the key
    ]
    cases = fixed + draw_cases(rng, args.count - len(fixed))

    for number, case in enumerate(cases):
        problems = run_case(machine, *case, None)
        if problems:
            raise SystemExit(f"case {number}: key={case[0]:#x} nodes={case[1]}: " + "; ".join(problems))
    print(f"ok: {len(cases)} cases of FUN_004790b0 (pet_list_key_pair)")

    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = None
            for number, case in enumerate(cases):
                problems = run_case(machine, *case, mutation)
                if problems:
                    caught = (number, problems[0])
                    break
            if caught is None:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: case {caught[0]} {caught[1]}")


if __name__ == "__main__":
    main()