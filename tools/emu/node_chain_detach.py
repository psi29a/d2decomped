# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0040fd00 (node_chain_detach) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python node_chain_detach.py --exe /path/to/game.exe --mutation-check
    (the byte-identical twin at 0x45bd00 runs with --addr 0x45bd00)

# gaps-runs: 0040fd00 0045bd00

FUN_0040fd00 drains the pointer at [ECX+8], detaching each node it finds with
the link encoding of FUN_0040f820, plain `RET`. The loop reloads [ECX+8] every
iteration — nothing advances it except the detach stores themselves: while the
value is a positive pointer to a node whose first field is non-null, it stores
a at ~b (negative b) or at P + b - [a+4], copies the fields re-read from the
node into [a+4] and clears the node's eight bytes. An entry with a null field
would loop without writing, so no such case is built: every chain instead aims
its stores at the pointer slot itself.  The "self" shape is one node at C+4,
whose second field IS the pointer slot: the clear zeroes it, the signed loop
test exits and EAX comes back 0.  The "hop" shape puts a node P1 first whose
negative b has ~b = &C+8: the store writes the C+4 node into [C+8], then the
relink copies [P1+4] (that negative b) into [C+8], so the next signed test exits
before the C+4 node is processed and EAX comes back holding that negative
value.  The "empty" shape (head 0) exits at once with EAX 0. The twin FUN_0045bd00 has identical bytes apart
from addresses; only caller is the Unwind thunk FUN_0040fd90 at 0x40fdc0.

