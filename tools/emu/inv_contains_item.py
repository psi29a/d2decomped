# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00557ff0 (inv_contains_item) in stock game.exe 1.14d.

    cd tools/emu && ./.venv/bin/python inv_contains_item.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00557ff0

FUN_00557ff0 answers whether one item is in an inventory: ECX the unit, EDX the item and one
stack word it pops with `RET 4`. The unit's own inventory record sits at `+0x60`
(names.tsv:2540) and a zero there is fatal — the internal-error path pushes its line 0xab4 to
FUN_00408090, which answers with this call site (runtime-support.md), reports that answer beside
the file word at 0x6cc837 through FUN_00408a60 and then leaves through FUN_00681e09, which does
not come back. That test reads `+0x60` only: a nonzero stack word cannot stand in for a record the
unit has not got.

Otherwise a nonzero stack word replaces the inventory that is searched, then `FUN_0063c1E0` runs on
it — an inventory whose `+0` holds the magic 0x1020304 answers its `+0x20`, the cursor item's slot
that `inv_set_cursor_item` writes (names.tsv:3614; read with `Disasm` on 2026-12-22) — and a match
with EDX answers 1 without walking anything. A miss walks the stored items with the trio collision.md documents — `FUN_0063b2C0` the
first node, `FUN_0063dfd0` the item a node carries, `FUN_0063dfa0` the next node — and answers 1 at
the first carried item that is EDX. A walk with no first node answers 0. ESI and EDI are each
pushed before they carry anything and popped at both exits, so they come back holding their
incoming words; EAX carries the answer and nothing else moves.

Seven call sites in six functions reach it (unnamed-frontier.md), among them `FUN_00548f80`, which
asks `inv_contains_item(player, unit, 0)` for a type-4 target (unit-walk-to-checked.md:25). d2d has
no counterpart to this check yet.

The oracle plants the unit block and hooks four callees — the cursor getter and the three walkers —
each recording what it was given and answering a value the case planted, plus the internal-error
reporter and its exit. FUN_00408090 runs as game.exe wrote it, so the address in that report is
measured rather than assumed: it is this call's own site, not the pushed line. A fatal case is
compared by those calls and by the unit block as it was; one that answers is compared by the whole
event stream, the answer and the nine registers at the return. Twelve bends of `--mutation-check`
each move one decision: `the_stack_word_is_ignored`, `the_inventory_test_is_inverted`,
`the_reported_word_is_the_line_rather_than_that_address`, `the_error_path_comes_back_with_one`,
`a_match_at_the_cursor_also_walks`, `the_cursor_test_is_skipped`, `an_empty_chain_answers_one`,
`the_walk_stops_after_the_first_node`, `a_matching_node_advances_first`,
`the_item_test_and_the_next_call_swap_places`, `a_node_without_a_successor_is_not_tested` and
`esi_and_edi_come_back_with_the_walked_pointers`. The four callees are stubbed, so their own bodies
are traced rather than run here.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import x86_const

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x557FF0

WORDS = 1                        # one stack word, and the callee's `RET 4` pops it again
UNIT_SIZE = 0x80                 # the only word of the unit this function reads is +0x60
INVENTORY_WORD = 0x60            # the unit's inventory record

CURSOR_GETTER = 0x63C1E0         # an inventory's cursor item; nstack 1 (`RET 4`)
FIRST_NODE = 0x63B2C0            # the first stored-item node of that inventory; nstack 1
TO_ITEM = 0x63DFD0               # the item a node carries; nstack 1
NEXT_NODE = 0x63DFA0             # the next node; nstack 1

REPORTER = 0x408A60              # the internal-error report: a file word and an address
FATAL_EXIT = 0x681E09            # which does not return

FILE_WORD = 0x6CC837             # the empty string beside it, as elsewhere on this path
LINE_WORD = 0xAB4                # this function's own line, pushed and then unread
RETURN_SITE = 0x558008           # the address FUN_00408090 hands back for that path; measured
LIMIT = 4000                     # no chain is long enough to need more than this

ENTRY_ESP = emu.STACK + emu.STACK_SIZE - 0x1000     # the pushed stack word sits here
FINAL_ESP = ENTRY_ESP                               # its `RET 4` pops that word again
KEEP = {"eax": 0xA11FA11F, "ebx": 0xEB3EB3EB, "ecx": 0xC0FFEE00, "edx": 0xD12ED12E,
        "esi": 0xE51E51E5, "edi": 0xED1ED1ED, "ebp": 0xBB11BB11}
