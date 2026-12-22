# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00504100 (composite_unlink_free) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python composite_unlink_free.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00504100

FUN_00504100 takes one composite out of the list whose head is DAT_0087e838 and
hands it to the debug free. The composite arrives in `ECX` (`MOV ECX,ESI` at the
single call site 0x50425c inside `FUN_005041b0`, XrefsTo 2026-12-22); there is no
stack word and the function ends on a bare `RET`.

It reads previous from `+0xc8` and next from `+0xc4`. A zero previous means this
entry is the head, and then DAT_0087e838 takes next — including when next is also
0, which clears the list. Past that a nonzero next gets previous into its
`+0xc8`, and every path ends with the debug free: `FUN_0040b3c0` with the
composite in `ECX`, `0x6dcc20` in `EDX`, line `0x85a` as its first stack word, a
second word that is 0 on each path by construction (the other link, or a literal
0) and which that callee pops with its own `RET 0x8` (composite-release.md:15). A
nonzero previous means an interior or last entry: the head is left alone, a zero
next writes 0 into the previous one's `+0xc4`, and two nonzero links splice the
neighbours together.

The oracle plants four blocks whose pattern covers every byte, so a write to
another offset shows up; it watches the head word and each block at the moment of
the free, which is what places that store before or after it, and compares the
registers, `ESP` and the block images once the call returns. Each bend of
`--mutation-check` moves one decision: `head_is_not_updated`,
`the_head_store_comes_after_the_free`, `next_previous_is_not_linked`,
`previous_next_is_not_linked`, `middle_next_previous_is_not_linked`,
`the_tail_path_keeps_its_previous_link`, `the_head_store_waits_for_a_next`,
`the_line_word_is_one_higher`, `the_tag_pointer_is_another_word`,
`the_pushed_word_is_the_composite`, `the_gate_reads_the_other_field` and
`the_links_come_from_the_swapped_offsets`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import x86_const

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x504100
LIST_HEAD = 0x87E838                # the list this entry is linked into
NEXT_OFFSET = 0xC4
PREV_OFFSET = 0xC8
FREE = 0x40B3C0                     # the debug free, its own RET 0x8
FREE_WORDS = 2
TAG = 0x6DCC20
OTHER_TAG = 0x6DCC24
LINE = 0x85A
BLOCK = 0x100                       # one fake composite; its links sit at +0xc4 and +0xc8
FREE_ANSWER = 0x0F3F00D             # what the hooked debug free hands back
LIMIT = 200
ENTRY_ESP = emu.STACK + emu.STACK_SIZE - 0x1000 - 4
FINAL_ESP = ENTRY_ESP + 4           # the callee cleans its two words, this function cleans none
KEEP = {"ebx": 0xEB3EB3EB, "esi": 0xE51E51E5, "edi": 0xED1ED1ED}
REGISTERS = {name: getattr(x86_const, f"UC_X86_REG_{name.upper()}") for name in
             ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp", "esp", "eip")}


class Rig:
    """Hooks the debug free; records its inputs and the watched memory at that moment."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.watches = []
        machine.hook(FREE, self.on_free, FREE_WORDS)

    def reset(self, watches):
        self.events = []
        self.watches = list(watches)

    def on_free(self, machine):
        """FUN_0040b3c0: its two stack words plus ECX and EDX, and the memory then."""
        memory = tuple(sorted((address, bytes(machine.read(address, size))) for address, size in self.watches))
        self.events.append({"args": (machine.arg(0), machine.arg(1),
                                     machine.mu.reg_read(x86_const.UC_X86_REG_ECX),
                                     machine.mu.reg_read(x86_const.UC_X86_REG_EDX)),
                            "memory": memory})
        return FREE_ANSWER


def block_pattern(index):
    """A deterministic pattern filling a fake composite; distinct from its neighbours'."""
    return bytes(((index * 0x21 + offset * 3) & 0xFF) for offset in range(BLOCK))


SHAPES = ("middle", "head_with_next", "head_without_next", "tail")


class World:
    """Four fake composites; a case links them by shape."""

    def __init__(self, machine):
        self.machine = machine
        self.blocks = [machine.alloc(BLOCK) for _ in range(4)]
        for index, base in enumerate(self.blocks):
            machine.mu.mem_write(base, block_pattern(index))

    def plant(self, case):
        """Restore the blocks, write this entry's links and the list head.

        Cases share the four blocks, so each one starts from the same memory: an
        earlier case's splice would otherwise already hold the word a bent model
        expects to find missing.
        """
        machine = self.machine
        for index, base in enumerate(self.blocks):
            machine.mu.mem_write(base, block_pattern(index))
        shape = case["shape"]
        composite = self.blocks[case["links"][0]]
        first = self.blocks[case["links"][1]]
        second = self.blocks[(case["links"][1] + 2) % len(self.blocks)]
        head = composite if shape.startswith("head") else second
        next_word = first if shape in ("middle", "head_with_next") else 0
        prev_word = {"middle": second, "tail": first}.get(shape, 0)
        machine.w32(composite + NEXT_OFFSET, next_word)
        machine.w32(composite + PREV_OFFSET, prev_word)
        machine.w32(LIST_HEAD, head)
        planted = [(LIST_HEAD, 4)] + [(base, BLOCK) for base in self.blocks]
        case["composite"] = composite
        case["watched"] = planted
        case["initial"] = tuple(sorted((address, bytes(machine.read(address, size))) for address, size in planted))
        return case


def make_case(rng):
    """A random shape and a random pair of blocks for it."""
    return {"shape": rng.choice(SHAPES), "links": (rng.randrange(4), rng.randrange(4))}


FIXED_CASES = [
    {"shape": "middle", "links": (0, 1)},             # interior: both neighbours present
    {"shape": "head_with_next", "links": (2, 1)},     # the head of a list with an entry behind it
    {"shape": "head_without_next", "links": (1, 0)},  # the only entry: the head clears
    {"shape": "tail", "links": (1, 2)},               # last entry: its previous one ends
]


def expected_of(case, bend=None):
    """The writes and the free this case makes; `bend` moves one decision of the body."""
    next_word = case["neighbour"] if bend != "the_links_come_from_the_swapped_offsets" else case["previous"]
    prev_word = case["previous"] if bend != "the_links_come_from_the_swapped_offsets" else case["neighbour"]
    gate = next_word if bend == "the_gate_reads_the_other_field" else prev_word

    tag = OTHER_TAG if bend == "the_tag_pointer_is_another_word" else TAG
    line = LINE + 1 if bend == "the_line_word_is_one_higher" else LINE
    word = case["composite"] if bend == "the_pushed_word_is_the_composite" else 0

    ops = []
    head_store = ("write", LIST_HEAD, next_word)
    deferred = None

    def free():
        ops.append(("free", (line, word, case["composite"], tag)))

    if gate == 0:
        if next_word != 0 and bend == "head_is_not_updated":
            pass                                    # the head keeps pointing at this entry
        elif next_word == 0 and bend in ("the_head_store_waits_for_a_next", "head_is_not_updated"):
            pass                                    # a head without a next leaves the head set
        elif bend == "the_head_store_comes_after_the_free":
            deferred = head_store                   # the store lands after the free instead
        else:
            ops.append(head_store)
        if next_word != 0 and bend != "next_previous_is_not_linked":
            ops.append(("write", next_word + PREV_OFFSET, prev_word))
    elif next_word == 0:
        if bend != "the_tail_path_keeps_its_previous_link":
            ops.append(("write", prev_word + NEXT_OFFSET, next_word))
    else:
        if bend != "previous_next_is_not_linked":
            ops.append(("write", prev_word + NEXT_OFFSET, next_word))
        if bend != "middle_next_previous_is_not_linked":
            ops.append(("write", next_word + PREV_OFFSET, prev_word))
    free()
    if deferred is not None:
        ops.append(deferred)
    return ops


def images_of(initial):
    """A writable copy of the planted memory, by address."""
    return {address: bytearray(image) for address, image in initial}


def store(images, address, value):
    """One word of a modelled write into the block or the global that holds it."""
    packed = (value & 0xFFFFFFFF).to_bytes(4, "little")
    if address == LIST_HEAD:
        images[LIST_HEAD][0:4] = packed
        return
    for start, image in images.items():
        if start != LIST_HEAD and start <= address < start + BLOCK:
            offset = address - start
            image[offset:offset + 4] = packed


def snapshots(case, ops):
    """The watched memory after each write, and once per free call."""
    images = images_of(case["initial"])
    result = []
    for op in ops:
        if op[0] == "write":
            store(images, op[1], op[2])
        else:
            result.append(tuple(sorted((address, bytes(image)) for address, image in images.items())))
    return result


def read_back(machine, case):
    """The watched memory as it stands after the call."""
    return tuple(sorted((address, bytes(machine.read(address, size))) for address, size in case["watched"]))


def memory_diff(got_memory, want_memory):
    """How two watched-memory snapshots differ; empty when they match."""
    notes = []
    for (address_got, image_got), (address_want, image_want) in zip(got_memory, want_memory, strict=True):
        if address_got != address_want:
            notes.append(f"a watch at {address_got:#x} rather than {address_want:#x}")
        elif image_got != image_want:
            spot = next(i for i, (a, b) in enumerate(zip(image_got, image_want, strict=True)) if a != b)
            notes.append(f"the watch at {address_want:#x} differs at +{spot:#x}")
    return notes


def compare(ops, case, machine, rig, got):
    """Every observable that differs from the model."""
    diffs = []
    expected_events = [{"args": args, "memory": memory} for args, memory in zip(
        [op[1] for op in ops if op[0] == "free"], snapshots(case, ops), strict=True)]
    if rig.events != expected_events:
        for index, (event, want) in enumerate(zip(rig.events, expected_events, strict=False)):
            if event["args"] != want["args"]:
                diffs.append(f"the {index + 1}th free took {event['args']}, want {want['args']}")
            diffs.extend(f"the memory at the {index + 1}th free: {note}"
                         for note in memory_diff(event["memory"], want["memory"]))
        if len(rig.events) != len(expected_events):
            diffs.append(f"{len(rig.events)} free call(s), want {len(expected_events)}")

    final = images_of(case["initial"])
    for op in ops:
        if op[0] == "write":
            store(final, op[1], op[2])
    expected_final = tuple(sorted((address, bytes(image)) for address, image in final.items()))
    got_final = read_back(machine, case)
    diffs.extend(f"the memory after the call: {note}" for note in memory_diff(got_final, expected_final))

    free_call = next(op[1] for op in ops if op[0] == "free")
    for name, value in (("eax", FREE_ANSWER), ("ecx", case["composite"]), ("edx", free_call[3])):
        if got[name] != value:
            diffs.append(f"{name.upper()} came back {got[name]:#010x}, want {value:#010x}")
    for name, keep in KEEP.items():
        if got[name] != keep:
            diffs.append(f"{name.upper()} came back {got[name]:#010x}, want {keep:#010x}")
    for name, value in (("ebp", 0), ("esp", FINAL_ESP), ("eip", emu.RET_MAGIC)):
        if got[name] != value:
            diffs.append(f"{name.upper()} came back {got[name]:#010x}, want {value:#010x}")
    return diffs


def run(machine, case):
    """One call; the registers it leaves behind."""
    machine.call(FUNC, ecx=case["composite"], limit=LIMIT, regs=dict(KEEP))
    return {name: machine.mu.reg_read(register) for name, register in REGISTERS.items()}


def attempt(world, rig, machine, case):
    """Plant, run and report: the registers, or a marker for a fault path."""
    world.plant(case)
    case["neighbour"] = machine.r32(case["composite"] + NEXT_OFFSET)
    case["previous"] = machine.r32(case["composite"] + PREV_OFFSET)
    ops = expected_of(case)
    rig.reset(case["watched"])
    got = run(machine, case)
    return ops, compare(ops, case, machine, rig, got), got


def mutated_attempt(world, rig, machine, case, bend):
    world.plant(case)
    case["neighbour"] = machine.r32(case["composite"] + NEXT_OFFSET)
    case["previous"] = machine.r32(case["composite"] + PREV_OFFSET)
    ops = expected_of(case, bend)
    rig.reset(case["watched"])
    got = run(machine, case)
    return compare(ops, case, machine, rig, got)


def check_case(world, rig, machine, case):
    """One real run against the model."""
    _, diffs, _ = attempt(world, rig, machine, case)
    if diffs:
        raise SystemExit(f"{case['shape']}: {'; '.join(diffs)}")


def mutated_check(world, rig, machine, case, bend):
    """One bent expectation against the real function; None when it matches."""
    diffs = mutated_attempt(world, rig, machine, case, bend)
    return "; ".join(diffs) if diffs else None


MUTATIONS = {
    "head_is_not_updated": "the list head is left pointing at this entry",
    "the_head_store_comes_after_the_free": "the head store happens after the free rather than before it",
    "next_previous_is_not_linked": "the next entry keeps its own previous word",
    "previous_next_is_not_linked": "the previous entry's next word is left alone",
    "middle_next_previous_is_not_linked": "an interior splice leaves the next entry's previous word",
    "the_tail_path_keeps_its_previous_link": "a last entry leaves its previous one pointing at it",
    "the_head_store_waits_for_a_next": "a head without a next leaves the list head set",
    "the_line_word_is_one_higher": "the free is given line 0x85b instead of 0x85a",
    "the_tag_pointer_is_another_word": "the free is given another tag word than 0x6dcc20",
    "the_pushed_word_is_the_composite": "the second stack word carries the composite rather than 0",
    "the_gate_reads_the_other_field": "the interior test reads the next link rather than the previous one",
    "the_links_come_from_the_swapped_offsets": "the two links are read from the other two offsets",
}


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
    cases = [dict(case) for case in FIXED_CASES]
    rng = random.Random(args.seed)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    for index, case in enumerate(cases):
        try:
            check_case(world, rig, machine, case)
        except SystemExit as stop:
            raise SystemExit(f"case {index}: {stop}") from None
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} composite_unlink_free ({len(FIXED_CASES)} of them fixed)")

    if not args.mutation_check:
        return

    uncaught = []
    for name, reason in MUTATIONS.items():
        caught_at = None
        for index, case in enumerate(FIXED_CASES):
            problem = mutated_check(world, rig, machine, dict(case), name)
            if problem is not None:
                caught_at = f"fixed case {index} ({reason}): {problem}"
                break
        if caught_at is None:
            uncaught.append(name)
            print(f"NOT caught {name}: {reason}")
        else:
            print(f"caught {name}: {caught_at}")

    if uncaught:
        raise SystemExit("mutations not caught: " + ", ".join(uncaught))


if __name__ == "__main__":
    main()