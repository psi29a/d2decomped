# SPDX-License-Identifier: GPL-3.0-or-lent
"""Verify FUN_005dd370 (id_xy_node_search) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python id_xy_node_search.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005dd370

FUN_005dd370 takes three stack arguments (ret 0xc) plus an incoming EDX object that must be
non-null: a null one dies through the abort trio with id 0x7a2. The walk starts at FUN_00463740
(gamedata_missile_rooms, called fastcall with the object, the first stack arg and the second);
a zero answer dies with id 0x7a4. From the record R it returns, the head at [R+0x74] chains
nodes through +0xe8. A node whose word at +0 is 1 gets an id check: its dword at +4 resolves
through the global block pointed to by DAT_00744304 (base at +0xa78, count at +0xa80, entries
stride 0x1a8) — a non-negative index below the count reads a sign-extended word from entry+2,
any other index stays raw — and that resolution must equal the third stack arg. Then x comes
from path_get_x of the record at +0x2c (zero when the record is null) and y from path_get_y of
the same record (+6); x must equal the first stack arg and y the second. A node passing all
three checks returns as the answer; an exhausted or empty list answers 0. The dispatch also
compiles branches that read the record at +0xc/+0x10 for types 2 and 4..5, but the type filter
lets only word-1 nodes that far, so those paths stay unreachable here — recorded as compiled,
not claimed reachable.

## The oracle

Cases build their own object, record R with a node chain, path records and the DAT_00744304
block; mode 3's table entry carries a word that differs from its index so the indirection has
to run for the match to happen. FUN_00463740 is hooked to record (object, x, y) and answer a
pre-built R; the abort trio is hooked inertly and the exit thunk raises so each mode asserts
which id fired. path_get_x/y run for real on the case records. Modes cover a null object
(0x7a2), a null missile result (0x7a4), two type-1 nodes where the first carries a negative raw
index that fails, the table match with an off-index word, exhausted walks, a null record whose
x/y come out zero and a generic node whose y equals the second stack arg but not the third.
Mutants `missile_null_survives`, `id_gate_open`, `no_table_word` and `y_uses_a3` plant a
survivable null missile result, an open id gate that would answer with the first type-1 node
whose x/y match, a raw-index resolution that ignores the table word and a y compare against the
third argument; each is caught when a generated case shows the mutant's expectation disagreeing
with the real run.

Harness note: the FUN_00463740 hook reads ECX/EDX from the machine registers — its first two
arguments travel in registers and only the third is on the stack.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5DD370
NOTED_AT = 0x408090       # the abort paths' id recorder (assert_caller_address)
PRINT_FATAL = 0x408A60    # inert printer
EXIT_HERE = 0x681E09      # the -1 exit thunk; the hook raises instead of leaving
MISSILE_ROOMS = 0x463740  # gamedata_missile_rooms: hooked, records (O, x, y), answers a preset R
ID_TABLE_PTR = 0x744304   # global block pointer: base at +0xa78, count at +0xa80
NODE_SIZE = 0xF0          # nodes reach their next pointer at +0xe8; keep them apart
ENTRY_STRIDE = 0x1A8
CALL_LIMIT = 2000


class CaseFailure(Exception):
    pass


class Fatal(Exception):
    """The real code reached an abort path instead of returning."""

    def __init__(self, code):
        self.code = code


def u32(v):
    return v & 0xFFFFFFFF


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.ids = []             # ids the abort paths pushed into NOTED_AT
        self.missile = []         # (object, x, y) triples handed to gamedata_missile_rooms
        self._answer = 0          # what the missile hook returns next

    def set_answer(self, value):
        self._answer = u32(value)

    def install(self):
        m = self.machine

        def noted(e):
            self.ids.append(u32(e.arg(0)))
            return 0

        m.hook(NOTED_AT, noted, 0)

        def print_fatal(e):
            return 0

        m.hook(PRINT_FATAL, print_fatal, 0)

        def die(e):
            raise Fatal(self.ids[-1] if self.ids else -1)

        m.hook(EXIT_HERE, die, 1)

        def missile_rooms(e):
            obj = e.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF
            x = e.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF
            self.missile.append((obj, x, u32(e.arg(0))))
            return self._answer

        m.hook(MISSILE_ROOMS, missile_rooms, 1)


def build(machine, seed, rig):
    """One case: object O, record R with its node chain and the ID-table block; returns the
    observable contract for verify."""
    rng = random.Random(seed)
    mode = seed % 7

    o = u32(machine.alloc(16))
    r = u32(machine.alloc(NODE_SIZE))
    machine.w32(r + 0x74, 0)                       # head patched at the end; null answers at once

    # the ID-table block: only mode 3 fills a real table; negative indices never touch it
    blk = u32(machine.alloc(0xA90, zero=True))
    machine.w32(ID_TABLE_PTR, blk)

    def w16(a, v):
        machine.mu.mem_write(a, struct.pack("<H", v & 0xFFFF))

    def node(kind):
        n = u32(machine.alloc(NODE_SIZE))
        machine.w32(n, kind & 0xFFFFFFFF)
        return n

    def record(x_word, y_word):
        rec = u32(machine.alloc(16))
        w16(rec + 2, x_word)                       # path_get_x reads the word here
        w16(rec + 6, y_word)                       # path_get_y reads the word here
        return rec

    def chain(nodes):
        for i, n in enumerate(nodes):
            machine.w32(n + 0xE8, nodes[i + 1] if i + 1 < len(nodes) else 0)
        return nodes[0] if nodes else 0

    a1 = rng.randrange(0, 0x4000)                  # x: compared against path_get_x and the missile arg
    a2 = rng.randrange(0, 0x4000)                  # y: same, second slot
    a3 = rng.randrange(2, 0x8000)                  # id-resolution target; the table path sign-extends
                                                   # s16 words, so stay below 0x8000 for a positive match

    cfg = dict(machine=machine, o=o, r=r, a1=a1, a2=a2, a3=a3, mode=mode,
               first_node=None, expect_fatal=None)

    if mode == 0:                                  # null object: the entry check dies first
        cfg["o"] = 0                               # the null test only makes sense with a null object
        rig.set_answer(0)
        cfg["expect_fatal"] = 0x7A2
        return cfg

    if mode == 1:                                  # missile result null: id 0x7a4 after the call
        rig.set_answer(0)
        cfg["expect_fatal"] = 0x7A4
        return cfg

    n1 = node(1)
    if mode == 2:                                  # a negative raw index fails; the second node wins
        machine.w32(n1, 1); machine.w32(n1 + 4, -5)
        machine.w32(n1 + 0x2C, record(a1, a2))     # x/y would match: the id gate is what fails it
        n2 = node(1)
        machine.w32(n2, 1); machine.w32(n2 + 4, a3)
        machine.w32(n2 + 0x2C, record(a1, a2))
        head = chain([n1, n2])
        cfg["expect_node"], cfg["first_node"] = n2, n1
    elif mode == 3:                                # table indirection: the entry word decides
        base = u32(machine.alloc(ENTRY_STRIDE * 2, zero=True))
        w16(base + ENTRY_STRIDE + 2, a3)           # index 1's word carries the target, not its value
        machine.w32(blk + 0xA78, base)
        machine.w32(blk + 0xA80, 2)
        machine.w32(n1, 1); machine.w32(n1 + 4, 1)
        machine.w32(n1 + 0x2C, record(a1, a2))
        head = chain([n1])
        cfg["expect_node"] = n1
    elif mode == 4:                                # nothing matches: the walk exhausts to 0
        machine.w32(n1, 1); machine.w32(n1 + 4, -9)
        machine.w32(n1 + 0x2C, record(a1, a2))
        filler = node(7)                           # a type word other than 1 skips the check
        head = chain([n1, filler])
        cfg["expect_node"] = 0
    elif mode == 5:                                # null record: x and y come out zero
        cfg["a1"], cfg["a2"] = 0, 0                # zeros now match the null record's reads;
                                                   # the id dword is a3 itself so it passes raw (count is zero)
        machine.w32(n1, 1); machine.w32(n1 + 4, a3)
        machine.w32(n1 + 0x2C, 0)
        head = chain([n1])
        cfg["expect_node"] = n1
    elif mode == 6:                                # generic node: y equals a2 but not a3
        if a2 == a3:                               # keep the y mutant distinguishable on this seed
            cfg["a3"] = ((a2 + 1) & 0x7FFF) or 2
            a3 = cfg["a3"]
        machine.w32(n1, 1); machine.w32(n1 + 4, a3)   # count is zero: non-negative goes raw and matches
        machine.w32(n1 + 0x2C, record(a1, a2))      # x equals a1, y equals the second arg a2
        head = chain([n1])
        cfg["expect_node"] = n1
    else:                                          # empty head: the walk answers 0 at once
        head = 0
        cfg["expect_node"] = 0

    machine.w32(r + 0x74, head)
    rig.set_answer(r)
    return cfg


def verify(machine, rig, cfg, claim=None):
    """Base: the real run must match the built contract. With a mutant claim: report whether
    this case shows the mutant's expectation disagreeing with what really happened."""
    rig.ids.clear()
    rig.missile.clear()

    try:
        got = u32(machine.call(FUNC, cfg["a1"], cfg["a2"], cfg["a3"], edx=cfg["o"],
                               limit=CALL_LIMIT))
        outcome = ("ret", got)
    except Fatal as err:
        outcome = ("fatal", err.code)

    if cfg["expect_fatal"] is not None:
        true_outcome = ("fatal", cfg["expect_fatal"])
    else:
        true_outcome = ("ret", u32(cfg.get("expect_node") or 0))
    want_log = [] if cfg["mode"] == 0 else [(cfg["o"], cfg["a1"], cfg["a2"])]

    if claim is None:
        if outcome != true_outcome or rig.missile != want_log:
            raise CaseFailure(
                f"run gave {outcome} missile={rig.missile}, contract says {true_outcome} "
                f"log={want_log}") from None
        if outcome[0] == "fatal" and not rig.ids:
            raise CaseFailure("the abort path recorded no id before dying") from None
        return False

    # the mutant's prediction for this claim on this mode; anything else keeps the real answer
    pred = true_outcome
    mode = cfg["mode"]
    if claim == "missile_null_survives" and mode == 1:
        pred = ("ret", 0)                          # a null missile result would not kill it
    elif claim == "id_gate_open" and mode == 2 and cfg["first_node"]:
        pred = ("ret", u32(cfg["first_node"]))     # the first x/y-matching type-1 node wins instead
    elif claim == "no_table_word" and mode == 3:
        pred = ("ret", 0)                          # raw index resolution rejects the node
    elif claim == "y_uses_a3" and mode == 6:
        pred = ("ret", 0)                          # y compared against the third arg misses (a3 was nudged off a2)

    return outcome != pred


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261409)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rig.install()

    made = 0
    seed = args.seed
    while made < args.count:
        cfg = build(machine, seed + made, rig)
        try:
            verify(machine, rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"base case failed (seed {seed + made}, mode {(seed+made)%7}): "
                             f"{err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_005dd370 id_xy_node_search")

    if args.mutation_check:
        claims = ("missile_null_survives", "id_gate_open", "no_table_word", "y_uses_a3")
        for claim in claims:
            caught = False
            probe = 0
            while not caught and probe < 42:       # each mode recurs within seven seeds
                cfg = build(machine, args.seed + 9100 + probe, rig)
                try:
                    caught = verify(machine, rig, cfg, claim=claim)
                except CaseFailure as err:
                    raise SystemExit(f"mutant {claim} broke the harness on seed "
                                     f"{args.seed + 9100 + probe}: {err}") from None
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_005dd370.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()