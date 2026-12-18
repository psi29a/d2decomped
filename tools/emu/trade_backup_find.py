#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005673c0 (trade_backup_find) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python trade_backup_find.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005673c0

FUN_005673c0 looks up a key in the player's trade backup (player-frontier.md
"trade_backup_find"). The player arrives in EAX and the key in ESI, one stack
word points at the result slot; it cdecls its inner call to FUN_006221a0
(player_data) with the player pushed. A null answer ends the search with 0 and
leaves the slot alone; otherwise the record at player data +0x5c is read, a null
record likewise gives up, and a nonzero one exposes its chain head at +8. Each
node holds the key at +0, the value at +4 and the next node at +8: the first node
whose +0 equals the key wins, *out becomes its +4 word and 1 comes back; running
the chain to its end gives up with 0. The oracle hooks player_data (it belongs to
its own future item), so the record layout is modelled here: fixed cases cover a
match on the first node, a match behind a value-word trap, a miss, a null answer
from player_data and a free record; each planted defect — the record read from
+0x58 where trade_backup_make's buffer word sits, the first node skipped, the
value word compared as a key, the key stored instead of the value, a miss answered
1 and a null answer still answering 1 — diverges on one of them. d2d has no
counterpart (no trade): components/rules/rules.cpp:2163.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ESI
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5673C0
PLAYER_DATA = 0x6221A0                    # pushes nothing more; the search is this function's
UNIT_FIELD = 0x5C                        # player data +0x5c: the trade backup record
DECOY_FIELD = 0x58                       # a word below it, where a misread would look
RECORD_NEXT = 0x8                         # the chain head lives at record +8
NODE_KEY, NODE_VALUE, NODE_NEXT = 0x0, 0x4, 0x8
STACK_BASE = emu.STACK + emu.STACK_SIZE - 0x1000
EBX_IN = 0x0BADC0DE


class CaseFailure(Exception):
    pass


def pattern(size, seed):
    """A block with no zero byte, so any write shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def predict(case, mutation=None):
    """(events, the whole EAX the code leaves, the value expected in *out or None).

    The give-up paths XOR AL after a register that holds 0 and so return a clean
    0; the match path writes only AL (MOV AL,1), leaving the winning node's
    address in the upper three bytes.
    """
    events = [("player_data", case["_player_addr"])]
    if case["unit_null"]:
        answer = 1 if mutation == "null_unit_answer_one" else 0
        return events, (answer & 0xFF), None
    if not case["record_present"]:
        return events, 0, None
    nodes = case["_nodes_by_addr"]
    head = case["_empty_record"] if mutation == "unit_field_wrong" else case["_head"]
    walked = []
    address = head
    while address:
        walked.append(address)
        address = nodes[address][2]
    start = 1 if mutation == "skip_first_node" else 0
    for index in range(start, len(walked)):
        key_word, value_word = nodes[walked[index]][:2]
        compare = value_word if mutation == "key_from_value_field" else key_word
        if compare == case["key"]:
            stored = key_word if mutation == "out_gets_key" else value_word
            return events, (walked[index] & 0xFFFFFF00) | 1, stored & 0xFFFFFFFF
    answer = 1 if mutation == "miss_returns_one" else 0
    return events, answer & 0xFF, None


class World:
    """One machine plus the hooked player_data's event log; state cleared per run."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.scripted_unit = 0
        machine.hook(PLAYER_DATA, self._player_data, 1)

    def _player_data(self, e):
        self.events.append(("player_data", e.arg(0) & 0xFFFFFFFF))
        return self.scripted_unit          # the stub pops the pushed player word


def build_case(machine, case, seed):
    """Give a case its player block, out slot and scripted addresses."""
    case["_player_addr"] = machine.alloc(0x40)
    machine.mu.mem_write(case["_player_addr"], pattern(0x40, seed + 5))
    decoy = ((seed * 31 + 7) & 0xFFFFFFFF) | 0x8000_0000
    case["_out_decoy"] = decoy
    case["_out"] = machine.alloc(8)
    machine.w32(case["_out"], decoy)
    unit_holder = 0 if case["unit_null"] else machine.alloc(0x70)
    case["_nodes_by_addr"] = {}
    case["_head"] = 0
    if unit_holder:
        machine.mu.mem_write(unit_holder, pattern(0x70, seed))
        empty_record = machine.alloc(0x18)
        machine.w32(empty_record + RECORD_NEXT, 0)   # a free chain: head null
        case["_empty_record"] = empty_record
        case["_nodes_by_addr"][empty_record] = (0, 0, 0)
        record = None
        if case["record_present"]:
            record = machine.alloc(0x18)
            count = len(case["nodes"])
            body = machine.alloc(12 * max(count, 1) + 64)
            machine.mu.mem_write(body, pattern(12 * max(count, 1) + 64, seed + 3))
            machine.w32(record + RECORD_NEXT, body if count else 0)
            case["_head"] = body if count else 0
            for index, (key_word, value_word) in enumerate(case["nodes"]):
                node = body + 12 * index
                following = body + 12 * (index + 1) if index + 1 < count else 0
                machine.w32(node + NODE_KEY, key_word)
                machine.w32(node + NODE_VALUE, value_word)
                machine.w32(node + NODE_NEXT, following)
                case["_nodes_by_addr"][node] = (key_word, value_word, following)
        machine.w32(unit_holder + UNIT_FIELD, record if record is not None else 0)
        machine.w32(unit_holder + DECOY_FIELD, empty_record)   # a misread finds an empty chain
    case["_unit_holder"] = unit_holder
    return case


