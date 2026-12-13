# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0066af80 (room_unit_type_record) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python room_unit_type_record.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0066af80

FUN_0066af80 is the room-list lookup drlg.md's "Room and path accessors"
describes: ECX a room whose +0x4c holds a linked list (each entry's next at
+4), EDX a pointer whose +4 dword supplies the type to look for, or null for
-1 (a 0xff key byte). It walks the list comparing the first dword of each
entry's record — the pointer stored at the entry's +0x10 — against that
zero-extended byte, and for the first matching entry: one with a zero at +8
yields 0, otherwise the record pointer comes back; no match or no list yields
0. The sole traced caller is FUN_00619620, which forwards room2's list and the
unit to it.

The oracle builds synthetic rooms: entries carry next / flag / record pointers
and each record a 0xff-filled block whose first dword is an id (its +4 word
holds an unreachable value for the offset mutant). Fixed cases walk a match on
a later node, a matching entry rejected by its zero flag, an empty list, a
null key pointer meeting a 0xff record, and a key word whose high bytes differ
while its low byte matches.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x66AF80
ROOM_LIST = 0x4C                           # the room's list head, per drlg.md
NODE_SIZE = 0x18                           # next +4, flag +8, record pointer +0x10
RECORD_SIZE = 0x20
FILL = b"\xFF" * NODE_SIZE
ALT_WORD = 0xFACEFEED                      # what the records hold at +4 for mutants


class CaseFailure(Exception):
    pass


def build_case(machine, specs, key_word=None):
    """A synthetic room over (id, flag) entries and an optional key block."""
    room = machine.alloc(0x60)
    machine.mu.mem_write(room, b"\x00" * 0x60)
    nodes, records = [], []
    for _ in specs:
        nodes.append(machine.alloc(NODE_SIZE))
        records.append(machine.alloc(RECORD_SIZE))
    for node, record in zip(nodes, records):
        machine.mu.mem_write(node, FILL)
        machine.mu.mem_write(record, b"\xFF" * RECORD_SIZE)
        machine.w32(record + 4, ALT_WORD)
    ctx = {"room": room, "specs": specs, "records": records, "key_word": key_word}
    for index, ((value, flag), node, record) in enumerate(zip(specs, nodes, records)):
        nxt = nodes[index + 1] if index + 1 < len(nodes) else 0
        machine.w32(node + 4, nxt)             # the entry reads next at +4 (drlg.md)
        machine.w32(node + 8, flag)
        machine.w32(node + 0x10, record)
        machine.w32(record, value & 0xFF)
    machine.w32(room + ROOM_LIST, nodes[0] if nodes else 0)
    ctx["key"] = None
    if key_word is not None:
        ctx["key"] = machine.alloc(8)      # the entry reads [EDX+4]
        machine.w32(ctx["key"] + 4, key_word & 0xFFFFFFFF)
    return ctx


def predict(ctx, mutation):
    """What a model of this entry returns for the built case; `mutation` bends
    one rule and must diverge on some fixed case."""
    if not ctx["specs"]:
        return 0
    if ctx["key_word"] is None:
        target = 0 if mutation == "null_arg_uses_zero" else 255
    elif mutation == "target_uses_full_word":
        return 0                           # the key word's high bits are set; no record dword matches
    else:
        target = ctx["key_word"] & 0xFF
    entries = ctx["specs"][:1] if mutation == "stops_at_first_node" else ctx["specs"]
    for index, (value, flag) in enumerate(entries):
        stored = ALT_WORD if mutation == "wrong_id_offset" else value & 0xFF
        if stored != target:
            continue
        return 0 if flag == 0 and mutation != "flag_check_dropped" else ctx["records"][index]
    return 0


def check_case(world, ctx, mutation=None):
    want = predict(ctx, mutation)
    got = machine_call(world, ctx)
    if got != (want & 0xFFFFFFFF):
        raise CaseFailure(f"{mutation or 'model'}: got {got:#x}, model says {want & 0xFFFFFFFF:#x}")


def machine_call(world, ctx):
    eax = world.machine.call(ADDR, ecx=ctx["room"], edx=ctx["key"] or 0, limit=1000)
    if world.machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure("instruction cap")
    return eax & 0xFFFFFFFF


# Fixed scenarios; each bend below must diverge from at least one of them.
FIXED_CASES = [
    ([(3, 1), (7, 1), (7, 1)], 0x107),     # the match sits on the second node
    ([(5, 0)], 0x10000005),               # matched but its flag is zero: the result is 0
    ([], None),                            # empty list
    ([(0, 1), (255, 1)], None),           # null key: target 0xff, met by the second record
    ([(7, 1)], 0x8899AA07),               # key word with high bytes set; low byte matches
]

# Model defects; each must diverge from the real code on at least one fixed case.
MUTATIONS = [
    ("stops_at_first_node", "only the first list entry is examined"),
    ("flag_check_dropped", "a matching entry's zero flag no longer rejects it"),
    ("wrong_id_offset", "the key is compared with the record word at +4"),
    ("target_uses_full_word", "the whole key dword is compared, not its low byte"),
    ("null_arg_uses_zero", "a null key pointer targets id 0 instead of 0xff"),
]


def random_case(rng):
    specs = [(rng.randrange(256), rng.randrange(2)) for _ in range(rng.randrange(5))]
    if rng.random() < 0.8:
        return specs, rng.getrandbits(32)
    return specs, None


class World:
    def __init__(self, machine):
        self.machine = machine


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=20261213)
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
    world = World(machine)
    rng = random.Random(args.seed)
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        cases.append(random_case(rng))

    for case_index, (specs, key_word) in enumerate(cases):
        ctx = build_case(machine, specs, key_word)
        try:
            check_case(world, ctx)
        except CaseFailure as e:
            raise SystemExit(f"case {case_index}: FAIL: {e}") from None
    print(f"{len(cases)} cases ok")

    if not args.mutation_check:
        return

    uncaught = []
    for name, _ in MUTATIONS:
        caught_at = None
        for case_index, (specs, key_word) in enumerate(FIXED_CASES):
            ctx = build_case(machine, specs, key_word)
            try:
                check_case(world, ctx, mutation=name)
            except CaseFailure:
                caught_at = case_index
                break
        if caught_at is None:
            print(f"mutant {name}: NOT CAUGHT")
            uncaught.append(name)
        else:
            print(f"mutant {name}: caught by fixed case {caught_at}")

    if uncaught:
        raise SystemExit(f"mutants not caught: {', '.join(uncaught)}")


if __name__ == "__main__":
    main()