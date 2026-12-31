# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00476fb0 (palshift_free) in stock game.exe 1.14d.

    cd tools/emu && ./.venv/bin/python palshift_free.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00476fb0

FUN_00476fb0 frees PalShift.cpp's three globals and leaves all of them zero. No argument, plain `RET`, no
assert on any path (`Disasm 0x476fb0..0x477030`, 2026-12-22):

* A non-null `[0x7b957c]` starts a walk: each node goes to the debug free `FUN_0040b3c0` with its address in
  ECX, the line word 0x84 and a second stack word of 0, EDX holding the string at 0x6d6f68
  (`DumpBytes 0x6d6f68`: `.\\GAME\\PalShift.cpp`), then `[0x7b957c]` takes that node's `+0x1004` word and the
  walk carries on while it is not null. ESI is saved around the walk, and only on that path.
* `[0x7b9578]` is freed the same way with line 0x8a when it is set, then `[0x7bb384]` with line 0x90; each of
  those two is cleared after its free and neither walks.

Nobody reads the answer here, so EAX comes back whatever the last free left: with nothing set no free runs at
all and EAX keeps what it came in with. ECX always ends as the table's own value, since the last global read
is that one, and EDX ends holding the tag once any free has run.

One call site reaches it (`XrefsTo 0x476fb0`, 2026-12-22): `FUN_0044c890` at 0x44c895, the client teardown
(client-leave-game-teardown.md).

The oracle plants the three globals and each node's next word and hooks the one free, recording its block,
the two words behind it and EDX; random cases re-roll the chain length and which globals are set. Six fixed
cases cover nothing set at all, a list of one, a list of three, each of the two single globals and all three
together. Twelve bends of `--mutation-check` each move one decision:
`the_list_walk_frees_only_its_first_node`, `the_walk_stops_before_the_last_node`,
`the_next_word_is_at_another_offset`, `a_null_list_head_still_walks`,
`the_three_frees_share_one_line_word`, `the_tag_register_keeps_its_incoming_value`,
`the_single_block_goes_before_the_walk`, `the_list_head_is_left_alone`, `the_single_block_is_left_alone`,
`the_table_is_left_alone`, `the_last_answer_is_not_what_returns` and
`esp_comes_back_where_it_was_found`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x476FB0

FREE = 0x40B3C0                 # the debug free: ECX the block, two stack words, and it pops them
HEAD_GLOBAL = 0x7B957C          # the head of a list of nodes
SINGLE_GLOBAL = 0x7B9578        # one block of its own
TABLE_GLOBAL = 0x7BB384         # the table palshift_block_apply reads (frontier-ring.md:98)
TAG = 0x6D6F68                  # ".\GAME\PalShift.cpp" (DumpBytes 0x6d6f68, 2026-12-22)

LIST_LINE = 0x84                # the line word each of the three frees carries
SINGLE_LINE = 0x8A
TABLE_LINE = 0x90
NEXT_OFF = 0x1004               # a node's next word
NODE_SIZE = 0x1008              # how much of a node this function can read at all

MASK = 0xFFFFFFFF
LIMIT = 400

BASE = emu.STACK + emu.STACK_SIZE - 0x1000     # machine.call's stack base
ENTRY_ESP = BASE - 4                           # this function takes no stack words
FINAL_ESP = BASE

ENTRY_EDX = 0x5A5A_1234                        # a value of its own, so the tag is visible either way
ENTRY_EAX = 0xC0FFEE01                         # what comes in, for the path where nothing is freed
KEEP = {"eax": ENTRY_EAX, "ebx": 0xEB3EB3EB, "esi": 0xE51E51E5, "edi": 0xED1ED1ED, "ebp": 0xBB11BB11}
REGISTERS = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX, "ecx": UC_X86_REG_ECX,
             "edx": UC_X86_REG_EDX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
             "ebp": UC_X86_REG_EBP, "esp": UC_X86_REG_ESP}
GLOBALS = {"head": HEAD_GLOBAL, "single": SINGLE_GLOBAL, "table": TABLE_GLOBAL}


def _u32(value):
    return value & MASK


