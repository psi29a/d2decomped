#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00479120: the pet-list lookup by id, verified on local game.exe 1.14d.

Run: uv run python pet_list_find_by_id.py [--exe /path/to/game.exe] [--mutation-check]

# gaps-runs: 00479120

The reading (capstone over the raw bytes, re-run 2026-12-25) of
0x479120..0x47913e, fastcall ECX the id: it takes the pet-list head from
DAT_007bb5bc; a null head returns 0. Otherwise (an `lea esp,[esp]` alignment
nop at 0x479129 apart) it walks the chain comparing each node's +8 with ECX,
following the +0x30 link, and on a match returns that node's +0 word; a miss
returns 0. The walk never writes. The sibling FUN_00479180 (pet_type_of,
names.tsv) walks the same list and returns the node's +4 instead; net-packets.md
groups the three lookups ("walk of the pet list 0x7bb5bc for one id, owner or
type"). Three call sites (game-calls.tsv): FUN_0048b290, FUN_00493240 and
FUN_004934d0 (hireable_item_eligible). On the d2d side replaced.tsv keeps the
pets in NetGame::pets and View::pets with std::ranges::find — nothing to port —
so this oracle pins game.exe's own walk for that replacement to answer to.
The function is unnamed in names.tsv, so this doc names it `pet_list_find_by_id`
for what it does. Checks game.exe only; mutants are planted in the model.

Re-check with:

    cd tools/emu && .venv/bin/python pet_list_find_by_id.py \
        --exe /path/to/game.exe --mutation-check
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

CLAIMS = (
    "payload_from_second_word",
    "payload_is_the_id",
    "only_the_head_checked",
    "search_starts_at_second_node",
    "last_duplicate_wins",
    "miss_returns_minus_one",
    "link_offset_wrong",
)

FUNC = 0x479120
NAME = "pet_list_find_by_id"
LIST_HEAD = 0x7BB5BC                               # DAT_007bb5bc, the pet-list head
NODE_SIZE = 0x34                                   # the +0x30 link is the last word it reads
CALL_LIMIT = 200000


class CaseFailure(Exception):
    pass


class Node:
    """One planted node; links are indices into the case's list, -1 for null."""

    def __init__(self, nid, payload, type_word, nxt, alt):
        self.nid = nid & 0xFFFFFFFF
        self.payload = payload & 0xFFFFFFFF
        self.type_word = type_word & 0xFFFFFFFF
        self.nxt = nxt
        self.alt = alt


def simulate(case, claim=None):
    """What the walk returns for this list and id; every node's five words are known."""
    nodes = case.nodes

    def follows(index):
        return nodes[index].alt if claim == "link_offset_wrong" else nodes[index].nxt

    if claim == "only_the_head_checked":
        return nodes[0].payload if nodes and nodes[0].nid == case.nid else 0
    start = 1 if claim == "search_starts_at_second_node" else 0
    hits = []
    index = start
    steps = 0
    while 0 <= index < len(nodes) and steps < 64:
        steps += 1
        node = nodes[index]
        if node.nid == case.nid:
            hits.append(index)
            if claim != "last_duplicate_wins":
                break
        index = follows(index)
    if not hits:
        return 0xFFFFFFFF if claim == "miss_returns_minus_one" else 0
    node = nodes[hits[-1] if claim == "last_duplicate_wins" else hits[0]]
    if claim == "payload_from_second_word":
        return node.type_word
    if claim == "payload_is_the_id":
        return node.nid
    return node.payload


def entry_stack():
    """The ESP machine.call starts FUN_00479120 at (before its return word)."""
    return emu.STACK + emu.STACK_SIZE - 0x1000


class World:
    """The rig: plant the list at DAT_007bb5bc; nothing is hooked, the walk calls nobody."""

    def __init__(self, machine):
        self.machine = machine
        self.case = None
        self.addresses = []

    def reset(self, case):
        machine = self.machine
        self.case = case
        self.addresses = [machine.alloc(NODE_SIZE) for _ in case.nodes]
        # two passes: a node's links point at nodes allocated after it
        for node, address in zip(case.nodes, self.addresses, strict=True):
            machine.w32(address + 0x00, node.payload)
            machine.w32(address + 0x04, node.type_word)
            machine.w32(address + 0x08, node.nid)
            machine.w32(address + 0x2C, self.address_of(node.alt))
            machine.w32(address + 0x30, self.address_of(node.nxt))
        machine.w32(LIST_HEAD, self.address_of(0 if case.nodes else -1))

    def address_of(self, index):
        return self.addresses[index] if 0 <= index < len(self.addresses) else 0

    def snapshot(self):
        """Every planted word plus the head, to prove the walk writes nothing."""
        machine = self.machine
        words = [machine.r32(LIST_HEAD)]
        for address in self.addresses:
            for offset in (0x00, 0x04, 0x08, 0x2C, 0x30):
                words.append(machine.r32(address + offset))
        return tuple(words)


def verify(machine, world, case, claim=None):
    """One real walk against the model, or against a bent model when claimed."""
    world.reset(case)
    before = world.snapshot()
    want = simulate(case, claim)
    diffs = []
    answer = machine.call(FUNC, ecx=case.nid, limit=CALL_LIMIT)
    mu = machine.mu
    if answer != want & 0xFFFFFFFF:
        diffs.append(f"EAX left at {answer:#x}, the model wants {want & 0xFFFFFFFF:#x}")
    after = world.snapshot()
    if before != after:
        changed = [i for i, (a, b) in enumerate(zip(before, after)) if a != b]
        diffs.append(f"the walk wrote: words at indices {changed}")
    left = mu.reg_read(UC_X86_REG_ESP)
    if left != entry_stack():
        diffs.append(f"ESP left at {left:#x}, the model wants {entry_stack():#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {mu.reg_read(UC_X86_REG_EIP):#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def make_case(rng, shape=None):
    """One case per shape; the shapes are the list states worth pinning."""
    if shape is None:
        shape = rng.choice(("empty", "match_later", "no_match", "duplicates"))

    def word():
        return rng.randrange(1, 0x7FFF_FFFE)

    if shape == "empty":
        case = Case(rng.randrange(0, 0x7FFF_FFFE), [])
        return case
    nid = word()
    if shape == "match_later":                       # the id sits past the head
        depth = rng.randrange(1, 5)
        nodes = [Node(word(), word(), word(), i + 1 if i + 1 < depth else -1,
                      rng.choice((-1, 0))) for i in range(depth)]
        nodes[depth - 1] = Node(nid, word(), word(), -1, rng.choice((-1, 0)))
        case = Case(nid, nodes)
    elif shape == "no_match":                        # nothing matches: 0 out
        depth = rng.randrange(2, 6)
        nodes = [Node(word(), word(), word(), i + 1 if i + 1 < depth else -1,
                      rng.choice((-1, 0))) for i in range(depth)]
        case = Case(word(), nodes)
    else:                                            # duplicates: the first one wins
        second = word()
        nodes = [Node(nid, word(), word(), 1, rng.choice((-1, 0))),
                 Node(nid, second, word(), -1, rng.choice((-1, 0)))]
        case = Case(nid, nodes)
    return case


class Case:
    """One walk: the id and the planted list."""

    def __init__(self, nid, nodes):
        self.nid = nid & 0xFFFFFFFF
        self.nodes = nodes


def fixed_cases():
    """The cases that pin each part of the reading, including every mutant's witness."""
    rng = random.Random(20261225)
    distinct = [Node(7, 0x11111111, 0x22222222, -1, 0),
                Node(8, 0x33333333, 0x44444444, 2, 0),
                Node(9, 0x55555555, 0x66666666, -1, 0)]
    dup = [Node(7, 0xAAAAAAAB, 0xCCCCCCCD, 1, -1),
           Node(7, 0xEEEEEEEE, 0x12345678, -1, 0)]
    misdirected = [Node(7, 0x11111111, 0x22222222, 1, -1),         # real link -> node 1, alt a dead end
                   Node(9, 0x55555555, 0x66666666, -1, -1)]        # the node the real link reaches
    return [
        make_case(rng, "empty"),                          # a null head returns 0
        Case(7, distinct),                               # the match on the third node
        Case(8, distinct),                               # the middle node matches
        Case(0x1234567F, distinct),                      # nothing in that list matches
        Case(7, dup),                                    # two nodes share the id
        Case(9, misdirected),                            # +0x2c differs from the real link
    ]


def random_cases(rng, count):
    return [make_case(rng) for _ in range(count)]


def describe(case):
    """One line naming the case, for a failure message."""
    return f"{len(case.nodes)} nodes, id {case.nid:#x}"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261225)
    parser.add_argument("--count", type=int, default=40)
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
    world = World(machine)
    cases = fixed_cases()
    cases += random_cases(random.Random(args.seed), max(0, args.count - len(cases)))
    for index, case in enumerate(cases):
        try:
            verify(machine, world, case)
        except (CaseFailure, RuntimeError) as exc:
            raise SystemExit(f"case {index} failed: {describe(case)}: {exc}") from exc
        if args.count <= 20:
            print(f"case {index} ok")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} {NAME}")
    if args.mutation_check:
        for claim in CLAIMS:
            caught = None
            for index, case in enumerate(cases):
                try:
                    verify(machine, world, case, claim)
                except (CaseFailure, RuntimeError) as exc:
                    caught = f"case {index}: {exc}"
                    break
            if caught is None:
                raise SystemExit(f"UNCATCHED FUN_{FUNC:08x}.{claim}")
            print(f"caught FUN_{FUNC:08x}.{claim} — {caught}"[:190])
        print("mutants ok")


if __name__ == "__main__":
    main()