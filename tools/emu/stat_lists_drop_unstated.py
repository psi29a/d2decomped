# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00627540 (stat_lists_drop_unstated) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python stat_lists_drop_unstated.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00627540

FUN_00627540 drops the state lists of one unit whose states are gone. One stack
word (the unit, `[EBP+8]`) and `RET 0x4`; two call sites, `0x57f33d` in
`FUN_0057f330` and `0x5a659a` in `FUN_005a6520` (XrefsTo 2026-12-22). A null unit
does nothing, so does a unit whose stat block at `+0x5c` is missing and one whose
block lacks bit 31 of its `+0x10`.

Past those gates it walks the block's list from `+0x3c`, keeping its last node in
`+0x40`. At each node it reads the next link at `+0x2c` *before* either call,
passes that node over when its kind at `+8` is 4 or its `+0x10` carries any of
0x181, and otherwise hands the state word at `+0x14` and the unit to
`state_flag_test` (`FUN_0063a4a0`, which takes both words on the stack and pops
them with its `RET 0x8`). An answer of 0 sends the node to `FUN_00626c00` in ECX
unless its own `+0x10` carries bit 31. Both that removal and the protected case
then re-read the block's head, so the walk starts over there; a node the test kept
moves to the next link it read beforehand. `FUN_00626c00` reaches the unlink in
`FUN_006269f0`, which takes the previous link from `+0x30`, the owner from `+0x34`
and re-points that owner's `+0x3c`/`+0x40`. Nothing of this function stores: its
whole effect is the two callees.

The oracle plants fake units, blocks and nodes at those offsets, with each block's
pattern distinct per dword so a word read from beside a real field cannot pass for
it. Both callees are hooked: the state test answers from a per-state table (and may
move a next word when a case asks it to), and the removal performs the unlink
`FUN_006269f0` would, so a walk ends. A model of the body runs on a copy of that
planted memory. Comparables: every call in order with its two words and the whole
memory at that moment, which places each store before or after each call; `EAX` and
`ECX` at the return (`EBX`, `ESI`, `EDI`, `EDX` come back as they went in), `ESP`
and `EIP`. One case holds a protected node whose state is gone, which sends that
walk back to the head for good; its expectation is the cycle of events it repeats,
plus the run leaving the function. Each bend of `--mutation-check` moves one
decision: `kind_four_is_not_a_skip`, `the_flag_mask_drops_the_low_bit`,
`the_state_word_comes_from_another_offset`, `the_next_is_read_after_the_calls`,
`the_walk_does_not_restart_after_a_removal`,
`the_bit_31_node_advances_instead_of_restarting`,
`the_two_words_are_pushed_in_the_other_order`, `the_kind_test_reads_another_offset`,
`the_block_flag_is_another_bit`, `the_list_head_comes_from_another_offset`,
`the_next_link_comes_from_another_offset` and `removal_happens_even_with_bit_31`.
"""
import argparse
import copy
import hashlib
import os
import random
from pathlib import Path

from unicorn import x86_const

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x627540
UNIT_BLOCK_OFFSET = 0x5C          # the unit's stat block
BLOCK_FLAG_OFFSET = 0x10          # the block's flags; bit 31 lets the walk run
BLOCK_LIST_OFFSET = 0x3C          # its first list node
BLOCK_TAIL_OFFSET = 0x40          # and its last one, which a removal re-points too
KIND_OFFSET = 0x8                 # a node's kind; 4 is passed over
NODE_FLAG_OFFSET = 0x10           # a node's flags; 0x181 passes it over, bit 31 keeps it
STATE_OFFSET = 0x14               # the state word handed to the test
NEXT_OFFSET = 0x2C                # a node's next link
PREVIOUS_OFFSET = 0x30            # and its previous one, which the unlink reads
OWNER_OFFSET = 0x34               # the block that owns the node
STATE_TEST = 0x63A4A0             # state_flag_test(unit, state); RET 0x8, two words
REMOVE = 0x626C00                 # removes the node in ECX; cleans no stack word
SLOT_SIZE = 0x80                  # how much of each allocation is planted and watched
KIND_SKIP = 4
FLAG_MASK = 0x181
BLOCK_FLAG = 0x8000_0000
NODE_KEEP_FLAG = 0x8000_0000
REMOVE_ANSWER = 0xDEAD1234        # what the hooked removal hands back
LIMIT = 6000                      # instructions one run may take; a protected node never ends
WALK_CAP = 256                    # how far a modelled walk runs before it is called endless
KEEP = {"ebx": 0xEB3EB3EB, "esi": 0xE51E51E5, "edi": 0xED1ED1ED, "edx": 0xD12ED12E,
        "ecx": 0xC0FFEE00}        # the registers this body leaves as it found them
BASE = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = BASE - 8              # its return word and the unit word sit here on the way in
FINAL_ESP = BASE                  # RET 0x4 pops both
# Inside the walk ESP sits under PUSH EBP, PUSH EBX, PUSH ESI and PUSH EDI (its frame) and,
# while a state test is being called, under that node's two pushed words too.
LOOP_ESP_HIGH = ENTRY_ESP - 16
LOOP_ESP_LOW = ENTRY_ESP - 28
REGISTERS = {name: getattr(x86_const, f"UC_X86_REG_{name.upper()}") for name in
             ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp", "esp", "eip")}


class Mirror:
    """A copy of the planted slots with game.exe's accessors, so a modelled walk can write
    without touching it. The two share `unlink` and `move_next` below."""

    def __init__(self, machine, bases):
        self.images = {base: bytearray(machine.read(base, SLOT_SIZE)) for base in bases}

    def _spot(self, address):
        start = max(found for found in self.images if found <= address)
        return self.images[start], address - start

    def r32(self, address):
        image, offset = self._spot(address)
        return int.from_bytes(image[offset:offset + 4], "little")

    def w32(self, address, value):
        image, offset = self._spot(address)
        image[offset:offset + 4] = (value & 0xFFFFFFFF).to_bytes(4, "little")

    def snapshot(self):
        return tuple(sorted((start, bytes(image)) for start, image in self.images.items()))


def watch(machine, case):
    """The planted slots as game.exe holds them now."""
    return tuple(sorted((base, machine.read(base, SLOT_SIZE)) for base in case["bases"]))


class Rig:
    """Hooks the state test and the removal; records each call and the memory then."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = None
        machine.hook(STATE_TEST, self.on_state_test, 2)
        machine.hook(REMOVE, self.on_remove, 0)

    def begin(self, case):
        self.events = []
        self.case = case

    def on_state_test(self, machine):
        """state_flag_test(unit, state): its two words and the memory at that moment."""
        first, second = machine.arg(0), machine.arg(1)
        self.events.append(("state", first, second, watch(machine, self.case)))
        move_next(machine, self.case, second)
        return self.case["answers"].get(second, 1)

    def on_remove(self, machine):
        """The removal: which node, the head it comes from, the memory then, and the unlink
        FUN_006269f0 performs."""
        node = machine.mu.reg_read(x86_const.UC_X86_REG_ECX)
        head = machine.r32(self.case["block"] + BLOCK_LIST_OFFSET)
        self.events.append(("remove", node, head, watch(machine, self.case)))
        unlink(machine, self.case["block"], node)
        return REMOVE_ANSWER