The oracle lays the header, a mid-chain node and a relink target out in one
allocation and requires the whole memory image plus EAX to match the model.
`--mutation-check` plants one defect at a time; a defective model that would
spin forever diverges through a step cap instead of hanging.
"""
import argparse
import hashlib
import os
import struct
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x40FD00
STEP_CAP = 64           # clean chains are two iterations at most; overrunning means divergence

GUARD = 16               # guards around the layout, so stray writes are visible
OFF_C = GUARD            # header struct: only its +8 field drives the loop
OFF_N = OFF_C + 16 + GUARD       # mid-chain node (shape "hop")
SIZE = OFF_N + 8 + 2 * GUARD     # one mid-node region plus guards on both sides

PAD = b"\xab"


def model(out, base, c_ptr, mutation):
    """The expected (memory image, EAX) for FUN_0040fd00; pointers are absolute.
    A planted defect that would spin returns the runaway marker instead, which
    the clean machine never produces."""

    steps = 0
    while True:
        steps += 1
        if steps > STEP_CAP:
            return b"runaway", 0xDEADBEEF          # a divergent model, never the clean one
        p = read_u32(out, base, c_ptr + 8)         # MOV EAX,[ECX+8]; TEST; JLE on SF or ZF
        if (p == 0 or p >= 0x80000000) or (mutation == "sign_test_inverted" and p != 0):
            break                                   # JLE exit: EAX comes back holding the value
        a = read_u32(out, base, p)                 # MOV EDI,[EAX]
        if a == 0:
            continue                                # null field: JZ straight back, no writes
        b_raw = read_u32(out, base, p + 4)         # MOV ESI,[EAX+4]; signed test below
        if b_raw >= 0x80000000 and mutation != "negative_delta_offset_idiom":
            t = (~b_raw) & 0xFFFFFFFF               # T = ~b for a negative field
        else:                                       # bug-free offset solve, or the planted bug
            h = read_u32(out, base, a + 4)
            if b_raw >= 0x80000000 and mutation == "negative_delta_offset_idiom":
                t = (p + signed(b_raw) - h) & 0xFFFFFFFF
            else:
                t = (p + b_raw - h) & 0xFFFFFFFF
        if not store_u32(out, base, t, a):          # MOV [ESI],EDI at 0x40fd21
            return b"runaway", 0xDEADBEEF           # the store left the allocation: divergence
        if mutation != "relink_skipped":            # bug: no copy into [a+4]
            store_u32(out, base, a + 4, read_u32(out, base, p + 4))   # MOV [EDX+4],ESI at 0x40fd28
        if mutation != "clear_skipped":             # bug: the node fields survive
            out[p - base:p - base + 8] = b"\x00" * 8   # MOV [EAX],0 / [EAX+4],0 at 0x40fd2b..31
    return bytes(out), p & 0xFFFFFFFF


def read_u32(world, base, addr):
    return int.from_bytes(world[addr - base:addr - base + 4], "little")


def store_u32(world, base, addr, value):
    idx = addr - base
    if 0 <= idx and idx + 4 <= len(world):
        world[idx:idx + 4] = (value & 0xFFFFFFFF).to_bytes(4, "little")
        return True
    return False


def signed(value):
    return value - 0x100000000 if value >= 0x80000000 else value


SHAPES = ("empty", "self", "hop")


def build_case(base, shape):
    """A header struct whose only driven field is [C+8]. The node used sits at
    C+4, so its second field IS the pointer slot: whatever the loop relinks or
    clears there changes the head, which is what makes every chain finite.

    A node with a null first field would loop forever without any store (JZ at
    0x40fd0d straight back to 0x40fd02), so no such case is ever built; each
    shape instead aims its computed stores at known slots by solving the field
    values from the real buffer address."""
    world = bytearray(PAD * SIZE)
    c_ptr = base + OFF_C
    self_node = c_ptr + 4                           # fields at C+4 (a) and C+8 (the slot!)

    # The node at C+4: its first field is a = itself, so the offset idiom reads
    # h = [a+4] = [C+8] = p, and t = p + b - p = b lands on the slot for any b.
    struct.pack_into("<I", world, OFF_C + 4, self_node & 0xFFFFFFFF)           # a of the C+4 node

    if shape == "empty":                            # head null: JLE exit at the first pass
        return bytes(world)
    if shape == "self":                             # head points straight at the C+4 node
        struct.pack_into("<I", world, OFF_C + 8, self_node & 0xFFFFFFFF)       # head -> itself
        return bytes(world)

    # shape == "hop": one mid-chain node whose negative field aims ~b at the slot.
    struct.pack_into("<I", world, OFF_C + 8, (base + OFF_N) & 0xFFFFFFFF)      # head -> P1
    struct.pack_into("<I", world, OFF_N, self_node & 0xFFFFFFFF)               # P1.a = C+4 node
    struct.pack_into("<I", world, OFF_N + 4, (~(c_ptr + 8)) & 0xFFFFFFFF)      # P1.b: ~b = &C+8
    return bytes(world)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--mutation-check", action="store_true")
    parser.add_argument("--addr", type=lambda s: int(s, 16), default=ADDR,
                        help="the twin at the same body can be verified by address")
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
    cases = [SHAPES[i % len(SHAPES)] for i in range(args.count)]

    def check_one(shape, mutation):
        buf = machine.alloc(SIZE)
        world = build_case(buf, shape)
        machine.mu.mem_write(buf, world)
        c_ptr = buf + OFF_C
        got = machine.call(args.addr, regs={"ECX": c_ptr}, limit=10_000)
        want_img, want_ret = model(bytearray(world), buf, c_ptr, mutation)
        after = bytes(machine.read(buf, SIZE))
        problems = []
        if after != want_img:
            index = next(i for i, (g, w) in enumerate(zip(after, want_img)) if g != w)
            problems.append(f"memory differs at index {index} "
                            f"(want={want_img[index]:#x}, got={after[index]:#x})")
        if got != want_ret:
            problems.append(f"EAX={got & 0xFFFFFFFF:x} want={want_ret:x}")
        return problems

    for number, shape in enumerate(cases):
        problems = check_one(shape, None)
        if problems:
            raise SystemExit(f"case {number} shape={shape}: " + "; ".join(problems))
    print(f"ok: {len(cases)} cases at {args.addr:#x} (node_chain_detach)")

    if args.mutation_check:
        for mutation in ("sign_test_inverted", "relink_skipped", "clear_skipped",
                         "negative_delta_offset_idiom"):
            caught = None
            for number, shape in enumerate(cases):
                problems = check_one(shape, mutation)
                if problems:
                    caught = (number, shape, problems[0])
                    break
            if caught is None:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            number, shape, problem = caught
            print(f"caught {mutation}: case {number} shape={shape} {problem}")


if __name__ == "__main__":
    main()