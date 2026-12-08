# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0064c160 (list_1c_clear_and_detach) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python list_1c_clear_and_detach.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0064c160

FUN_0064c160 takes one stack pointer (ret 4) and only caller FUN_0053b000
(unnamed, network.md). Disasm: it calls the already-traced FUN_00619f90 with
EDX = 0, which returns arg + 0x1c, then walks the linked list rooted there:
per node p (head field at +0x1c, next at +0xe0) it clears bit 13 of the dword
at +0xc4 (AND 0xffffdfff = ~0x2000), sets p+0xe0 to 0 and advances. When the
walk ends the head itself is set to 0 as well, so the list is detached.
The oracle builds synthetic chains in mapped memory and checks both ends of
the loop (empty list; long chain), the flag bit edge (bit 13 set vs clear)
and that fields outside the touched offsets stay untouched.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x64C160

MASK32 = 0xFFFFFFFF
UNIT_SIZE = 0xF0                  # cover +0x1c .. +0xe8 of the container block
NODE_SIZE = 0xE4 + 16             # next at +0xe0 is the last touched offset
GUARD_FILL = 0xC3


class CaseFailure(Exception):
    pass


def clear_flag_bit_13(value):
    """What [p+0xc4] &= 0xFFFFDFFF produces: bit 13 (0x2000) cleared."""
    return (value & MASK32) & ~0x2000 & MASK32


PAD = 32                               # interior padding so snapshot reads stay mapped


def alloc_unit(machine):
    block = machine.alloc(UNIT_SIZE + 2 * PAD)
    machine.mu.mem_write(block, bytes([GUARD_FILL]) * (UNIT_SIZE + 2 * PAD))
    return block + PAD


def alloc_node(machine, nxt, flag):
    base = machine.alloc(NODE_SIZE + 2 * PAD)
    machine.mu.mem_write(base, bytes([GUARD_FILL]) * (NODE_SIZE + 2 * PAD))
    base += PAD
    machine.w32(base + 0xE0, nxt & MASK32)
    machine.w32(base + 0xC4, flag & MASK32)
    return base


def build_chain(machine, flags):
    """Unit with a canary-filled +0x1c list of len(flags); returns (unit, nodes)."""
    unit = alloc_unit(machine)
    nodes = [alloc_node(machine, 0, f) for f in flags]   # built tail-first below
    for i, node in enumerate(nodes):                     # node i walks node i+1
        if i + 1 < len(nodes):
            machine.w32(node + 0xE0, nodes[i + 1] & MASK32)
    head = nodes[0] if nodes else 0
    machine.w32(unit + 0x1C, head)
    return unit, nodes


def check_chain(machine, flags):
    """Full path: build a list of len(flags) nodes, call, verify the model."""
    unit, nodes = build_chain(machine, flags)
    want_head = 0                                        # model before the call
    want_flags = [clear_flag_bit_13(f) for f in flags]

    machine.call(ADDR, unit)

    got_head = machine.r32(unit + 0x1C) & MASK32
    if got_head != (want_head & MASK32):
        raise CaseFailure(f"head is {got_head:#x}, model says {want_head:#x}")
    for node, want in zip(nodes, want_flags, strict=True):
        got_next = machine.r32(node + 0xE0) & MASK32
        got_flag = machine.r32(node + 0xC4) & MASK32
        if got_next != 0:
            raise CaseFailure(f"node {node:#x}: next is {got_next:#x}, detached says 0")
        if got_flag != want:
            raise CaseFailure(f"node {node:#x}: flag word {got_flag:#x}, model says {want:#x}")


def check_snapshot(machine, unit, nodes):
    """Bytes that must survive the call: everything outside head +0x1c of the
    container and outside +0xc4/+0xe0 of each node."""
    spans = [(unit, 0x1C, 4)]
    for node in nodes:
        spans += [(node, 0xC4, 4), (node, 0xE0, 4)]
    covered = set()
    for base, off, size in spans:
        for i in range(off, off + size):
            covered.add(base + i)
    start = min(b for b, _, _ in spans) - 32
    end = max(b + 0xF8 for b, _, _ in spans) + 32
    before = machine.read(start, end - start)
    return start, end, covered, before


def check_chain_full(machine, flags):
    """Full path plus the snapshot: build, snapshot memory, call, verify."""
    unit, nodes = build_chain(machine, flags)
    start, end, covered, before = check_snapshot(machine, unit, nodes)

    machine.call(ADDR, unit)

    after = machine.read(start, end - start)
    for i in range(len(before)):
        if start + i not in covered and before[i] != after[i]:
            raise CaseFailure(f"untouched byte at {start + i:#x} changed: {before[i]:#02x} -> {after[i]:#02x}")
    got_head = machine.r32(unit + 0x1C) & MASK32
    if got_head != 0:
        raise CaseFailure(f"head is {got_head:#x}, detach says 0")
    for node, f in zip(nodes, flags, strict=True):
        if machine.r32(node + 0xE0) & MASK32 != 0:
            raise CaseFailure(f"node {node:#x}: next not detached")
        want = clear_flag_bit_13(f)
        got = machine.r32(node + 0xC4) & MASK32
        if got != want:
            raise CaseFailure(f"node {node:#x}: flag word {got:#x}, model says {want:#x}")


def mutated_check(machine, name, flags):
    """One bent-expectation run; returns a description or None when the real code matches."""
    unit, nodes = build_chain(machine, flags)
    machine.call(ADDR, unit)
    got_head = machine.r32(unit + 0x1C) & MASK32
    if name == "wrong_bit_cleared":                       # bit 17 instead of bit 13
        want_flags = [(f & ~0x20000) & MASK32 for f in flags]
    elif name == "head_left_alone":                       # the head keeps its original value
        original = nodes[0] & MASK32 if nodes else 0
        return None if got_head == original else f"head {got_head:#x}, untouched model says {original:#x}"
    else:                                                 # flags_all_untouched
        want_flags = list(flags)
    for node, want in zip(nodes, want_flags, strict=True):
        got = machine.r32(node + 0xC4) & MASK32
        if got != want:
            return f"model expects {want:#x} at {node:#x}, real left/changed {got:#x}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=50)
    parser.add_argument("--seed", type=int, default=20261205)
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

    fixed_flag_sets = [
        [],                                             # empty list: loop never runs, head already 0
        [0x2000],                                       # single node, only bit 13 set -> becomes 0
        [0x2001, 0x08, 0x0],                            # mixed bits and clear
        [0xFFFFFFFF, 0x80000000],                      # high halves and all-ones flags
    ]
    for flags in fixed_flag_sets:
        check_chain_full(machine, flags)
    print("fixed scenarios ok")

    cases = list(range(len(fixed_flag_sets)))
    while len(cases) < args.count:
        length = rng.randrange(0, 16)
        flags = [rng.getrandbits(32) for _ in range(length)]
        if not flags or all(f & 0x2000 == 0 for f in flags):
            flags.append(rng.choice([0x2000, rng.getrandbits(32) | 0x2000]))   # force bit 13 sometimes
        check_chain_full(machine, flags)
        cases.append(len(cases))
    print("random scenarios ok")

    if args.mutation_check:
        for name in ("wrong_bit_cleared", "head_left_alone", "flags_all_untouched"):
            note = mutated_check(machine, name, [0x2001, 0x2000]) or mutated_check(machine, name, []) or mutated_check(machine, name, [0xFFFFFFFF, 0x80000000])
            if note:
                print(f"mutant {name}: caught — {note}")
            else:
                raise CaseFailure(f"mutant {name} was not caught")
        print("mutants ok")


if __name__ == "__main__":
    main()