def move_next(target, case, state):
    """What the hooked state test does beyond answering: a case may move one next word.
    Both the hook and the model call this, so the two cannot disagree about it."""
    if case.get("rewrite_next") is None:
        return
    node = next((each for each in case["nodes"] if target.r32(each + STATE_OFFSET) == state), 0)
    if node:
        target.w32(node + NEXT_OFFSET, case["rewrite_next"])


def unlink(target, block, node):
    """FUN_006269f0's list fixups for one node: its owner's two ends, both neighbours.
    The hook runs it on game.exe and the model on its mirror."""
    following = target.r32(node + NEXT_OFFSET)
    previous = target.r32(node + PREVIOUS_OFFSET)
    if target.r32(block + BLOCK_LIST_OFFSET) == node:
        target.w32(block + BLOCK_LIST_OFFSET, following)
    if target.r32(block + BLOCK_TAIL_OFFSET) == node:
        target.w32(block + BLOCK_TAIL_OFFSET, previous)
    if previous:
        target.w32(previous + NEXT_OFFSET, following)
    if following:
        target.w32(following + PREVIOUS_OFFSET, previous)
    target.w32(node + NEXT_OFFSET, 0)
    target.w32(node + PREVIOUS_OFFSET, 0)


def specification(nodes, unit_flags=True, block_flags=BLOCK_FLAG, rewrite_next=None):
    """A case's shape: which nodes sit in the list and what the gates read."""
    return {"nodes": nodes, "unit_flags": unit_flags, "block_flags": block_flags,
            "rewrite_next": rewrite_next}