def run_one(machine, world, case):
    world.events.clear()
    world.scripted_unit = 0 if case["unit_null"] else case["_unit_holder"]
    machine.call(FUNC, case["_out"],
                 limit=200, regs={"eax": case["_player_addr"], "esi": case["key"],
                                  "ebx": EBX_IN})
    want_events, want_answer, want_out = predict(case, case.get("mutation"))
    diffs = []
    if world.events != want_events:
        diffs.append(f"events {world.events} != model {want_events}")
    eax = machine.mu.reg_read(UC_X86_REG_EAX) & 0xFFFFFFFF
    if eax != want_answer:
        diffs.append(f"EAX {eax:#x} != model answer {want_answer}")
    got_out = struct_u32(machine, case["_out"])
    expected_out = want_out if want_out is not None else case["_out_decoy"]
    if got_out != expected_out:
        diffs.append(f"*out {got_out:#x} != model {expected_out:#x}")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != STACK_BASE:
        diffs.append(f"ESP {esp:#x} != the entry stack {STACK_BASE:#x}")
    if machine.mu.reg_read(UC_X86_REG_EBX) != EBX_IN:
        diffs.append("ebx changed")
    if machine.mu.reg_read(UC_X86_REG_ESI) != case["key"]:
        diffs.append("esi (the key) changed")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append("EIP is not the return magic")
    if diffs:
        raise CaseFailure(f"{case.get('mutation') or 'model'} ({case['tag']}): " + "; ".join(diffs))


def struct_u32(machine, addr):
    return int.from_bytes(machine.read(addr, 4), "little")


MUTATIONS = [
    ("unit_field_wrong", "the record is read from +0x58 (an empty backup) instead of +0x5c"),
    ("skip_first_node", "the chain walk starts at the second node"),
    ("key_from_value_field", "a node's value word at +4 is compared as its key"),
    ("out_gets_key", "the winning node stores its key word instead of the value at +4"),
    ("miss_returns_one", "an exhausted chain answers 1 instead of 0"),
    ("null_unit_answer_one", "a null player_data answer still searches and answers 1"),
]


def fixed_cases():
    """Each case names the bend it pins; each defect diverges on one of them."""
    return [
        {"tag": "match on first node", "key": 0x1234,
         "nodes": [(0x1234, 0xBEEF), (0x4321, 0xCAFE)], "unit_null": False, "record_present": True},
        {"tag": "value-word trap then match", "key": 0x7777,
         "nodes": [(0x1111, 0x7777), (0x7777, 0x2222)], "unit_null": False, "record_present": True},
        {"tag": "a miss deep in the chain", "key": 0xFFFF,
         "nodes": [(0x1111, 0x2222), (0x3333, 0x4444)], "unit_null": False, "record_present": True},
        {"tag": "null player_data", "key": 0x1234,
         "nodes": [(0x5678, 0x9ABC)], "unit_null": True, "record_present": True},
        {"tag": "free record", "key": 0x1234,
         "nodes": [], "unit_null": False, "record_present": False},
    ]


def random_case(rng):
    count = rng.randint(0, 3)
    keys = [rng.getrandbits(32) | 0x80 for _ in range(count)]
    nodes = [(k, (k * 7 + rng.randint(1, 6)) & 0xFFFFFFFF) for k in keys]
    key = rng.choice(keys) if keys and rng.random() < 0.7 else rng.getrandbits(32) | 0x80
    unit_null = rng.random() < 0.15
    record_present = not unit_null and rng.random() > 0.2
    return {"tag": "random", "key": key, "nodes": nodes,
            "unit_null": unit_null, "record_present": record_present}


def prepare(machine, case, seed):
    build_case(machine, case, seed)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=20261217)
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
    cases = list(fixed_cases())
    while len(cases) < args.count:
        cases.append(random_case(rng))

    for case_index, case in enumerate(cases):
        prepare(machine, case, 0x1000 * (case_index + 1))
        try:
            run_one(machine, world, case)
        except CaseFailure as err:
            raise SystemExit(f"case {case_index} ({case['tag']}): FAIL: {err}") from None
    print(f"{len(cases)} cases ok for FUN_005673c0 trade_backup_find")

    if not args.mutation_check:
        return

    uncaught = []
    for name, _ in MUTATIONS:
        caught_at = None
        for case_index, case in enumerate(fixed_cases()):
            bent = dict(case)
            bent["mutation"] = name
            prepare(machine, bent, 0x1000 * (case_index + 1))
            try:
                run_one(machine, world, bent)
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