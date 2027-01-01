# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0066b1f0 (warp_slot_room) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python warp_slot_room.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0066b1f0

FUN_0066b1f0 takes no stack words (a plain `ret`); the caller's struct rides
in EDI, as its only caller — the placement-search wrapper FUN_0066b2b0 at
0x66b350 — leaves it (drlg.md:1409: "a room with a warp slot whose Warp isn't
-1"). It reads rec = [EDI+0x10], the room-list head, and returns EAX 0 when
the list is empty. For every record on the chain (next at +0x24) whose flags
at +0x28 hit mask 0xff0, it walks bits 0x10..0x800 as slot indices 0..7 (the
`0x10 << slot` room flags of drlg.md). For each set bit it walks the override
list at [[EDI+0x1b4]+0x90] — nodes with a level id at +0, eight warp words at
+0x24 and a next link at +0x44 — matching node ids against [EDI+0x1d0]. A
node whose id is 0 is fatal: the message for id 0x1a2 comes from
FUN_00408090, goes with 0x6cc837 to the internal error FUN_00408A60 and the
process exits with -1 through FUN_00681E09. A matching node answers at
node+0x24; an exhausted list calls FUN_0061E470 (the level's own warp table
lives at its +0x68). The first slot word that is not -1 ends the run with EAX
= the record.

The oracle plants a context struct, a room chain, override nodes and a padded
fallback buffer in guest memory, hooks every helper as a scripted black box
and logs the fallback calls and the fatal triple. Each case diffs the ordered
log and EAX against an independent model; the zero-id node case stops the run
at the exit hook. `--mutation-check` plants one defect at a time in the
model; every mutant must be caught by a fixed case. No MPQs are read.
"""
import argparse
import hashlib
import os
import random
import struct
from dataclasses import dataclass, field
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EIP, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x66B1F0
STR_QUERY_F = 0x408090          # message text for an error id
FATAL_F = 0x408A60              # the internal error: never returns in game.exe
EXIT_F = 0x681E09               # exit(-1)
LEVEL_QUERY_F = 0x61E470        # answers the level whose +0x68 holds its warp table

M32 = 0xFFFFFFFF
TOP = emu.STACK + emu.STACK_SIZE - 0x1000   # machine.call places its words just below here
ERROR_ID = 0x1A2
FATAL_OBJECT = 0x6CC837
NODE_SIZE = 0x48                # id at +0, decoy at +4, warp words at +0x24..+0x43, next at +0x44
ROOM_SIZE = 0x30                # next at +0x24, flags at +0x28
SLOTS = 8                       # slots 0..7 are mask bits 0x10..0x800


class CaseFailure(Exception):
    pass


@dataclass
class Node:
    key: int                    # the node's level id; 0 is fatal on sight
    decoy: int                  # the word at +4, read only by a mutant
    slots: tuple                # eight warp words; -1 means unset


@dataclass
class Case:
    room_flags: tuple           # every record's flags word, in chain order
    ctx_key: int                # [EDI+0x1d0], the level id matched against node ids
    nodes: tuple                # Node records in list order; empty means no override list
    fallback_slots: tuple       # the eight words of the level's own warp table

    room_addrs: tuple = field(default_factory=tuple)   # filled in by prepare()


def simulate(case, mutation=None):
    """Expected (ordered log, stops early, EAX) from the case description alone."""
    log = []

    def key_of(node):
        return node.key if mutation != "the_match_key_uses_the_decoy" else node.decoy

    def slot_word(table, index):
        if table is None:
            if mutation == "the_fallback_offset_is_lost":
                return -1                          # the model reads the all-(-1) padding before +0x68
            return case.fallback_slots[index] if index < SLOTS else 0xCAFE
        return table[index] if index < SLOTS else 0xCAFE

    def passes(word):
        return (word != 0) if mutation == "the_slot_test_is_not_minus_one" else (word != -1)

    rooms = list(case.room_flags)
    if not rooms:
        return tuple(log), False, 0
    window = [(0x10 << i, i) for i in range(SLOTS)]
    if mutation == "the_bit_window_starts_at_zero":
        window = [(1 << i, i) for i in range(2 * SLOTS)]   # masks 1..0x800, counters 0..11
    if mutation == "the_last_bit_is_skipped":
        window = window[:SLOTS - 1]
    first_hit = None
    for room_index, flags in enumerate(rooms):
        if not flags & 0xFF0:
            continue
        for mask, index in window:
            if not flags & mask:
                continue
            table = None
            matched = False
            for node in case.nodes:
                if node.key == 0 and mutation != "the_zero_key_node_is_skipped":
                    log.append(("str_id", ERROR_ID))
                    log.append(("fatal", FATAL_OBJECT, 0xF00D))   # whatever STR_QUERY returns
                    log.append(("exit", -1))
                    return tuple(log), True, 0            # the run stops at the exit hook
                if key_of(node) == case.ctx_key:
                    table = node.slots
                    matched = True
                    break
            if not matched:
                log.append(("level",))                   # FUN_0061E470 answers the fallback level
            word = slot_word(table, index)
            if passes(word):
                first_hit = case.room_addrs[room_index]
                if mutation != "the_hit_continues_the_scan":
                    return tuple(log), False, first_hit
        if mutation == "the_chain_link_is_ignored":
            break                                       # the +0x24 walk never happens again
    return tuple(log), False, 0 if first_hit is None else first_hit


class Rig:
    """Hooks every helper and scripts what it answers."""

    def __init__(self, machine):
        self.machine = machine
        self.log = []
        self.stopped = False
        self.fallback_base = 0
        machine.hook(STR_QUERY_F, self.str_query, 0)
        machine.hook(FATAL_F, self.fatal, 0)
        machine.hook(EXIT_F, self.exit_process, 0)
        machine.hook(LEVEL_QUERY_F, self.level_query, 0)    # no words pushed; the guest adds 0x68

    def str_query(self, e):
        self.log.append(("str_id", e.arg(0)))
        return 0xF00D                                     # the fatal hook logs this pointer back

    def fatal(self, e):
        self.log.append(("fatal", e.arg(0), e.arg(1)))
        return 0

    def exit_process(self, e):
        self.stopped = True
        self.log.append(("exit", struct.unpack("<i", struct.pack("<I", e.arg(0)))[0]))
        e.mu.emu_stop()
        return 0

    def level_query(self, e):
        self.log.append(("level",))
        return self.fallback_base & M32


def prepare(machine, case):
    """Plant the fallback buffer, nodes, rooms, container and context; fill in pointers."""
    fallback = bytearray(b"\xff" * (0x68 + 4 * SLOTS))   # the padding before +0x68 answers -1
    for index, word in enumerate(case.fallback_slots):
        struct.pack_into("<I", fallback, 0x68 + 4 * index, word & M32)
    case.fallback_base = machine.put(fallback)           # the hook answers this

    node_addrs = []
    for node in case.nodes:
        blob = bytearray(NODE_SIZE)
        struct.pack_into("<I", blob, 0x00, node.key & M32)
        struct.pack_into("<I", blob, 0x04, node.decoy & M32)
        for slot, word in enumerate(node.slots):
            struct.pack_into("<I", blob, 0x24 + 4 * slot, word & M32)
        node_addrs.append(machine.put(blob))
    for index in range(len(node_addrs) - 1):             # link the chain once every address is known
        machine.w32(node_addrs[index] + 0x44, node_addrs[index + 1])

    room_addrs = []
    for flags in case.room_flags:
        blob = bytearray(ROOM_SIZE)
        struct.pack_into("<I", blob, 0x28, flags & M32)
        room_addrs.append(machine.put(blob))
    case.room_addrs = tuple(room_addrs)
    for index in range(len(room_addrs) - 1):
        machine.w32(room_addrs[index] + 0x24, room_addrs[index + 1])

    container = bytearray(0x94)
    struct.pack_into("<I", container, 0x90, node_addrs[0] if node_addrs else 0)
    container_addr = machine.put(container)

    ctx = bytearray(0x200)
    struct.pack_into("<I", ctx, 0x10, room_addrs[0] if room_addrs else 0)
    struct.pack_into("<I", ctx, 0x1B4, container_addr)
    struct.pack_into("<I", ctx, 0x1D0, case.ctx_key & M32)
    case.ctx = machine.put(ctx)
    return case


def run_case(machine, rig, case, mutation=None):
    want_log, stops_early, want_eax = simulate(case, mutation)

    rig.log.clear()
    rig.stopped = False
    rig.fallback_base = case.fallback_base & M32

    machine.call(ADDR, limit=100_000, regs={"edi": case.ctx})

    if rig.log != list(want_log):
        raise CaseFailure(f"log differs:\n  got  {rig.log}\n  want {want_log}")
    if stops_early:
        if not rig.stopped:
            raise CaseFailure("the run did not stop at the exit hook")
        return
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure("the function did not return")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != TOP:                                       # no stack words: a plain ret leaves them all
        raise CaseFailure(f"stack after return: ESP = {esp:#x}, want {TOP:#x}")
    eax = machine.mu.reg_read(UC_X86_REG_EAX) & M32
    if eax != want_eax:
        raise CaseFailure(f"EAX differs: got {eax:#x}, want {want_eax:#x}")


MUTATIONS = [
    "the_chain_link_is_ignored",
    "the_bit_window_starts_at_zero",
    "the_last_bit_is_skipped",
    "the_slot_test_is_not_minus_one",
    "the_fallback_offset_is_lost",
    "the_match_key_uses_the_decoy",
    "the_hit_continues_the_scan",
    "the_zero_key_node_is_skipped",
]


def fixed_cases():
    return [
        # The room list is empty: EAX 0 straight away, no call at all.
        Case((), 7, (), tuple(-1 for _ in range(SLOTS))),
        # The first record's slot 0 hits through the fallback: one call, EAX = that room.
        Case((0x10,), 7, (), tuple(0x50 + i for i in range(SLOTS))),
        # Two records share one fallback table: the first flags but misses at slots 0 and 7,
        # the second hits at slot 3 — the chain link must be walked.
        Case((0x810, 0x80), 7, (), (-1, -1, -1, 0x57, -1, -1, -1, -1)),
        # An override node matches and its slot 1 is -1: no fallback call, no hit.
        Case((0x20,), 5, (Node(5, 9, (-1, -1, 0x21) + (-1,) * 5),), tuple(-1 for _ in range(SLOTS))),
        # The room flags only slot 7: the last bit of the window still counts.
        Case((0x800,), 7, (), (0x33,) + (-1,) * 7),
        # A zero word is a hit; -1 is not. The override table carries both.
        Case((0x10,), 5, (Node(5, 9, (0x77,) + (-1,) * 7),), tuple(-1 for _ in range(SLOTS))),
        # A node with id 0 ends the run at exit(-1) before any match.
        Case((0x10,), 5, (Node(0, 9, tuple(-1 for _ in range(SLOTS))), Node(5, 9, (0x21,) + (-1,) * 7)), ()),
        # Slot 4 carries the answer while slot 0 is -1: only the 0x10-based window finds it.
        Case((0x10,), 7, (), (-1, -1, -1, -1, 0x69, -1, -1, -1)),
        # Both set bits would hit; the run ends at the first one with a single call.
        Case((0x810,), 7, (), tuple(0x50 + i for i in range(SLOTS))),
    ]


def random_case(rng):
    nodes = tuple(
        Node(
            rng.choice([rng.randrange(1, 40), 0]),
            rng.randrange(0, 40),
            tuple(rng.choice([-1, 0, rng.randrange(1, M32)]) for _ in range(SLOTS)),
        )
        for _ in range(rng.randrange(0, 3))
    )
    return Case(
        tuple(rng.randrange(0, 0x1000) & ~rng.choice([0xF, 0xF0F]) for _ in range(rng.randrange(0, 4))),
        rng.randrange(1, 40),
        nodes,
        tuple(rng.choice([-1, 0, rng.randrange(1, M32)]) for _ in range(SLOTS)),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261227)
    parser.add_argument("--count", type=int, default=300)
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
    rig = Rig(machine)

    specs = [prepare(machine, case) for case in fixed_cases()]
    rng = random.Random(args.seed)
    for _ in range(max(0, args.count - len(specs))):
        specs.append(prepare(machine, random_case(rng)))

    failures = 0
    for index, case in enumerate(specs):
        try:
            run_case(machine, rig, case)
        except (CaseFailure, RuntimeError) as error:
            failures += 1
            print(f"case {index} nodes={len(case.nodes)} rooms={len(case.room_flags)}: FAIL: {error}")
    if failures:
        raise SystemExit(f"{failures} of {len(specs)} cases failed")
    print(f"ok: {len(specs)} cases for FUN_66B1F0 (warp_slot_room)")

    if args.mutation_check:
        fixed_count = len(fixed_cases())
        uncaught = []
        for mutation in MUTATIONS:
            caught_at = None
            for index, case in enumerate(specs):
                try:
                    run_case(machine, rig, case, mutation=mutation)
                except (CaseFailure, RuntimeError):
                    caught_at = index
                    break
            if caught_at is None:
                uncaught.append(mutation)
                print(f"mutant {mutation}: NOT CAUGHT")
            elif caught_at >= fixed_count:
                uncaught.append(mutation)
                print(f"mutant {mutation}: only caught at case {caught_at}, not by a fixed case")
            else:
                print(f"caught {mutation} at case {caught_at}")
        if uncaught:
            raise SystemExit(f"uncaught mutants: {uncaught}")
        print(f"ok: {len(MUTATIONS)} mutations caught")


if __name__ == "__main__":
    main()