class World:
    """Fake units, blocks and nodes; every word a bend could read is planted."""

    def __init__(self, machine):
        self.machine = machine

    def allocate(self):
        base = self.machine.alloc(SLOT_SIZE)
        for offset in range(0, SLOT_SIZE, 4):
            self.machine.w32(base + offset, (base + offset * 7) & 0xFFFFFFFF)
        return base

    def plant(self, spec):
        """Plant the unit, its block and its nodes; return what a model can read."""
        machine = self.machine
        unit = self.allocate()
        block = self.allocate()
        machine.w32(unit + UNIT_BLOCK_OFFSET, block if spec["unit_flags"] else 0)
        machine.w32(block + BLOCK_FLAG_OFFSET, spec["block_flags"])
        nodes = []
        answers = {}
        for each in spec["nodes"]:
            node = self.allocate()
            kind = each.get("kind", 1)
            flags = each.get("flags", 0)
            state = each["state"]
            machine.w32(node + KIND_OFFSET, kind)
            machine.w32(node + NODE_FLAG_OFFSET, flags)
            machine.w32(node + STATE_OFFSET, state)
            machine.w32(node + OWNER_OFFSET, block)
            nodes.append(node)
            answers[state] = each.get("answer", 1)
        for index, node in enumerate(nodes):
            following = nodes[index + 1] if index + 1 < len(nodes) else 0
            previous = nodes[index - 1] if index else 0
            machine.w32(node + NEXT_OFFSET, following)
            machine.w32(node + PREVIOUS_OFFSET, previous)
        head = nodes[0] if nodes else 0
        tail = nodes[-1] if nodes else 0
        machine.w32(block + BLOCK_LIST_OFFSET, head)
        machine.w32(block + BLOCK_TAIL_OFFSET, tail)
        return {"spec": spec, "unit": unit, "block": block, "nodes": nodes, "answers": answers,
                "rewrite_next": spec["rewrite_next"],
                "bases": (unit, block, *nodes), "mirror": Mirror(machine, (unit, block, *nodes))}


