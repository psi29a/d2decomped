#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0049bad0 (party_button_step) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python party_button_step.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0049bad0

FUN_0049bad0 is the party panel's per-row step behind the click walk of
FUN_0049bdd0 (party.md "Clicks"); its caller passes the row base in ECX, an
index in EAX and a roster record in ESI (104 bytes, 0x49bad0..0x49bb37). Its
steps:

1. It shifts the index by 5 and compares the word at row +0x18 with 1: when
   it is 1 the function does nothing else and returns index << 5.
2. Otherwise it takes the base's id from +0xc5, runs the party button
   FUN_00479eb0 (party.md: "+0x30 stepped, C->S 0x5e sent") on the record in
   ESI, and reads the relationship with the real FUN_00479d20 (null gives 1,
   else +0x30).
3. It walks the list at DAT_007bf014 (+0xc5 the id, +0xcd the next) for a
   node whose id matches. A match stores the relationship into that node's
   row word (+0x18 from it, indexed like the base's). No match -- or a null
   head -- takes the internal-error path documented in runtime-support.md:
   FUN_00408090 (its own return address at 0x49bb1c), FUN_00408a60 with the
   empty string at 0x6cc837 and line 0x4e3, then exit(-1) at FUN_00681e09:
   the process is gone and no store follows. Under the oracle the exit hook
   raises (the account_list_entry_add.py pattern), so an aborted case
   reports its exit and leaves every row word as it was seeded.

## The oracle

Each case seeds the base's id and row word, the record's relationship (or no
record), a chain of list nodes and the global head; the button is hooked
because it sends through the network machinery, the diagnostic records the
string pointer and the call site it finds in EAX and answers 0, and the exit
hook raises so an aborted case ends where game.exe ends it. The real index
shift, row compare, relationship read and
list walk run in game.exe's own code. Observations: EAX, the recorded calls
and every word any path could store into (the base's and each node's row
word). Mutants `state_one_is_not_a_no_op`,
`the_button_step_is_skipped`, `relationship_is_always_one`,
`the_walk_stops_at_the_head`, `the_store_goes_to_the_entry_base` and
`the_exit_code_is_zero` plant model faults; each is caught at the default
count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x49BAD0
NAME = "party_button_step"
BUTTON = 0x479EB0              # the party button on ESI, nstack 0
REL_OF = 0x479D20              # the real relationship read: null 1, else +0x30
LIST_HEAD = 0x7BF014           # DAT_007bf014: +0xc5 the id, +0xcd the next
DIAG = 0x408A60                # the diagnostic; nstack 0, the ADD ESP,0xC absorbs
EXIT = 0x681E09                # exit(-1); the hook answers so the store runs
EMPTY_STRING = 0x6CC837        # the empty string the diagnostic is handed
ABORT_LINE = 0x4E3             # PUSH 0x4e3 at 0x49bb12; not read by the assert helper
DIAG_SITE = 0x49BB1C           # FUN_00408090's own return address, pushed to it
ROW_WORD = 0x18                # the compared and stored word of a row
ID_WORD = 0xC5                 # a node's or the base's id
NEXT_WORD = 0xCD               # a node's next
LIMIT = 20000
STOCK = ("c1 e0 05" "53" "8b d8" "83 7c 0b 18 01" "74 59" "57"
         "8b b9 c5 00 00 00" "8b ce" "e8 c5 e3 fd ff" "8b ce"
         "e8 2e e2 fd ff" "8b 0d 14 f0 7b 00" "85 c9" "74 16" "8d 64 24 00"
         "39 b9 c5 00 00 00" "74 29" "8b 89 cd 00 00 00" "85 c9" "75 ee"
         "68 e3 04 00 00" "e8 74 c5 f6 ff" "50" "68 37 c8 6c 00"
         "e8 39 cf f6 ff" "83 c4 0c" "6a ff" "e8 d8 62 1e 00"
         "89 44 0b 18" "5f" "5b" "c3")


def stock_bytes(machine):
    """The body the model rebuilds, so a patched exe claims nothing."""
    want = bytes.fromhex(STOCK.replace(" ", ""))
    got = bytes(machine.read(ADDR, len(want)))
    if got != want:
        raise SystemExit(f"FUN_{ADDR:08x} does not carry the {len(want)} body this oracle "
                         f"reads: {got.hex()}")


class Fatal(Exception):
    """Raised inside the FUN_00681e09 hook: the real exit does not return."""


class Rig:
    """One emulator with the party button, the diagnostic and the exit hooked."""

    def __init__(self, exe):
        self.machine = machine = emu.Emu(exe)
        stock_bytes(machine)
        self.calls = []
        self.base = machine.alloc(0x400)
        self.record = machine.alloc(0x200)
        self.nodes = [machine.alloc(0x400) for _ in range(3)]

        def on_button(e):
            self.calls.append(("button", e.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF))
            return 0

        def on_diag(e):
            site = e.mu.reg_read(UC_X86_REG_EAX) & 0xFFFFFFFF
            self.calls.append(("diag", e.arg(0) & 0xFFFFFFFF, site))
            return 0

        def on_exit(e):
            self.calls.append(("exit", e.arg(0) & 0xFFFFFFFF))
            raise Fatal(e.arg(0) & 0xFFFFFFFF)

        machine.hook(BUTTON, on_button, 0)
        machine.hook(DIAG, on_diag, 0)
        machine.hook(EXIT, on_exit, 1)

    def node_seed(self, position):
        """The word a node's row starts each run with, distinct per node."""
        return 0xC0DE_0000 + position * 0x11

    def run(self, case):
        (index, state, rec_rel, node_ids, target) = case
        machine = self.machine
        self.calls = []
        machine.w32(self.base + ID_WORD, target)
        machine.w32(self.base + index * 0x20 + ROW_WORD, state)
        machine.w32(self.record + 0x30, rec_rel if rec_rel is not None else 0)
        for position, node in enumerate(self.nodes):
            machine.w32(node + index * 0x20 + ROW_WORD, self.node_seed(position))
            if position < len(node_ids):
                machine.w32(node + ID_WORD, node_ids[position])
                following = self.nodes[position + 1] if position + 1 < len(node_ids) else 0
                machine.w32(node + NEXT_WORD, following)
        machine.w32(LIST_HEAD, self.nodes[0] if node_ids else 0)
        try:
            result = machine.call(ADDR, ecx=self.base,
                                  regs={"EAX": index,
                                        "ESI": self.record if rec_rel is not None else 0},
                                  limit=LIMIT)
            exited = False
        except Fatal:
            result = None
            exited = True
        return {"eax": result & 0xFFFFFFFF if result is not None else None,
                "calls": tuple(self.calls), "exited": exited,
                "base_word": int.from_bytes(machine.read(self.base + index * 0x20 + ROW_WORD, 4),
                                            "little"),
                "node_words": tuple(int.from_bytes(
                    machine.read(node + index * 0x20 + ROW_WORD, 4), "little")
                    for node in self.nodes)}


def model(rig, case, mutation=None):
    """What FUN_0049bad0 should leave: EAX, the recorded calls and the store."""
    (index, state, rec_rel, node_ids, target) = case
    seeds = tuple(rig.node_seed(position) for position in range(len(rig.nodes)))
    if state == 1 and mutation != "state_one_is_not_a_no_op":
        return {"eax": (index << 5) & 0xFFFFFFFF, "calls": (), "exited": False,
                "base_word": state, "node_words": seeds}
    calls = []
    if mutation != "the_button_step_is_skipped":
        calls.append(("button", rig.record if rec_rel is not None else 0))
    relationship = 1 if rec_rel is None or mutation == "relationship_is_always_one" \
        else rec_rel & 0xFFFFFFFF
    found = -1
    for position, node_id in enumerate(node_ids):
        if node_id == target:
            found = position
            break
    if found >= 0 and mutation == "the_walk_stops_at_the_head":
        found = 0 if (node_ids and node_ids[0] == target) else -1
    node_words = seeds
    base_word = state
    if found >= 0:
        if mutation == "the_store_goes_to_the_entry_base":
            base_word = relationship
        else:
            node_words = tuple(relationship if position == found else seed
                               for position, seed in enumerate(seeds))
        return {"eax": relationship, "calls": tuple(calls), "exited": False,
                "base_word": base_word, "node_words": node_words}
    calls.append(("diag", EMPTY_STRING, DIAG_SITE))
    calls.append(("exit", 0 if mutation == "the_exit_code_is_zero" else 0xFFFF_FFFF))
    return {"eax": None, "calls": tuple(calls), "exited": True,
            "base_word": base_word, "node_words": node_words}


def fixed_cases():
    """(the row index, its +0x18 word, the record's relationship or None,
    the node ids in order, the id to match)."""
    return [
        (2, 1, 3, [0x1111_0001], 0x1111_0001),      # row says 1: nothing runs, index << 5 returns
        (1, 0, 7, [0x2222_0002, 0x3333_0003], 0x2222_0002),   # head matches: the relationship stores
        (0, 2, None, [0x4444_0004, 0x5555_0005], 0x5555_0005),  # no record; the walk reaches node two
        (1, 0, 9, [0x6666_0006, 0x7777_0007], 0x8888_0008),    # no match: the abort trio stores its exit
        (3, 5, 4, [], 0x9999_0009),                   # a null head takes the same path at once
        (0, 1, None, [0xAAAA_000A], 0xAAAA_000A),    # state 1 wins over a matching head
    ]


def random_case(rng):
    node_ids = [rng.choice([0x0100_0000 * (number + 1), 0x0200_0000 * (number + 1)])
                for number in range(rng.randrange(0, 4))]
    target = rng.choice(node_ids) if node_ids and rng.random() < 0.7 else rng.getrandbits(32) | 0x8000_0000
    return (rng.randrange(0, 8), rng.randrange(0, 6), rng.choice([None, rng.getrandbits(32)]),
            node_ids, target)


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first difference."""
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    rig.cases_run = len(cases)
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(rig, case, mutation)
        for key in ("eax", "calls", "exited", "base_word", "node_words"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{ADDR:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
    return None


MUTATIONS = ("state_one_is_not_a_no_op", "the_button_step_is_skipped",
             "relationship_is_always_one", "the_walk_stops_at_the_head",
             "the_store_goes_to_the_entry_base", "the_exit_code_is_zero")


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
    if not exe.exists():
        raise SystemExit(f"{exe} does not exist")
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