class Rig:
    """Hooks the one free and records what it is handed."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = None
        machine.hook(FREE, self.on_free, 2)

    def begin(self, case):
        self.events = []
        self.case = case

    def on_free(self, machine):
        """The block, the two words behind it and EDX with it, then the planted answer."""
        self.events.append(("free", _u32(machine.mu.reg_read(UC_X86_REG_ECX)), machine.arg(0),
                            machine.arg(1), _u32(machine.mu.reg_read(UC_X86_REG_EDX))))
        return _u32(self.case["free_answer"])


def plant(machine, spec):
    """The three globals and every node's next word, so the walk meets what the case holds."""
    machine.w32(HEAD_GLOBAL, _u32(spec["chain"][0]) if spec["chain"] else 0)
    for node, following in zip(spec["chain"], spec["tails"]):
        machine.w32(node + NEXT_OFF, _u32(following))
    machine.w32(SINGLE_GLOBAL, _u32(spec["single"]))
    machine.w32(TABLE_GLOBAL, _u32(spec["table"]))


def expected_of(case, bend=None):
    """What the call leaves: its frees in order, the three globals and the eight registers."""
    chain = list(case["chain"])
    if bend == "the_list_walk_frees_only_its_first_node":
        chain = chain[:1]
    elif bend == "the_walk_stops_before_the_last_node":
        chain = chain[:-1]
    elif bend == "the_next_word_is_at_another_offset":
        # nothing is written at that other offset, so a walk reading it stops at the first node
        chain = chain[:1]

    line_of = {LIST_LINE: LIST_LINE, SINGLE_LINE: SINGLE_LINE, TABLE_LINE: TABLE_LINE}
    if bend == "the_three_frees_share_one_line_word":
        line_of = {LINE: LIST_LINE for LINE in (LIST_LINE, SINGLE_LINE, TABLE_LINE)}
    tag = ENTRY_EDX if bend == "the_tag_register_keeps_its_incoming_value" else TAG

    def events_for(nodes, line):
        return [("free", _u32(node), line, 0, tag) for node in nodes]

    walk = events_for(chain, line_of[LIST_LINE])
    single = events_for([case["single"]], line_of[SINGLE_LINE]) if case["single"] else []
    table = events_for([case["table"]], line_of[TABLE_LINE]) if case["table"] else []
    if bend == "a_null_list_head_still_walks" and not chain:
        walk = events_for([0], line_of[LIST_LINE])
    if bend == "the_single_block_goes_before_the_walk":
        events = single + walk + table
    else:
        events = walk + single + table

    head = _u32(case["chain"][0]) if case["chain"] and bend == "the_list_head_is_left_alone" else 0
    kept_single = _u32(case["single"]) if bend == "the_single_block_is_left_alone" else 0
    kept_table = _u32(case["table"]) if bend == "the_table_is_left_alone" else 0
    want_globals = {"head": head, "single": kept_single, "table": kept_table}

    answer = ENTRY_EAX if bend == "the_last_answer_is_not_what_returns" or not events \
        else _u32(case["free_answer"])
    registers = {**KEEP, "eax": answer, "ecx": _u32(case["table"]), "edx": TAG if events else ENTRY_EDX,
                 "esp": ENTRY_ESP if bend == "esp_comes_back_where_it_was_found" else FINAL_ESP}
    return events, want_globals, registers


def compare(case, rig, expectation, got):
    """Every observable that differs: its frees, the three globals and the eight registers."""
    if got["fault"]:
        return [f"the call faults: {got['fault'][:120]}"]
    want_events, want_globals, want_registers = expectation
    diffs = []
    found = [tuple(event) for event in rig.events]
    if len(found) != len(want_events):
        shown = "; ".join(f"{event[1]:#x}" for event in found) or "nothing freed"
        wanted = "; ".join(f"{event[1]:#x}" for event in want_events) or "nothing to free"
        diffs.append(f"the frees are [{shown}], want [{wanted}]")
    for index, (found_event, want_event) in enumerate(zip(found, want_events)):
        if found_event != want_event:
            diffs.append(f"free {index} is {found_event!r}, want {want_event!r}")
    for name, value in want_globals.items():
        if got["globals"][name] != _u32(value):
            diffs.append(f"{name} reads back {got['globals'][name]:#010x}, want {_u32(value):#010x}")
    for name, value in want_registers.items():
        if got[name] != _u32(value):
            diffs.append(f"{name.upper()} came back {got[name]:#010x}, want {_u32(value):#010x}")
    return diffs


def run(machine, case):
    """Plant the case, then one call: what it freed and the registers after it."""
    plant(machine, case)
    try:
        machine.call(FUNC, ecx=0x0F0F_0F0F, edx=ENTRY_EDX, limit=LIMIT, regs=dict(KEEP))
    except RuntimeError as stop:
        return {"fault": str(stop)}
    got = {name: _u32(machine.mu.reg_read(register)) for name, register in REGISTERS.items()}
    got["globals"] = {name: machine.r32(address) for name, address in GLOBALS.items()}
    got["fault"] = ""
    return got


