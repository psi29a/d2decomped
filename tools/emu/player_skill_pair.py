# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005801e0 (player_skill_pair) in stock game.exe 1.14d.

    cd tools/emu && ./.venv/bin/python player_skill_pair.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005801e0

FUN_005801e0 fills four dwords of a record ESI was handed — the right skill's node id at `[ESI]`,
the left's at `[ESI+4]`, a word behind each skill list entry at `[ESI+8]` and `[ESI+0xc]` — from
the two hands of one unit. EBX is that unit, and both lookups take it: the entry's own `PUSH EBX`
is FUN_00620190's argument and FUN_006201D0 gets its own push for the same reason, each popping it
with its `RET 4`, so ESI, EDI, EBX and the stack come back as they went in.

A lookup that answers 0 leaves that side's pair at 0 and -1: `[ESI+4]`/`[ESI+0xc]` for the left and
`[ESI]`/`[ESI+8]` for the right. Otherwise `FUN_00643AD0(entry)` — a skill list entry's `+0x34` —
fills the entry word, and `FUN_00643CE0(entry, FILE_WORD, line)` — that entry's `*(short *)node[0]`,
names.tsv:3691 — fills the node id, the left with 0x56e and the right with 0x57a. Both are given
the same source-file word at 0x6e17e0, and nothing else of the record moves.

Its only caller is 0x580331 in `FUN_00580310` (player-frontier.md:181), which passes a local buffer
of four dwords in ESI and the unit's object in EDX, then reads the pair back through FUN_0063BDE0.
The record is a player's two skill slots; d2d has no counterpart yet (player-frontier.md).

The oracle plants the record with a pattern under it, an object block for the unit and two skill
list entries with patterns of their own, then hooks the four callees: each records what it was given
and answers a word of its own, the id lookups keyed by the entry they are asked about and the node
ids keyed by the line. It compares those calls in order, every planted block afterwards — so a word
that landed in another slot shows — and the nine registers at the return. Twelve bends of
`--mutation-check` each move one decision, and each of them is caught by a fixed case:
`the_null_tests_are_inverted`, `the_right_null_test_is_inverted`,
`the_left_node_id_goes_to_another_slot`, `the_right_node_id_goes_to_another_slot`,
`the_missing_side_keeps_what_was_there`, `the_zero_and_minus_one_trade_slots`,
`the_two_sides_trade_their_lines`, `the_file_word_is_another_one`,
`the_left_entry_is_not_asked_for_its_id`, `the_right_pair_needs_no_lookup_when_the_left_one_is_null`,
`the_entry_word_keeps_the_entry_itself` and `the_right_block_comes_first`.

The four callees are stubbed, so their own bodies — the entry's `+0x34`, the node's first pointer,
the assert lines they raise on a null argument — are traced rather than run here; that leaves ECX
and EDX untouched across them, which is this function's own doing and nothing of theirs.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import x86_const

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5801E0

WORDS = 0                        # no stack word of its own; it ends on a bare RET
RECORD_SIZE = 0x14               # the four dwords and one below them, to see an offset land wrong
BLOCK_SIZE = 16                  # the object and each skill list entry

LEFT_SKILL = 0x620190            # left_skill(EBX): FUN_00643930 of that object's +0xa8
RIGHT_SKILL = 0x6201D0           # and FUN_00643960 for the right hand (names.tsv:3325)
ENTRY_ID = 0x643AD0              # a skill list entry's +0x34; names.tsv has no row for it
NODE_ID = 0x643CE0               # skill_node_id(node, file, line), RET 0xc (names.tsv:3691)

FILE_WORD = 0x6E17E0             # the source-file word both node-id calls are given
LEFT_LINE = 0x56E                # and the line each of them names
RIGHT_LINE = 0x57A

RECORD_PATTERN = 0xD2D5_BEEF     # a pattern per block, so a write outside the pair shows
OBJECT_PATTERN = 0x5A11C0DE
ENTRY_PATTERNS = (0xFACE_0000, 0xC0DE_FACE)
UNKNOWN_ID = 0xDEAD_BEEF         # what an answer table with no word for it answers
LIMIT = 2000

LEFT_INDEX, RIGHT_INDEX = 1, 2   # which planted entry a side's lookup answers with; 0 is null
RIGHT_NODE_ID, LEFT_NODE_ID = 0x0, 0x4      # where those two node ids land in the record
ENTRY_WORD_SLOTS = (0xC, 0x8)               # and the two entry words behind them

