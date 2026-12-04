# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0040f820 (node_detach) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python node_detach.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0040f820

FUN_0040f820 detaches a pointer-carrying node given in ECX, with no imports
and plain `RET`. With N the node {A = [N], B = [N+4]} as dwords:

* A == 0: nothing happens at all — the node keeps its fields and EAX returns
  untouched;
* otherwise it computes a target T — B read as an absolute pointer when its
  signed value is negative (T = ~B), else T = N + B - [A+4] — stores A at T,
  then writes B into the dword at A+4 and clears both node fields. The return
  value is A reloaded from the node, so it equals A whenever the null check
  passed.

Callers: seven small thunks in the Unwind code (0x6c9c73..0x6c9e65); five pass
a stack local directly and one passes it plus 4. The oracle lays node, target
struct and scratch out in one allocation, then draws field values from the real
buffer addresses so every store lands on a chosen slot: for a non-negative B it
solves the [A+4] value that makes T land exactly there, and for a negative B it
uses ~slot as the node's second field. Fixed cases pin overlaps with A+4 or the
node itself to hold down the operation order. `--mutation-check` plants one
defect at a time in the model.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x40F820

GUARD = 16            # guards around the layout, so stray writes are visible
OFF_NODE = GUARD      # node fields at +0 and +4
OFF_A = OFF_NODE + 8 + GUARD      # target struct whose +4 field feeds T
OFF_S = OFF_A + 8 + GUARD         # scratch region the store normally lands on
SIZE = OFF_S + 8 + GUARD

PAD = b"\xab"


def model(out, base, node_ptr, eax_in, mutation):
    """The expected (memory image, EAX) for FUN_0040f820; `out` is the whole
    allocation starting at buffer address `base`, pointers are absolute."""

    def read(addr):
        return struct.unpack("<I", out[addr - base:addr - base + 4])[0]

    def store(addr, value):
        idx = addr - base
        if 0 <= idx and idx + 4 <= len(out):
            out[idx:idx + 4] = struct.pack("<I", value & 0xFFFFFFFF)

    a_ptr = base + OFF_A
    eax_out = eax_in
    a = read(node_ptr)                                    # MOV ESI,[ECX]
    if a != 0:
        b_raw = read(node_ptr + 4)                        # MOV EDX,[ECX+4]
        h = read(a_ptr + 4)
        if b_raw >= 0x80000000:                           # TEST EDX; JGE on the sign bit
            t = (~b_raw) & 0xFFFFFFFF                     # T = ~B, an absolute address
        elif mutation == "delta_no_deduct":               # bug: forgets the [A+4] term
            t = (node_ptr + b_raw) & 0xFFFFFFFF
        else:
            t = (node_ptr + b_raw - h) & 0xFFFFFFFF       # T = N + B - [A+4]

        if mutation == "store_after_relink":              # bug: writes in the wrong order
            store(a_ptr + 4, b_raw)
            store(t, a)
        else:
            store(t, a)                                   # MOV [EDX],ESI at 0x40f839
            # The relink re-reads both fields (0x40f83b/0x40f83d), so a write to T
            # that lands on node[4] changes the value copied into A+4.
            b_final = read(node_ptr + 4)
            if mutation != "relink_skipped":              # bug: A+4 keeps its old value
                store(a_ptr + 4, b_final)                 # MOV [EAX+4],EDX at 0x40f840

        eax_out = a                                       # EAX reloaded from the node
        if mutation != "node_not_cleared":                # bug: fields survive detachment
            out[node_ptr - base:node_ptr - base + 8] = b"\x00" * 8
    elif mutation == "early_exit_clears_node":            # bug: the null path clears too
        out[node_ptr - base:node_ptr - base + 8] = b"\x00" * 8
    return bytes(out), eax_out & 0xFFFFFFFF


