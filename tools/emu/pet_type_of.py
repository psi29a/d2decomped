# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's pet-list lookup FUN_00479180 (pet_type_of) against a
model written from its disassembly.

Run: cd tools/emu && ./.venv/bin/python pet_type_of.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00479180

    00479180  MOV EAX,[0x007bb5bc]        ; the client's pet list (net-packets.md:222)
    00479185  TEST EAX,EAX
    00479187  JZ 0x0047919c               ; a null head answers 0 without reading
    00479190  CMP dword ptr [EAX + 0x8],ECX      ; the node's id against thiscall's ECX
    00479193  JZ 0x0047919f
    00479195  MOV EAX,dword ptr [EAX + 0x30]     ; the next node
    00479198  TEST EAX,EAX
    0047919a  JNZ 0x00479190
    0047919c  XOR EAX,EAX
    0047919e  RET
    0047919f  MOV EAX,dword ptr [EAX + 0x4]      ; that node's PetType row
    004791a2  RET

(`Disasm 00479180..004791B0`, 35 bytes; the `LEA ESP,[ESP]` at 0x479189 is three
padding bytes and this function writes nothing but EAX.) The node layout is
net-packets.md:222's: +0 class, +4 the PetType row, +8 the id, +0xc the owner,
+0x30 the next pointer. game-frontier.md:65 names it `pet_type_of` and gives the
monster colour `FUN_00466360` and `FUN_004c5fa0` as callers; `XrefsTo 00479180`
on 2026-12-21 lists those two sites, 0x4666cd and 0x4c5fd6.

A case builds a chain of nodes with its own ids and rows, points DAT_007bb5bc at
the head and calls the function with a queried id in ECX. The observables are EAX
at the `RET`, ECX and EDX there, ESP, four dwords around `DAT_007bb5bc` and every
byte of every node afterwards, so anything this function wrote shows. An empty
list is one case: with no head the walk reads no memory, which matters because
the emulator has no page at address 0.

`--mutation-check` plants one defect at a time in the model and requires each of
them to be caught.  d2d keeps its roster pets in `components/game/net/`; this
lookup has no ported counterpart yet.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x479180
PET_LIST = 0x7BB5BC                     # DAT_007bb5bc, the head of the client's pet list
NEAR_BASE, NEAR_WORDS = 0x7BB5B4, 4      # the head and the dwords around it
HEAD_WORD = (PET_LIST - NEAR_BASE) // 4
OTHER_WORD = 1                           # DAT_007bb5b8: a neighbour with its own value
NODE_SIZE = 0x34                         # net-packets.md:222; +0x30 is the next pointer
ROW, ID, NEXT, OTHER_LINK = 0x4, 0x8, 0x30, 0x2C
MAX_NODES = 6
CALL_LIMIT = 1000


SP_TOP = emu.STACK + emu.STACK_SIZE - 0x1000    # where emu.Emu.call starts


def node_fill(index):
    """The bytes a case puts in a node before its three fields: enough that any
    write inside the node shows in the observable."""
    return bytearray((index * 0x11 + offset) & 0xFF for offset in range(NODE_SIZE))