REGISTERS = {name: getattr(x86_const, f"UC_X86_REG_{name.upper()}") for name in
             ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp", "esp", "eip")}


class Fatal(Exception):
    """Raised inside the FUN_00681E09 hook, from which the real code does not come back."""

    def __init__(self, word):
        super().__init__(f"the check ended inside the fatal exit at {word:#x}")
        self.word = word


def pattern_image(pattern, size):
    """A planted block: that pattern in every word of it, and no zero byte anywhere."""
    image = bytearray()
    for offset in range(0, size + 3, 4):
        word = ((pattern + offset * 11) & 0x7FFF_FFFF | 0x8000_0000 | 0x0101_0101) & 0xFFFF_FFFF
        image += word.to_bytes(4, "little")
    return bytes(image[:size])


class World:
    """Plants the unit block and keeps its image."""

    def __init__(self, machine):
        self.machine = machine

    def plant(self, spec):
        inventory, chain, cursor_item, override, item = spec
        machine = self.machine
        unit = machine.alloc(UNIT_SIZE)
        image = bytearray(pattern_image(0xD2D5_0000, UNIT_SIZE))
        image[INVENTORY_WORD:INVENTORY_WORD + 4] = (inventory & 0xFFFFFFFF).to_bytes(4, "little")
        machine.mu.mem_write(unit, bytes(image))
        return {"unit": unit, "inventory": inventory, "chain": list(chain),
                "cursor_item": cursor_item, "override": override, "item": item,
                "stack_word": override & 0xFFFFFFFF, "images": {unit: image}}


class Rig:
    """Hooks the four callees of the answer path and the two of its error path."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.answers = {}
        machine.hook(CURSOR_GETTER, self.on_cursor, 1)
        machine.hook(FIRST_NODE, self.on_first, 1)
        machine.hook(TO_ITEM, self.on_item, 1)
        machine.hook(NEXT_NODE, self.on_next, 1)
        machine.hook(REPORTER, self.on_report, 0)
        machine.hook(FATAL_EXIT, self.on_exit, 0)

    def begin(self, case):
        """Start a case: every hooked call answers what that case planted."""
        self.events = []
        chain = case["chain"]
        answers = {CURSOR_GETTER: case["cursor_item"], FIRST_NODE: 0,
                   "first_answer": chain[0][0] if chain else 0}
        for index, (node, carried) in enumerate(chain):
            answers[f"item:{node}"] = carried
            answers[f"next:{node}"] = chain[index + 1][0] if index + 1 < len(chain) else 0
        answers["first_answer"] = chain[0][0] if chain else 0
        self.answers = answers

    def on_cursor(self, machine):
        self.events.append(("cursor", machine.arg(0) & 0xFFFFFFFF))
        return self.answers[CURSOR_GETTER]

    def on_first(self, machine):
        self.events.append(("first", machine.arg(0) & 0xFFFFFFFF))
        return self.answers["first_answer"]

    def on_item(self, machine):
        node = machine.arg(0) & 0xFFFFFFFF
        self.events.append(("item", node))
        return self.answers.get(f"item:{node}", 0)

    def on_next(self, machine):
        node = machine.arg(0) & 0xFFFFFFFF
        self.events.append(("next", node))
        return self.answers.get(f"next:{node}", 0)

    def on_report(self, machine):
        """The internal-error report: the file word and the address beside it."""
        self.events.append(("report", (machine.arg(0), machine.arg(1))))
        return 0

    def on_exit(self, machine):
        """The fatal exit, which the real code does not come back from."""
        self.events.append(("exit", (machine.arg(0),)))
        raise Fatal(machine.arg(0))


def expected_of(case, bend=None):
    """What the call leaves: its calls in order and the answer it comes back with."""
    # A stack word of 0 asks for the unit's own record; any other word is that inventory.
    inventory = case["inventory"]
    searched = inventory if bend == "the_stack_word_is_ignored" or not case["stack_word"] \
        else case["stack_word"]
    if bend == "the_inventory_test_is_inverted":
        fatal = bool(inventory)
    else:
        fatal = not inventory
    events = []

    if fatal:
        reported = LINE_WORD if bend == "the_reported_word_is_the_line_rather_than_that_address" \
            else RETURN_SITE
        events.append(("report", (FILE_WORD, reported)))
        if bend == "the_error_path_comes_back_with_one":
            return (events, registers_of(case, bend, 1))
        events.append(("exit", (-1 & 0xFFFFFFFF,)))
        return (events, None)

    item = case["item"]
    chain = case["chain"]
    at_cursor = case["cursor_item"] == item
    events.append(("cursor", searched))
    # A match at the cursor answers 1 and walks nothing; a miss walks the stored items, and a record
    # with none has no first node to walk.
    if at_cursor and bend != "the_cursor_test_is_skipped" \
            and bend != "a_match_at_the_cursor_also_walks":
        return (events, registers_of(case, bend, 1))
    events.append(("first", searched))
    stop = len(chain) if bend != "the_walk_stops_after_the_first_node" else min(len(chain), 1)
    for index in range(stop):
        node, carried = chain[index]
        matches = carried == item
        last_of_chain = index + 1 >= len(chain)
        tested_later = (bend == "a_node_without_a_successor_is_not_tested" and last_of_chain
                        and not bend == "the_item_test_and_the_next_call_swap_places")
        advanced_first = (bend == "a_matching_node_advances_first" or
                          bend == "the_item_test_and_the_next_call_swap_places")
        if advanced_first:
            events.append(("next", node))
            if matches and not tested_later:
                return (events, registers_of(case, bend, 1))
        else:
            events.append(("item", node))
            if matches and not tested_later:
                return (events, registers_of(case, bend, 1))
            # A node that is not the item is asked what comes after it, and a last one answers none.
            events.append(("next", node))
    # A record whose walk has no first node answers what the walk of it answers.
    answer = 0 if chain or bend != "an_empty_chain_answers_one" else 1
    return (events, registers_of(case, bend, answer))


def registers_of(case, bend, answer):
    """The nine registers at the return: the answer in EAX and every incoming word back.

    ESI and EDI are each pushed before they carry anything, so both exits pop the caller's own
    words back over what this call left there.
    """
    registers = dict(KEEP)
    if bend == "esi_and_edi_come_back_with_the_walked_pointers":
        registers["esi"] = case["chain"][0][0] if case["chain"] else case["inventory"]
        registers["edi"] = case["item"]
    # ECX and EDX carry their incoming words to the return on both paths.
    registers.update({"ecx": case["unit"], "edx": case["item"], "eax": answer,
                      "esp": FINAL_ESP, "eip": emu.RET_MAGIC})
    return registers


def describe(event):
    """One recorded call as words a reader can compare."""
    label, given = event[0], event[1]
    words = given if isinstance(given, tuple) else (given,)
    return f"{label} with {', '.join(f'{word:#x}' for word in words)}"


def compare(case, rig, expectation, got):
    """Every observable that differs: its calls in order, the unit block and the registers."""
    events, registers = expectation
    fatal_path = bool(events) and events[-1][0] == "exit"
    if got["fault"]:
        return [f"the call faults: {got['fault'][:120]}"]
    if bool(got["fatal"]) != fatal_path:
        found = f"{got['fatal']:#x}" if got["fatal"] is not None else "none at all"
        diffs = [f"the call ended inside the fatal exit at {found}, on a path that "
                 f"{'answers' if got['fatal'] else 'walks'} instead"]
    else:
        diffs = []
    for index, (got_event, want_event) in enumerate(zip(rig.events, events, strict=False)):
        if tuple(got_event) != tuple(want_event):
            diffs.append(f"call {index + 1} is {describe(got_event)}, want {describe(want_event)}")
    if len(rig.events) != len(events):
        diffs.append(f"{len(rig.events)} calls recorded, {len(events)} expected")
    # This function writes nothing into the unit; every path leaves it as it was planted.
    if got["unit"] != bytes(case["images"][case["unit"]]):
        diffs.append("the unit changed at the end of the call")
    if not got["fatal"]:
        for name, value in registers.items():
            if got[name] != value:
                diffs.append(f"{name.upper()} came back {got[name]:#010x}, want {value:#010x}")
    return diffs


def run(machine, case):
    """One call over its unit; the unit afterwards and what happened inside it."""
    try:
        incoming = {name: KEEP[name] for name in ("eax", "ebx", "esi", "edi", "ebp")}
        incoming.update({"ecx": case["unit"], "edx": case["item"]})
        machine.call(FUNC, case["stack_word"], limit=LIMIT, regs=incoming)
    except Fatal as stop:
        # The error path ends inside the exit that does not return, so there are no registers.
        unit = machine.read(case["unit"], UNIT_SIZE)
        return {"fault": "", "fatal": stop.word, "unit": unit}
    except RuntimeError as stop:
        return {"fault": str(stop), "fatal": None, "unit": b""}
    got = {name: machine.mu.reg_read(register) for name, register in REGISTERS.items()}
    got["unit"] = machine.read(case["unit"], UNIT_SIZE)
    got.update({"fault": "", "fatal": None})
    return got


def attempt(world, rig, machine, spec, bend=None):
    """Plant, work out the model's expectation and run the real thing."""
    case = world.plant(spec)
    events, registers = expected_of(case, bend)
    rig.begin(case)
    got = run(machine, case)
    return compare(case, rig, (events, registers), got)


def mutated_check(world, rig, machine, spec, bend):
    """One bent expectation against the real function; None when it matches."""
    diffs = attempt(world, rig, machine, spec, bend)
    return "; ".join(diffs) if diffs else None


MUTATIONS = {
    "the_stack_word_is_ignored": "a stack word naming another inventory is not searched",
    "the_inventory_test_is_inverted": "a unit with no record walks and one with a record is fatal",
    "the_reported_word_is_the_line_rather_than_that_address": "the report carries this line rather than that call's address",
    "the_error_path_comes_back_with_one": "the fatal exit answers 1 instead of not returning",
    "a_match_at_the_cursor_also_walks": "an item found at the cursor walks the stored items too",
    "the_cursor_test_is_skipped": "the cursor's own answer is never compared with the item",
    "an_empty_chain_answers_one": "a record whose walk has no first node answers 1",
    "the_walk_stops_after_the_first_node": "the walk tests only its first node and stops",
    "a_matching_node_advances_first": "a matching node is advanced past before the answer",
    "the_item_test_and_the_next_call_swap_places": "each node is advanced past before its item is read",
    "a_node_without_a_successor_is_not_tested": "a node with nothing after it never has its item compared",
    "esi_and_edi_come_back_with_the_walked_pointers": "ESI and EDI come back holding what the walk left",
}


def make_case(rng):
    """A chain of any length, an item that is in it or not, and a record or none."""
    length = rng.choice([0, 1, 2, 3, 5, rng.randrange(6)])
    nodes = [rng.randrange(0x1000_0000, 0x7F00_0000) // 8 * 8 + 8 * index for index in range(length)]
    # Small ids too: an item that reads as 0 is not the one asked for unless it is planted so.
    carried = [rng.choice([rng.randrange(0x1000, 0xF000_0000), rng.randrange(1, 0x40)])
               for _ in range(length)]
    target = rng.randrange(0x1000, 0xF000_0000)
    chain = list(zip(nodes, carried))
    if chain and rng.random() < 0.6:
        index = rng.randrange(len(chain))
        chain[index] = (chain[index][0], target)          # the item asked for is in this record
    cursor = target if rng.random() < 0.5 else rng.randrange(0x1000, 0xF000_0000)
    inventory = 0 if rng.random() < 0.25 else rng.randrange(0x1000_0000, 0x7F00_0000) // 4 * 4
    word = inventory if rng.random() < 0.4 \
        else (rng.randrange(0x1000_0000, 0x7F00_0000) // 4 * 4 or 4)   # a stack word of 0 is none
    return (inventory, chain, cursor, word, target)


def fixed_cases():
    """One case per path and per interesting chain.

    Each is a plant spec: the unit's own record at +0x60, the stored items it holds as (node, item)
    pairs, what the cursor getter answers and the stack word — 0 asks for the unit's own record and
    any other value names that inventory. The last word of the spec is the item asked for.
    """
    first = (0x1234_5678, 0xAAAA_0001)
    second = (0x2345_6780, 0xBBBB_0002)
    third = (0x3456_7898, 0xCCCC_0003)
    return [
        (0, [first, second], 0x9999_0009, 0x4444_0004, 0xDDDD_0005),   # no record and a word: fatal
        (0x1111_2222, [], 0xAAAA_0001, 0x3333_0006, 0xAAAA_0001),         # at the cursor, no walk
        (0x1111_2222, [], 0x8888_0008, 0x3333_0006, 0xAAAA_0001),         # a miss and no chain
        (0x1111_2222, [first], third[1], 0x3333_0006, third[1]),          # the only node matches
        (0x1111_2222, [first, second], 0x8888_0008, 0x4444_0004, second[1]),   # a match at the end
        (0x5555_6666, [first, second, third], 0x7777_0007, 0, third[1]),  # three, and the stack word 0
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
    cases = list(fixed_cases())
    rng = random.Random(args.seed)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    fatal_cases = 0
    for index, spec in enumerate(cases):
        try:
            diffs = attempt(world, rig, machine, spec)
        except SystemExit as stop:
            raise SystemExit(f"case {index}: {stop}") from None
        fatal_cases += int(spec[0] == 0)
        if diffs:
            raise SystemExit(f"case {index}: {'; '.join(diffs)}")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} inv_contains_item "
          f"({len(fixed_cases())} of them fixed, {fatal_cases} on the fatal path)")

    if not args.mutation_check:
        return

    uncaught = []
    for name, reason in MUTATIONS.items():
        caught_at = None
        for index, spec in enumerate(cases[:len(fixed_cases())]):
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