def make_world(base, kind, overlap, delta):
    """The allocation for one case; field values are drawn from `base` so that
    the computed target lands on the chosen slot."""
    world = bytearray(PAD * SIZE)
    node_ptr = base + OFF_NODE
    a_ptr = base + OFF_A

    if overlap == "scratch":
        t_ptr = base + OFF_S
    elif overlap == "a4":
        t_ptr = a_ptr + 4
    elif overlap == "node0":
        t_ptr = node_ptr
    else:                                             # overlap == "node4"
        t_ptr = node_ptr + 4

    if kind == "zero":                                 # the A == 0 early exit
        struct.pack_into("<I", world, OFF_NODE, 0)
        struct.pack_into("<I", world, OFF_NODE + 4, 0x12345678)
        return bytes(world)

    struct.pack_into("<I", world, OFF_NODE, a_ptr & 0xFFFFFFFF)
    if kind == "neg":
        # B is ~t_ptr as an unsigned value: negative when read signed (buffer
        # addresses stay below 2^31), and NOT of it reproduces t_ptr exactly.
        struct.pack_into("<I", world, OFF_NODE + 4, (~t_ptr) & 0xFFFFFFFF)
        return bytes(world)

    # kind == "pos": solve [A+4] so that N + delta - H hits t_ptr, keeping H
    # nonzero and delta_no_deduct away from the real target.
    d = delta
    while True:
        h = (node_ptr + d - t_ptr) & 0xFFFFFFFF
        if h != 0 and (node_ptr + d) & 0xFFFFFFFF != t_ptr:
            break
        d += 1
    struct.pack_into("<I", world, OFF_NODE + 4, d & 0xFFFFFFFF)
    struct.pack_into("<I", world, OFF_A + 4, h)
    return bytes(world)


def draw(rng):
    kind = rng.choice(["zero", "neg", "pos"])
    overlap = rng.choice(["scratch", "a4", "node0", "node4"]) if kind != "zero" else "scratch"
    delta = rng.randint(0, 64)
    eax_in = rng.randint(1, 0x7FFFFFFF)
    return kind, overlap, delta, eax_in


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
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rng = random.Random(args.seed)
    fixed = [("zero", "scratch", 0, 0x2A2A2A2A),
             ("neg", "scratch", 0, 0x1B1B1B1B),
             ("pos", "scratch", 5, 0x0C0C0C0C),
             ("pos", "a4", 3, 0x2D2D2D2D),
             ("neg", "node4", 0, 0x1E1E1E1E),
             ("pos", "node0", 0, 0x0F0F0F0F)]
    cases = fixed + [draw(rng) for _ in range(args.count - len(fixed))]

    def run_case(kind, overlap, delta, eax_in):
        buf = machine.alloc(SIZE)
        world = make_world(buf, kind, overlap, delta)
        machine.mu.mem_write(buf, world)
        node_ptr = buf + OFF_NODE
        eax = machine.call(ADDR, regs={"ECX": node_ptr, "EAX": eax_in}, limit=10_000)
        return world, buf, node_ptr, eax_in, eax, bytearray(machine.read(buf, SIZE))

    def check_one(case, mutation):
        kind, overlap, delta, eax_in = case
        world, buf, node_ptr, _, got, after = run_case(kind, overlap, delta, eax_in)
        want_img, want_ret = model(bytearray(world), buf, node_ptr, eax_in, mutation)
        problems = []
        if bytes(after) != want_img:
            index = next(i for i, (g, w) in enumerate(zip(bytes(after), want_img)) if g != w)
            problems.append(f"memory differs at index {index} "
                            f"(want={want_img[index]:#x}, got={bytes(after)[index]:#x})")
        if got != want_ret:
            problems.append(f"EAX={got & 0xFFFFFFFF:x} want={want_ret:x}")
        return problems

    for number, case in enumerate(cases):
        problems = check_one(case, None)
        if problems:
            raise SystemExit(f"case {number} {case}: " + "; ".join(problems))
    print(f"ok: {len(cases)} cases of FUN_0040f820 (node_detach)")

    if args.mutation_check:
        for mutation in ("store_after_relink", "node_not_cleared", "early_exit_clears_node",
                         "relink_skipped", "delta_no_deduct"):
            caught = None
            for number, case in enumerate(cases):
                problems = check_one(case, mutation)
                if problems:
                    caught = (number, case, problems[0])
                    break
            if caught is None:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            number, case, problem = caught
            print(f"caught {mutation}: case {number} {case} {problem}")


if __name__ == "__main__":
    main()