class Rig:
    """One emulator; every case lays out its own chain and points the head at it."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)

    def run(self, chain, query):
        """Build `chain` as nodes chained by their +0x30 pointers, point
        DAT_007bb5bc at the first, call FUN_00479180 with `query` in ECX and report
        what the run left behind."""
        machine = self.machine
        for index in range(NEAR_WORDS):
            # DAT_007bb5b8 stays null: a misread that takes the head from it walks nothing
            machine.w32(NEAR_BASE + 4 * index, 0 if index == OTHER_WORD else (0xA0000000 + index) & 0xFFFFFFFF)
        nodes = [machine.alloc(NODE_SIZE + 16) for _ in chain]
        for index, node in enumerate(nodes):
            node_id, row = chain[index]
            machine.mu.mem_write(node, bytes(node_fill(index)))
            machine.w32(node + ROW, row)
            machine.w32(node + ID, node_id)
        for index, node in enumerate(nodes):
            machine.w32(node + NEXT, nodes[index + 1] if index + 1 < len(nodes) else 0)
        machine.w32(PET_LIST, nodes[0] if nodes else 0)

        returned = machine.call(FUNC, ecx=query, limit=CALL_LIMIT)
        read = machine.mu.reg_read
        return {
            "addresses": tuple(nodes),
            "eax": returned,
            "ecx": read(UC_X86_REG_ECX),
            "edx": read(UC_X86_REG_EDX),
            "esp": read(UC_X86_REG_ESP),
            "globals": tuple(machine.r32(NEAR_BASE + 4 * index) for index in range(NEAR_WORDS)),
            "nodes": bytes(b"".join(machine.read(node, NODE_SIZE) for node in nodes)),
        }


def fixed_cases():
    """An empty list, a match at the head, a miss, matches in the middle and last,
    two nodes sharing an id (the first has to win), an id of 0 against ids that are
    not 0 and a repeat past the match."""
    return [
        ((), 7),
        (((11, 5),), 11),
        (((11, 5), (22, 6)), 33),
        (((11, 5), (22, 6), (33, 7)), 22),
        (((11, 5), (22, 6), (33, 7)), 33),
        (((11, 5), (11, 9), (33, 7)), 11),
        (((0, 4), (11, 5)), 0),
        (((0, 4), (11, 5)), 12),
        (((11, 5), (22, 6), (11, 8)), 11),
    ]


def random_case(rng):
    chain = tuple((rng.getrandbits(4), rng.getrandbits(32)) for _ in range(rng.randrange(MAX_NODES + 1)))
    ids = [node_id for node_id, _row in chain]
    query = rng.choice(ids + [rng.getrandbits(32)])
    return chain, query


def model(case, addresses, mutation=None):
    """What FUN_00479180 should do: walk by +0x30 for the first node whose +8 is
    the queried id, answer its +4, else 0."""
    chain, query = case
    found = -1
    matches = [index for index, (node_id, _row) in enumerate(chain) if node_id == query]
    if mutation == "compares_the_next_pointer":     # the id read from the link field
        matches = []
    elif mutation == "walks_another_link":          # +0x2c leaves this chain at once
        matches = [index for index in matches if index == 0]
    elif mutation == "last_match_wins" and matches:
        found = matches[-1]
    elif matches:
        found = matches[0]

    answer = 0
    if found >= 0:
        answer = {"returns_the_node": addresses[found], "row_at_plus_0": chain[found][0]}.get(mutation,
                                                                                               chain[found][1])
    elif mutation == "absent_answer_minus_one":
        answer = -1

    nodes = bytearray()
    for index, (node_id, row) in enumerate(chain):
        node = node_fill(index)
        node[ROW:ROW + 4] = (row & 0xFFFFFFFF).to_bytes(4, "little")
        node[ID:ID + 4] = (node_id & 0xFFFFFFFF).to_bytes(4, "little")
        following = addresses[index + 1] if index + 1 < len(addresses) else 0
        node[NEXT:NEXT + 4] = (following & 0xFFFFFFFF).to_bytes(4, "little")
        if mutation == "match_zeroed" and index == found:
            node[ROW:ROW + 4] = (0).to_bytes(4, "little")
        nodes += node

    if mutation == "head_from_the_neighbour":       # the walk starts at DAT_007bb5b8, which is null
        answer = 0
    globals_words = [(0xA0000000 + index) & 0xFFFFFFFF for index in range(NEAR_WORDS)]
    globals_words[OTHER_WORD] = 0
    globals_words[HEAD_WORD] = addresses[0] if addresses else 0
    return {
        "addresses": tuple(addresses),
        "eax": answer,
        "ecx": query,
        "edx": 0,
        "esp": SP_TOP - (4 if mutation == "ret_cleans_a_word" else 0),
        "globals": tuple(globals_words),
        "nodes": bytes(nodes),
    }


MUTATIONS = (
    "compares_the_next_pointer", "walks_another_link", "last_match_wins", "returns_the_node",
    "row_at_plus_0", "absent_answer_minus_one", "head_from_the_neighbour", "match_zeroed",
    "ret_cleans_a_word",
)

KEYS = ("eax", "ecx", "edx", "esp", "globals", "nodes")


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case[0], case[1])
        want = model(case, got["addresses"], mutation)
        for key in KEYS:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
    return None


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
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
