# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0049a020 (the party-screen row list release) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python party_rows_release.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0049a020

FUN_0049a020 takes no arguments and releases the UI/Party.cpp row list rooted at
DAT_007bf014 (party.md: FUN_0049a640 makes one row per other player with
FUN_0049a1d0, which links new nodes onto that head; a node's next is +0xcd).
It walks the chain and frees each node through the debug free FUN_0040b3c0 with
the file tag 0x6da04c ".\\UI\\Party.cpp" in EDX and the stack words 0x108 and 0
(ret 8), then zeroes DAT_007bf014. ESI is saved across the walk. An empty list
skips the walk (and the ESI save) and only zeroes the head. ui_dispatch.py hooks
it as a callee of screen 0x16's close; no shipped oracle executes this body, so
this harness does: it plants a chain of junk-filled nodes on a planted head,
runs the real function with the free hooked and logged, and checks the ordered
free log, the zeroed global, ESI restored to its incoming sentinel and the stack
back where it started.

Mutants, each on the model side only: the last node expected unfreed; the node's
line word from charsellist_clear (0x518) instead of 0x108; the file tag from
charsellist_clear (0x6d4dbc) instead of ".\\UI\\Party.cpp"; an empty list expected
to free its null head anyway; the head expected to keep its value after the walk;
ESI expected clobbered. Each must fail some case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESI

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

FUNC = 0x49A020
HEAD_G = 0x7BF014                   # the row list head; the function zeroes it
FREE_G = 0x40B3C0                   # debug free (ECX node, EDX file tag, ret 8)

FILE_TAG = 0x6DA04C                 # ".\UI\Party.cpp"
LINE_WORD = 0x108                   # stack word 0 of the free
TAIL_WORD = 0                       # stack word 1 of the free
NEXT_OFF = 0xCD                     # node's next pointer, read before its free
NODE_SIZE = 0xE0                    # planted node allocation (covers +0xcd)
CHARSEL_TAG = 0x6D4DBC              # sibling constants, for the wrong-tag mutant
CHARSEL_LINE = 0x518
M32 = 0xFFFFFFFF


def s32(value):
    value &= M32
    return value - 0x100000000 if value >= 0x80000000 else value


class Rig:
    """The machine and the log of ordered free calls."""

    def __init__(self, machine):
        self.machine = machine
        self.log = []
        machine.hook(FREE_G, self.free_, 2)

    def free_(self, machine):
        entry = ("free",
                 machine.mu.reg_read(UC_X86_REG_ECX) & M32,
                 machine.mu.reg_read(UC_X86_REG_EDX) & M32,
                 machine.arg(0) & M32,
                 machine.arg(1) & M32)
        self.log.append(entry)
        return 0


def plant(machine, case):
    """A chain of junk-filled nodes on the planted head; returns the node addresses."""
    nodes = []
    for index in range(case["count"]):
        node = machine.alloc(NODE_SIZE)
        blob = bytearray()
        for word_index in range(NODE_SIZE // 4):
            value = (case["junk"] ^ (index * 0x9E3779B1 + word_index)) & M32
            blob += value.to_bytes(4, "little")
        machine.mu.mem_write(node, bytes(blob))
        nodes.append(node)
    for index, node in enumerate(nodes):
        nxt = nodes[index + 1] if index + 1 < len(nodes) else 0
        machine.w32(node + NEXT_OFF, nxt)
    machine.w32(HEAD_G, case["head"] if "head" in case else (nodes[0] if nodes else 0))
    return nodes


def expected_log(case, nodes, claim):
    if case["count"] == 0:
        if claim == "empty_list_frees_head":
            return [("free", 0, FILE_TAG, LINE_WORD, TAIL_WORD)]
        return []
    entries = [("free", node, FILE_TAG, LINE_WORD, TAIL_WORD) for node in nodes]
    if claim == "last_node_not_freed":
        entries = entries[:-1]
    if claim == "node_line_from_charsel":
        entries = [(kind, node, tag, CHARSEL_LINE, tail) for kind, node, tag, _, tail in entries]
    if claim == "file_tag_from_charsel":
        entries = [(kind, node, CHARSEL_TAG, line, tail) for kind, node, _, line, tail in entries]
    return entries


def verify(rig, case, claim=None):
    machine = rig.machine
    entry_stack = emu.STACK + emu.STACK_SIZE - 0x1000
    problems = []
    rig.log.clear()
    nodes = plant(machine, case)
    head_before = machine.r32(HEAD_G)
    machine.call(FUNC, limit=50_000, regs={"ESI": case["esi"]})
    if machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
        problems.append("did not return to the stub")
    want_esi = 0 if (claim == "esi_clobbered" and case["esi"] & M32) else case["esi"]
    got_esi = machine.mu.reg_read(UC_X86_REG_ESI) & M32
    if got_esi != (want_esi & M32):
        problems.append(f"ESI {s32(got_esi):#x}, want {s32(want_esi):#x}")
    if (machine.mu.reg_read(emu.UC_X86_REG_ESP) & M32) != entry_stack:
        problems.append("stack not back at its entry")
    head_after = machine.r32(HEAD_G)
    want_head = head_before if (claim == "head_left_set" and head_before) else 0
    if head_after != (want_head & M32):
        problems.append(f"head {head_after:#x}, want {want_head:#x}")
    want_log = expected_log(case, nodes, claim)
    if rig.log != want_log:
        for index, (got_entry, expect) in enumerate(zip(rig.log, want_log)):
            if got_entry != expect:
                rendered = " ".join(v if isinstance(v, str) else f"{v:#x}" for v in got_entry)
                wanted = " ".join(v if isinstance(v, str) else f"{v:#x}" for v in expect)
                problems.append(f"call {index}: {rendered}, want {wanted}")
                break
        else:
            problems.append(f"{len(rig.log)} calls, want {len(want_log)}")
    return problems


def fixed_cases():
    def case(count, junk=0xA5A50000, esi=0xABCD1234):
        return {"count": count, "junk": junk, "esi": esi & M32}

    return [
        case(0),                                                 # empty list: only the head clear
        case(1),                                                 # one node: freed once
        case(3, junk=0x5A5A0000),                                # three nodes in order
        case(2, junk=0, esi=0),                                  # zeroed incoming registers
        case(4, junk=M32, esi=M32),                              # all-ones words and sentinel
    ]


def random_cases(rng, count):
    cases = []
    for _ in range(count):
        cases.append({
            "count": rng.choice((0, 1, 1, 2, 3, 4)),
            "junk": rng.randrange(M32 + 1),
            "esi": (rng.randrange(M32 + 1) | 1),
        })
    return cases


CLAIMS = ("last_node_not_freed", "node_line_from_charsel", "file_tag_from_charsel",
          "empty_list_frees_head", "head_left_set", "esi_clobbered")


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
    rig = Rig(machine)
    rng = random.Random(args.seed)
    fixed = fixed_cases()
    cases = fixed + random_cases(rng, args.count - len(fixed))
    for number, case in enumerate(cases):
        problems = verify(rig, case)
        if problems:
            raise SystemExit(f"case {number}: " + "; ".join(problems))
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} party_rows_release")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = None
            for number, case in enumerate(cases):
                problems = verify(rig, case, claim)
                if problems:
                    caught = (number, problems[0])
                    break
            if caught is None:
                raise SystemExit(f"FAIL {claim} not caught")
            print(f"caught FUN_{FUNC:08x}.{claim} — case {caught[0]}: {caught[1]}")
        print("mutants ok")


if __name__ == "__main__":
    main()