FIXED_CASES = [
    # A kept head then two states gone: each removal restarts the walk at that head.
    specification([{"state": 3}, {"state": 5, "answer": 0}, {"state": 7, "answer": 0}]),
    # A node of kind 4 is passed over; the one after it goes.
    specification([{"state": 11, "kind": KIND_SKIP}, {"state": 13, "answer": 0}]),
    # Bit 0 alone passes a node over, so the mask's low bit has to be there.
    specification([{"state": 17, "flags": 0x1}, {"state": 19, "flags": 0x80},
                   {"state": 21, "answer": 0}]),
    # No stat block at all: the unit is the only thing read.
    specification([{"state": 23}], unit_flags=False),
    # A block whose flags carry bit 30 rather than bit 31 never opens the walk.
    specification([{"state": 25}], block_flags=BLOCK_FLAG // 2),
    # The state test moves one node's next word; a walk that reads it after the call loses the rest.
    specification([{"state": 27}, {"state": 29}, {"state": 31}], rewrite_next=0),
    # A protected node whose state is gone restarts the walk at the head for good.
    specification([{"state": 33, "answer": 0, "flags": NODE_KEEP_FLAG}]),
]


def simulate(case, bend=None):
    """One walk on the mirror: its events, the two registers it leaves and, when a node
    restarts the walk for good, the cycle of events it repeats."""
    kind_offset = KIND_OFFSET + 4 if bend == "the_kind_test_reads_another_offset" else KIND_OFFSET
    next_offset = NEXT_OFFSET + 4 if bend == "the_next_link_comes_from_another_offset" else NEXT_OFFSET
    head_offset = BLOCK_LIST_OFFSET + 4 if bend == "the_list_head_comes_from_another_offset" else BLOCK_LIST_OFFSET
    state_offset = STATE_OFFSET + 4 if bend == "the_state_word_comes_from_another_offset" else STATE_OFFSET
    flag_bit = BLOCK_FLAG // 2 if bend == "the_block_flag_is_another_bit" else BLOCK_FLAG
    mask = FLAG_MASK & ~0x1 if bend == "the_flag_mask_drops_the_low_bit" else FLAG_MASK

    memory = case["mirror"]
    unit = case["unit"]
    block = memory.r32(unit + UNIT_BLOCK_OFFSET)
    events = []
    registers = {"eax": unit, "ecx": KEEP["ecx"]}
    seen = {}
    # The gates: a unit without a block, and a block without its bit 31, never walk.
    opens = bool(block) and (memory.r32(block + BLOCK_FLAG_OFFSET) & flag_bit) != 0
    node = memory.r32(block + head_offset) if opens else 0
    steps = 0
    while node and steps < WALK_CAP:
        steps += 1
        signature = (node, memory.snapshot())
        if signature in seen:
            return events, registers, events[seen[signature]:]
        seen[signature] = len(events)
        registers["eax"] = unit                          # MOV EAX,[EBP+8] at the top of each pass
        following = memory.r32(node + next_offset)
        kind = memory.r32(node + kind_offset)
        if bend == "kind_four_is_not_a_skip" and kind == KIND_SKIP:
            kind = 1                                       # that kind no longer passes it over
        flags = memory.r32(node + NODE_FLAG_OFFSET)
        state = memory.r32(node + state_offset)
        gone = False
        answered_zero = False
        tested = kind != KIND_SKIP and not (flags & mask)
        if tested:
            registers["ecx"] = state
            first, second = ((state, unit) if bend == "the_two_words_are_pushed_in_the_other_order"
                             else (unit, state))
            events.append(("state", first, second, memory.snapshot()))
            answer = case["answers"].get(second, 1)       # the hooked test answers on its second word
            registers["eax"] = answer
            move_next(memory, case, second)
            if bend == "the_next_is_read_after_the_calls":
                following = memory.r32(node + next_offset)
            answered_zero = answer == 0
            gone = answer == 0 and (bend == "removal_happens_even_with_bit_31"
                                    or not (flags & NODE_KEEP_FLAG))
            if gone:                                    # the node leaves through FUN_00626c00
                events.append(("remove", node, memory.r32(block + BLOCK_LIST_OFFSET),
                               memory.snapshot()))
                registers["eax"], registers["ecx"] = REMOVE_ANSWER, node
                unlink(memory, block, node)
        # After a state that is gone the walk re-reads the block's head, whether the node left
        # or its own bit 31 kept it; every other step takes the next link read at the top.
        restarts = answered_zero and (gone or (flags & NODE_KEEP_FLAG))
        if gone and bend == "the_walk_does_not_restart_after_a_removal":
            node = following
        elif flags & NODE_KEEP_FLAG and bend == "the_bit_31_node_advances_instead_of_restarting":
            node = following
        elif restarts:
            node = memory.r32(block + head_offset)
        else:
            node = following
    return events, registers, None


MUTATIONS = {
    "kind_four_is_not_a_skip": "a node of kind 4 goes to the state test like any other",
    "the_flag_mask_drops_the_low_bit": "the flag mask is 0x180 rather than 0x181",
    "the_state_word_comes_from_another_offset": "the state word is read one dword further on",
    "the_next_is_read_after_the_calls": "the next link is read after the two calls rather than before",
    "the_walk_does_not_restart_after_a_removal": "a removal moves to the next instead of back to the head",
    "the_bit_31_node_advances_instead_of_restarting": "a protected node moves to its next rather than the head",
    "the_two_words_are_pushed_in_the_other_order": "the state test is given its two words the other way round",
    "the_kind_test_reads_another_offset": "the kind is read one dword further on",
    "the_block_flag_is_another_bit": "the block's bit 30 opens the walk rather than bit 31",
    "the_list_head_comes_from_another_offset": "the list head is read one dword further on",
    "the_next_link_comes_from_another_offset": "the next link is read one dword further on",
    "removal_happens_even_with_bit_31": "a protected node is removed after the test answers 0",
}


def make_case(rng):
    """A random list: two or three nodes, some protected and some of kind 4."""
    nodes = []
    for index in range(rng.randrange(2, 4)):
        each = {"state": 0x100 + 2 * index + rng.randrange(2), "answer": rng.randrange(2)}
        if rng.randrange(4) == 0:
            each["kind"] = KIND_SKIP
        elif rng.randrange(3) == 0:
            each["flags"] = NODE_KEEP_FLAG
        nodes.append(each)
    block_flags = BLOCK_FLAG if rng.randrange(4) else (BLOCK_FLAG // 2 if rng.randrange(2) else 0)
    return specification(nodes, unit_flags=rng.randrange(8) != 0, block_flags=block_flags,
                         rewrite_next=rng.choice([None, None, 0]))


def run(machine, case):
    """One call; the registers it leaves behind."""
    machine.call(FUNC, case["unit"], limit=LIMIT, regs=dict(KEEP))
    return {name: machine.mu.reg_read(register) for name, register in REGISTERS.items()}


def events_diff(got_events, want_events):
    """How two recorded event lists differ; empty when they match."""
    notes = []
    for index, (got, want) in enumerate(zip(got_events, want_events, strict=False)):
        if got != want:
            notes.append(f"the {index + 1}th call is {describe(got)}, want {describe(want)}")
    if len(got_events) != len(want_events):
        notes.append(f"{len(got_events)} calls, want {len(want_events)}")
    return notes


def describe(event):
    """One recorded event as words a reader can compare."""
    if event[0] == "remove":
        return f"a removal of the node at {event[1]:#x} from the head {event[2]:#x}"
    return f"state_flag_test({event[1]:#x}, {event[2]:#x})"


def memory_notes(got, want):
    """How two watched-memory snapshots differ."""
    notes = [f"{start:#x} differs at +{spot:#x}"
             for (start, image_got), (_, image_want) in zip(got, want, strict=True)
             if image_got != image_want
             for spot in [next(index for index, (a, b) in enumerate(zip(image_got, image_want,
                                                                        strict=True)) if a != b)]]
    return notes


def compare(case, rig, want_events, registers, cycle, got):
    """Every observable that differs from the model."""
    diffs = []
    real = [event for event in rig.events]
    if cycle is None:
        for note in events_diff(real, want_events):
            diffs.append(note)
        for index, (event_got, event_want) in enumerate(zip(real, want_events, strict=False)):
            diffs.extend(f"the memory at the {index + 1}th call: {note}"
                         for note in memory_notes(event_got[3], event_want[3]))
        for name, value in registers.items():
            if got[name] != value:
                diffs.append(f"{name.upper()} came back {got[name]:#010x}, want {value:#010x}")
        for name, keep in ((name, value) for name, value in KEEP.items() if name not in registers):
            if got[name] != keep:
                diffs.append(f"{name.upper()} came back {got[name]:#010x}, want {keep:#010x}")
        for name, value in (("ebp", 0), ("esp", FINAL_ESP), ("eip", emu.RET_MAGIC)):
            if got[name] != value:
                diffs.append(f"{name.upper()} came back {got[name]:#010x}, want {value:#010x}")
        return diffs

    # A walk that never ends: what came before its first revisit, then that cycle for as long
    # as the run goes on, and the function never left.
    period = max(len(cycle), 1)
    past = len(real) - len(want_events)
    repeat = list(want_events) + (list(cycle) * (past // period)) + list(cycle)[:max(past, 0) % period]
    diffs.extend(events_diff(real[:len(repeat)], repeat))
    if past < period:
        diffs.append(f"{len(real)} calls in all; the walk repeated its cycle of {len(cycle)} "
                     f"only {max(past, 0)} time(s) past the model's {len(want_events)}")
    if got["eip"] == emu.RET_MAGIC:
        diffs.append("the walk left the function rather than repeating its cycle")
    elif not LOOP_ESP_LOW <= got["esp"] <= LOOP_ESP_HIGH:
        diffs.append(f"ESP came to {got['esp']:#010x} where the walk keeps it between "
                     f"{LOOP_ESP_LOW:#x} and {LOOP_ESP_HIGH:#x}")
    return diffs


def attempt(world, rig, machine, spec, bend=None):
    """Plant a fresh copy, work out the model's expectation and run the real thing."""
    case = world.plant(copy.deepcopy(spec))
    want_events, registers, cycle = simulate(case, bend)
    rig.begin(case)
    got = run(machine, case)
    return compare(case, rig, want_events, registers, cycle, got), cycle is not None


def mutated_check(world, rig, machine, spec, bend):
    """One bent expectation against the real function; None when it matches."""
    diffs, _ = attempt(world, rig, machine, spec, bend)
    return "; ".join(diffs) if diffs else None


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
    specs = list(FIXED_CASES)
    rng = random.Random(args.seed)
    while len(specs) < args.count:
        specs.append(make_case(rng))

    endless = 0
    for index, spec in enumerate(specs):
        try:
            diffs, walked_endless = attempt(world, rig, machine, spec)
        except SystemExit as stop:
            raise SystemExit(f"case {index}: {stop}") from None
        endless += walked_endless
        if diffs:
            raise SystemExit(f"case {index}: {'; '.join(diffs)}")
    print(f"ok: {len(specs)} cases for FUN_{FUNC:08x} stat_lists_drop_unstated "
          f"({len(FIXED_CASES)} of them fixed, {endless} walking forever)")

    if not args.mutation_check:
        return

    uncaught = []
    for name, reason in MUTATIONS.items():
        caught_at = None
        for index, spec in enumerate(specs[:len(FIXED_CASES)]):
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