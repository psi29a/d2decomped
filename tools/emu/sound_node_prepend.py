# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's sound-node prepend, FUN_00516950.

    cd tools/emu
    (ulimit -v 8000000; timeout 300 .venv/bin/python -u sound_node_prepend.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 00516950

FUN_00516950 (`sound_node_prepend`) is fastcall: ECX a list head slot, EDX the node
data. It allocates 8 bytes through the debug allocator FUN_0040b380 (collision.md:4224:
ECX the size, EDX the file, the line, 0), puts the data at +0 and the old head at +4 of
the new node, then stores the new node in the head slot. collision.md:2567 reads the
list at unit +0x78 as "a linked list, next pointer at node +4, data at node +0", and
structs.tsv:343 names that slot `sound_nodes`.

The allocator is hooked so the node comes from the oracle and its arguments are
recorded: the size, the file string, the line number and the node's two words are all
checked.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x516950
ALLOC = 0x40B380
FILE = 0x6DEB68                 # ".\Src\D2SoundUtil.cpp" (DumpBytes, 2026-12-14)
LINE = 0xD5
SIZE = 8
BLOCK = 0x20


class CaseFailure(Exception):
    pass


class Case:
    """One list: the head slot's current value and the data being pushed."""

    def __init__(self, rng, old=0):
        self.old = old
        self.item = rng.randrange(1, 0x7FFFFFFF)


class Allocator:
    """Stands in for FUN_0040b380: records the arguments, hands back a block."""

    def __init__(self, machine):
        self.calls = []
        self.node = None
        machine.hook(ALLOC, self.run, 2)

    def run(self, machine):
        self.calls.append((machine.mu.reg_read(UC_X86_REG_ECX),
                           machine.mu.reg_read(UC_X86_REG_EDX),
                           machine.arg(0), machine.arg(1)))
        self.node = machine.alloc(SIZE)
        return self.node


class Scene:
    def __init__(self, machine, case):
        self.machine = machine
        self.head = machine.alloc(8)
        self.old_node = machine.alloc(BLOCK)
        machine.mu.mem_write(self.old_node, bytes([0xC3]) * BLOCK)
        machine.w32(self.head, case.old)

    def image(self):
        return self.machine.read(self.old_node, BLOCK)


def model(case, node, claim=None):
    """The allocator arguments, the node's two words, the head slot and the old node."""
    size = 12 if claim == "size_wrong" else SIZE
    text = 0x6DEB80 if claim == "file_wrong" else FILE
    line = LINE + 1 if claim == "line_wrong" else LINE
    words = (case.old, case.item) if claim == "fields_swapped" else (case.item, case.old)
    if claim == "old_head_dropped":
        words = (case.item, 0)
    head = node
    if claim == "head_not_updated":
        head = case.old
    kept = None
    if claim == "appended":                      # the node would go behind the old head
        words = (case.item, 0)
        head = case.old
        kept = node
    return (size, text, line), words, head, kept


def describe(case):
    return f"head {case.old:#x} item {case.item:#x}"


def verify(machine, alloc, scene, case, claim=None):
    """One real call against the model, or against a bent model when a claim is given."""
    alloc.calls.clear()
    before = scene.image()
    machine.call(ADDR, ecx=scene.head, edx=case.item)
    if len(alloc.calls) != 1:
        raise CaseFailure(f"{describe(case)}: the allocator ran {len(alloc.calls)} times")
    node = alloc.node
    if node is None:
        raise CaseFailure(f"{describe(case)}: the allocator was not called")
    args, words, head, kept = model(case, node, claim)
    got = alloc.calls[0]
    if got != args + (0,):
        raise CaseFailure(f"{describe(case)}: the allocator saw {[hex(v) for v in got]}, "
                          f"model wants {[hex(v) for v in args + (0,)]}")
    if machine.r32(scene.head) != head:
        raise CaseFailure(f"{describe(case)}: the head slot is {machine.r32(scene.head):#x}, "
                          f"model wants {head:#x}")
    for offset, want in enumerate(words):
        if machine.r32(node + offset * 4) != want:
            raise CaseFailure(f"{describe(case)}: node +{offset * 4:#x} is "
                              f"{machine.r32(node + offset * 4):#x}, model wants {want:#x}")
    if kept is None:
        if machine.read(scene.old_node, BLOCK) != before:
            raise CaseFailure(f"{describe(case)}: the old node moved")
    elif machine.r32(scene.old_node + 4) != kept:
        raise CaseFailure(f"{describe(case)}: the old node's +4 is "
                          f"{machine.r32(scene.old_node + 4):#x}, model wants {kept:#x}")
    return node


CLAIMS = (
    "size_wrong",
    "file_wrong",
    "line_wrong",
    "fields_swapped",
    "old_head_dropped",
    "head_not_updated",
    "appended",
)


def main():
    parser = argparse.ArgumentParser(description="the sound node prepend")
    parser.add_argument("--exe", default="../../../deps/bin/game.exe")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261214)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    exe = Path(args.exe)
    if not exe.exists():
        raise SystemExit(f"no {exe}")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe ({digest})")

    machine = emu.Emu(str(exe))
    alloc = Allocator(machine)
    rng = random.Random(args.seed)

    made = 0
    while made < args.count:
        old = 0 if made % 3 == 0 else machine.alloc(BLOCK)
        if old:
            machine.mu.mem_write(old, bytes([0xC3]) * BLOCK)
        case = Case(rng, old)
        scene = Scene(machine, case)
        alloc.node = None
        try:
            verify(machine, alloc, scene, case)
        except CaseFailure as err:
            raise SystemExit(f"case failed (seed {args.seed + made}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_00516950 sound_node_prepend")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = False
            note = ""
            for probe in range(20):
                old = 0 if probe % 3 == 0 else machine.alloc(BLOCK)
                if old:
                    machine.mu.mem_write(old, bytes([0xC3]) * BLOCK)
                case = Case(random.Random(args.seed + probe), old)
                scene = Scene(machine, case)
                alloc.node = None
                try:
                    verify(machine, alloc, scene, case, claim)
                except CaseFailure as err:
                    caught = True
                    note = str(err)
                    break
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_00516950.{claim} — {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()