def attempt(machine, rig, spec, bend=None):
    """Work out the model's expectation and run the real thing."""
    case = dict(spec)
    rig.begin(case)
    got = run(machine, case)
    return compare(case, rig, expected_of(case, bend), got)


def mutated_check(machine, rig, spec, bend):
    """One bent expectation against the real function; None when it matches."""
    diffs = attempt(machine, rig, spec, bend)
    return "; ".join(diffs) if diffs else None


MUTATIONS = {
    "the_list_walk_frees_only_its_first_node": "a walk stops after the node it started on",
    "the_walk_stops_before_the_last_node": "the walk tests for its end before freeing that node",
    "the_next_word_is_at_another_offset": "the next pointer sits further into the node than it does",
    "a_null_list_head_still_walks": "the head test is missing, so a null head is freed as a node",
    "the_three_frees_share_one_line_word": "the block and the table are freed with the list's line word",
    "the_tag_register_keeps_its_incoming_value": "EDX is loaded with the tag once rather than per free",
    "the_single_block_goes_before_the_walk": "that block is freed ahead of the list",
    "the_list_head_is_left_alone": "nothing writes the head back after the walk",
    "the_single_block_is_left_alone": "that global keeps the pointer it was freed with",
    "the_table_is_left_alone": "the table global keeps the pointer it was freed with",
    "the_last_answer_is_not_what_returns": "EAX comes back as it went in, whatever the frees answer",
    "esp_comes_back_where_it_was_found": "ESP comes back where it was found rather than past the return",
}


def make_case(machine, rng):
    """A random chain of nodes, whichever of the two other globals are set, and an answer."""
    length = rng.randrange(4)
    chain = [machine.alloc(NODE_SIZE) for _ in range(length)]
    single = machine.alloc(0x40) if rng.randrange(2) else 0
    table = machine.alloc(0x40) if rng.randrange(2) else 0
    return {"chain": chain, "tails": [_u32(node) for node in chain[1:]] + [0],
            "single": _u32(single), "table": _u32(table),
            "free_answer": rng.choice((0, 1, 0x2A00_0007, 0xFFFF))}


def fixed_cases(machine):
    """One case per shape worth pinning."""
    answer = 0x2A00_0007

    def chain_of(length, **overrides):
        nodes = [machine.alloc(NODE_SIZE) for _ in range(length)]
        case = {"chain": nodes, "tails": [_u32(node) for node in nodes[1:]] + [0],
                "single": 0, "table": 0, "free_answer": answer}
        case.update(overrides)
        return case

    single = machine.alloc(0x40)
    table = machine.alloc(0x40)
    return [
        chain_of(0),                                                    # nothing set: no free at all
        chain_of(1),                                                   # a list of one node
        chain_of(3),                                                   # a whole list to walk
        {"chain": [], "tails": [], "single": single, "table": 0, "free_answer": answer},
        {"chain": [], "tails": [], "single": 0, "table": table, "free_answer": answer},
        chain_of(2, single=single, table=table),                        # all three at once
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=20261222)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    fixed = fixed_cases(machine)
    cases = list(fixed)
    rng = random.Random(args.seed)
    while len(cases) < args.count:
        cases.append(make_case(machine, rng))

    for index, case in enumerate(cases):
        try:
            diffs = attempt(machine, rig, case)
        except SystemExit as stop:
            raise SystemExit(f"case {index}: {stop}") from None
        if diffs:
            raise SystemExit(f"case {index}: {'; '.join(diffs)}")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} palshift_free ({len(fixed)} of them fixed)")

    if not args.mutation_check:
        return

    uncaught = []
    for name, reason in MUTATIONS.items():
        caught_at = None
        for index, case in enumerate(cases[:len(fixed)]):
            problem = mutated_check(machine, rig, case, name)
            if problem is not None:
                caught_at = f"fixed case {index} ({reason}): {problem}"
                break
        if caught_at is None:
            uncaught.append(name)
            print(f"NOT caught {name}: {reason}")
        else:
            print(f"caught {name}: {caught_at[:200]}")

    if uncaught:
        raise SystemExit("mutations not caught: " + ", ".join(uncaught))


if __name__ == "__main__":
    main()