RECORD_PATTERN_VALUE = 0xD2D5_BEEF
ENTRY_ESP = emu.STACK + emu.STACK_SIZE - 0x1000 - 4 * (1 + WORDS)   # its return word, no stack word
FINAL_ESP = ENTRY_ESP + 4                   # and a bare RET pops nothing but that
KEEP = {"eax": 0xA11FA11F, "ebx": 0xEB3EB3EB, "ecx": 0xC0FFEE00, "edx": 0xD12ED12E,
        "esi": 0xE51E51E5, "edi": 0xED1ED1ED, "ebp": 0xBB11BB11}
REGISTERS = {name: getattr(x86_const, f"UC_X86_REG_{name.upper()}") for name in
             ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp", "esp", "eip")}


def pattern_image(pattern, size):
    """A planted block: that pattern in every word of it."""
    image = bytearray()
    for offset in range(0, size, 4):
        image += ((pattern + offset * 7) & 0xFFFFFFFF).to_bytes(4, "little")
    return bytes(image)


class World:
    """Plants the record, the object and the two entries; keeps each block's own image."""

    def __init__(self, machine):
        self.machine = machine

    def plant(self, spec):
        left_side, right_side, left_id, right_id, left_answer, right_answer = spec
        machine = self.machine
        images = {}

        def plant_block(pattern, size):
            address = machine.alloc(size)
            image = pattern_image(pattern, size)
            machine.mu.mem_write(address, image)
            images[address] = bytearray(image)
            return address

        record = plant_block(RECORD_PATTERN_VALUE, RECORD_SIZE)
        object_block = plant_block(OBJECT_PATTERN, BLOCK_SIZE)
        entries = (0, plant_block(ENTRY_PATTERNS[0], BLOCK_SIZE), plant_block(ENTRY_PATTERNS[1], BLOCK_SIZE))
        return {"record": record, "object": object_block, "entries": entries,
                "left_node": entries[left_side], "right_node": entries[right_side],
                "ids": {entries[LEFT_INDEX]: left_id & 0xFFFFFFFF,
                        entries[RIGHT_INDEX]: right_id & 0xFFFFFFFF},
                "node_ids": {LEFT_LINE: left_answer & 0xFFFFFFFF,
                             RIGHT_LINE: right_answer & 0xFFFFFFFF},
                "images": images}


def sides_of(case, bend):
    """The two blocks in the order they run, each with its slots and the words it answers."""
    left = {"name": "left", "lookup": LEFT_SKILL, "node": case["left_node"], "line": LEFT_LINE,
            "id_slot": ENTRY_WORD_SLOTS[0], "node_slot": LEFT_NODE_ID}
    right = {"name": "right", "lookup": RIGHT_SKILL, "node": case["right_node"], "line": RIGHT_LINE,
             "id_slot": ENTRY_WORD_SLOTS[1], "node_slot": RIGHT_NODE_ID}
    return [right, left] if bend == "the_right_block_comes_first" else [left, right]


def answer(table, key):
    """A word from an answer table; UNKNOWN_ID stands where the case has no answer for that key."""
    return table.get(key, UNKNOWN_ID)


def node_slot_of(side, bend):
    """Where that side's node id lands; two bends move theirs to another slot."""
    if side["name"] == "left" and bend == "the_left_node_id_goes_to_another_slot":
        return ENTRY_WORD_SLOTS[1]
    if side["name"] == "right" and bend == "the_right_node_id_goes_to_another_slot":
        return LEFT_NODE_ID
    return side["node_slot"]


def expected_of(case, bend=None):
    """What the call leaves: its calls in order with what each was given, and the nine registers."""
    images = {address: bytearray(image) for address, image in case["images"].items()}
    record = case["record"]
    events = []
    eax = KEEP["eax"]

    for side in sides_of(case, bend):
        if side["name"] == "right" and not case["left_node"] \
                and bend == "the_right_pair_needs_no_lookup_when_the_left_one_is_null":
            continue
        events.append(("lookup", (case["object"],), side["lookup"]))
        null = not side["node"] or (side["name"] == "left" and bend == "the_null_tests_are_inverted") \
            or (side["name"] == "right" and bend == "the_right_null_test_is_inverted")
        if null:
            # A side whose lookup answered 0 keeps a zero node id and -1 behind its entry, or the
            # two the other way about; dropping that leaves whatever the pattern put there.
            zero, minus_one = (-1, 0) if bend == "the_zero_and_minus_one_trade_slots" else (0, -1)
            if bend != "the_missing_side_keeps_what_was_there":
                images[record][side["node_slot"]:side["node_slot"] + 4] = (zero & 0xFFFFFFFF).to_bytes(4, "little")
                images[record][side["id_slot"]:side["id_slot"] + 4] = (minus_one & 0xFFFFFFFF).to_bytes(4, "little")
            eax = side["node"]
            continue

        asked_for_id = not (side["name"] == "left" and bend == "the_left_entry_is_not_asked_for_its_id")
        if asked_for_id:
            events.append(("id", (side["node"],), ENTRY_ID))
            entry_word = answer(case["ids"], side["node"])
            stored = side["node"] if bend == "the_entry_word_keeps_the_entry_itself" else entry_word
            images[record][side["id_slot"]:side["id_slot"] + 4] = (stored & 0xFFFFFFFF).to_bytes(4, "little")

        given_line = side["line"] ^ LEFT_LINE ^ RIGHT_LINE if bend == "the_two_sides_trade_their_lines" \
            else side["line"]
        file_word = FILE_WORD + 4 if bend == "the_file_word_is_another_one" else FILE_WORD
        events.append(("node id", (side["node"], file_word, given_line), NODE_ID))
        node_id = answer(case["node_ids"], given_line)
        at = node_slot_of(side, bend)
        images[record][at:at + 4] = (node_id & 0xFFFFFFFF).to_bytes(4, "little")
        eax = node_id

    return (events, images, registers_of(eax, case))


def registers_of(eax, case):
    """The nine registers at the return: EBX and ESI carry their incoming words and EAX the last
    answer, and nothing else of them moves."""
    registers = dict(KEEP)
    registers.update({"eax": eax & 0xFFFFFFFF, "ebx": case["object"], "esi": case["record"],
                      "esp": FINAL_ESP, "eip": emu.RET_MAGIC})
    return registers


class Rig:
    """Hooks the four callees; each records what it was given and answers a word of its own."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = None
        machine.hook(LEFT_SKILL, lambda m: self.on_lookup(m, "left"), 1)
        machine.hook(RIGHT_SKILL, lambda m: self.on_lookup(m, "right"), 1)
        machine.hook(ENTRY_ID, self.on_entry_id, 1)
        machine.hook(NODE_ID, self.on_node_id, 3)

    def begin(self, case):
        self.events = []
        self.case = case

    def on_lookup(self, machine, side):
        """A hand's lookup: the object it was asked about."""
        self.events.append(("lookup", (machine.arg(0),)))
        return self.case[f"{side}_node"]

    def on_entry_id(self, machine):
        """The entry's id lookup, by the entry it was asked about."""
        node = machine.arg(0)                    # that call is a stdcall: PUSH EDI before it
        self.events.append(("id", (node,)))
        return answer(self.case["ids"], node)

    def on_node_id(self, machine):
        """The node id call: its entry, its source-file word and its line."""
        given = tuple(machine.arg(i) for i in range(3))
        self.events.append(("node id", given))
        return answer(self.case["node_ids"], given[2])


def blocks(case):
    """Every planted block: the record, the object and the two entries."""
    watched = [("the record", case["record"], RECORD_SIZE), ("the object", case["object"], BLOCK_SIZE)]
    watched += [(f"entry {name}", address, BLOCK_SIZE) for name, address in
                zip(("left", "right"), case["entries"][LEFT_INDEX:])]
    return watched


def given_of_call(event):
    """What a call was: its name and the words it was handed. The model's own address goes with it."""
    return (event[0], tuple(event[1]))


def describe(event):
    """One recorded call as words a reader can compare."""
    label, given = event[0], event[1]
    if label == "lookup":
        return f"the lookup with {given[0]:#x}"
    if label == "id":
        return f"the id lookup with ECX {given[0]:#x}"
    return f"the node id call with entry {given[0]:#x}, file {given[1]:#x} and line {given[2]:#x}"


def compare(case, rig, expectation, got):
    """Every observable that differs: its calls, what each block holds and the registers."""
    events, images, registers = expectation
    if got["fault"]:
        return [f"the call faults: {got['fault'][:120]}"]
    diffs = []
    for index, (got_event, want_event) in enumerate(zip(rig.events, events, strict=False)):
        if given_of_call(got_event) != given_of_call(want_event):
            diffs.append(f"the {index + 1}th call is {describe(got_event)}, want {describe(want_event)}")
    if len(rig.events) != len(events):
        diffs.append(f"{len(rig.events)} calls recorded, {len(events)} expected")
    for name, address, _size in blocks(case):
        if got["memory"][name] != bytes(images[address]):
            diffs.append(f"{name} changed at the end of the call")
    for name, value in registers.items():
        if got[name] != value:
            diffs.append(f"{name.upper()} came back {got[name]:#010x}, want {value:#010x}")
    return diffs


def run(machine, case):
    """One call with the record and the unit; what the blocks and the registers hold after it."""
    incoming = {**KEEP, "ebx": case["object"], "esi": case["record"]}
    try:
        machine.call(FUNC, limit=LIMIT, regs=incoming)
    except RuntimeError as fault:
        return {"fault": str(fault), "memory": {}}
    got = {name: machine.mu.reg_read(register) for name, register in REGISTERS.items()}
    got["memory"] = {name: machine.read(address, size) for name, address, size in blocks(case)}
    got["fault"] = ""
    return got


def attempt(world, rig, machine, spec, bend=None):
    """Plant, work out the model's expectation and run the real thing."""
    case = world.plant(spec)
    rig.begin(case)
    got = run(machine, case)
    events, images, registers = expected_of(case, bend)
    return compare(case, rig, (events, images, registers), got)


def mutated_check(world, rig, machine, spec, bend):
    """One bent expectation against the real function; None when it matches."""
    diffs = attempt(world, rig, machine, spec, bend)
    return "; ".join(diffs) if diffs else None


MUTATIONS = {
    "the_null_tests_are_inverted": "a lookup that answers 0 takes the storing path and a real one the other",
    "the_right_null_test_is_inverted": "the right hand's null test reads the other way about",
    "the_left_node_id_goes_to_another_slot": "the left node id lands at +0x8 rather than +0x4",
    "the_right_node_id_goes_to_another_slot": "the right node id lands at +0x4 rather than +0x0",
    "the_missing_side_keeps_what_was_there": "a side whose lookup answered 0 leaves its pair untouched",
    "the_zero_and_minus_one_trade_slots": "the missing side's zero lands where the -1 belongs and back",
    "the_two_sides_trade_their_lines": "each node id call is given the other side's line",
    "the_file_word_is_another_one": "the node id calls are given another source-file word",
    "the_left_entry_is_not_asked_for_its_id": "the left entry never goes to the id lookup",
    "the_right_pair_needs_no_lookup_when_the_left_one_is_null": "the right hand is left out once the left one is null",
    "the_entry_word_keeps_the_entry_itself": "that word keeps the entry pointer rather than that call's answer",
    "the_right_block_comes_first": "the right hand runs before the left one",
}


def make_case(rng):
    """Each side answers 0 or one of the two planted entries; every answer word its own."""
    return [rng.choice([0, LEFT_INDEX, RIGHT_INDEX]), rng.choice([0, LEFT_INDEX, RIGHT_INDEX]),
            rng.choice([0, 1, -1, rng.randrange(1 << 32)]),
            rng.choice([0, 1, -1, rng.randrange(1 << 32)]),
            rng.choice([0, -2, rng.randrange(1 << 16), rng.randrange(1 << 32)]),
            rng.choice([0, -2, rng.randrange(1 << 16), rng.randrange(1 << 32)])]


def fixed_cases():
    """One case per shape: both sides filled, each side missing on its own, neither, and the two
    entries crossed over or shared.

    Each is a plant spec: which planted entry each hand's lookup answers with (0 for null), the word
    that entry's id lookup answers, and the word each line's node id call answers. The record starts
    as a pattern, so a word in another slot shows.
    """
    return [
        (LEFT_INDEX, RIGHT_INDEX, 0x11, 0x22, 0xAAAA_3333, 0x4444_5555),   # both hands filled
        (0, RIGHT_INDEX, 0x33, 0x44, 0x6666_7777, 0x8888_9999),            # the left one missing
        (LEFT_INDEX, 0, 0x55, 0x66, 0xAAAA_BBBB, 0xCCCC_DDDD),             # and the right one
        (0, 0, 0x77, 0x88, 0x1234_5678, 0x9ABC_DEF0),                       # neither of them
        (LEFT_INDEX, LEFT_INDEX, 0x99, 0xAA, 0xBBBB_CCCC, 0xDDDD_EEEE),    # one entry in both hands
        (RIGHT_INDEX, LEFT_INDEX, 0xBB, 0xCC, 0x0F00_F00F, 0xF0F0_0FF0),   # the entries crossed over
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
    world = World(machine)
    rig = Rig(machine)
    fixed = fixed_cases()
    cases = list(fixed)
    rng = random.Random(args.seed)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    missing = 0
    for index, spec in enumerate(cases):
        try:
            diffs = attempt(world, rig, machine, spec)
        except SystemExit as stop:
            raise SystemExit(f"case {index}: {stop}") from None
        missing += int(0 in (spec[0], spec[1]))
        if diffs:
            raise SystemExit(f"case {index}: {'; '.join(diffs)}")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} player_skill_pair "
          f"({len(fixed)} of them fixed, {missing} with a side that came back null)")

    if not args.mutation_check:
        return

    uncaught = []
    for name, reason in MUTATIONS.items():
        caught_at = None
        for index, spec in enumerate(cases[:len(fixed)]):
            problem = mutated_check(world, rig, machine, spec, name)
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