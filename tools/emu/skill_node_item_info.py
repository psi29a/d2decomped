# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00643b00 (skill_node_item_info) in stock game.exe 1.14d.

    cd tools/emu && ./.venv/bin/python skill_node_item_info.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00643b00

FUN_00643b00 takes five stack words and pops them with `RET 0x14`: a list node and four out
pointers, any of the last four null. A null node reaches the internal error block — line 0x641
through `FUN_00408090`, then `DAT_006cc837` to `FUN_00408a60`, `ADD ESP,0xc`, -1 to
`FUN_00681e09`, which does not come back — and nothing else runs.

Otherwise the word at `+0x34` decides: `-1`, a base entry, answers 0 with no out touched. Any
other value answers 1 and each non-null out is written in this order: the first takes that
word, the second takes the sign-extended short at `[node]` (a double indirection — `+0x0` holds
a pointer and `MOVSX EDX,word ptr [EDX]` reads two bytes there), the third takes `+0x28` and
the fourth `+0x38`. Nothing is written to the node or to its record. ECX ends holding what the
fourth store put in it when that one ran, EDX what the second or the third left, and EAX the
answer; where neither store runs those registers keep the values they came in with.

Callers are 0x496c66 in FUN_00496be0, 0x4aa4d5 in FUN_004aa3a0, 0x4a9a56 in FUN_004a9a00,
0x57023b in FUN_005701b0, 0x4c62d6 in FUN_004c6140, 0x4a9c94 in FUN_004a9bd0, 0x4aa013 in
FUN_004a9fc0 and 0x56fb74 in FUN_0056faf0 (XrefsTo, 2026-12-22); skills.md and names.tsv named
five of those eight. The neighbour at 0x643b70 asserts with line 0x657, which is that function's
own line and not this block's.

The oracle plants the node with a pattern per dword, a record of its own behind `+0x0` whose
short differs from anything beside it, and one planted slot per out pointer, each a different
pattern so two outs trading places shows. It hooks the error block's three calls; the success
path makes no call at all, so what it compares is the four slots after the call, the node and
its record afterwards, and the nine registers. Twelve bends of `--mutation-check` each move one
decision: `the_entry_word_is_tested_against_zero_rather_than_minus_one`,
`the_base_entry_answers_one`, `the_assert_line_is_another_function_line`, `the_exit_code_is_zero`,
`the_record_word_is_read_from_the_node_itself`, `the_record_word_comes_back_unsigned`,
`the_record_word_starts_two_bytes_further_on`, `the_level_comes_from_another_slot`,
`the_charges_come_from_another_slot`, `the_first_out_takes_the_record_word`,
`the_charges_store_leaves_ecx_on_the_node` and `the_stores_leave_edx_as_it_came`.

d2d has no counterpart: skills/bar.hpp keeps these fields in its own entry type (skills.md).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import x86_const

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x643B00

WORDS = 5                        # a node and four out pointers; RET 0x14 pops them all
ENTRY_WORD = 0x34                # the entry's own word: -1 is a base entry
LEVEL_WORD = 0x28                # where the third out reads from
CHARGES_WORD = 0x38              # and the fourth's
RECORD_POINTER = 0x0             # and what the second out reads through

SITE_HELPER = 0x408090           # renders the address its own CALL leaves behind
REPORT = 0x408A60                # the report of an internal error
EXIT = 0x681E09                  # the fatal exit; game.exe never comes back from it
LINE_ASSERT = 0x641              # this function's line word for a null node
NEIGHBOUR_LINE = 0x657           # and the one at 0x643b70, a different function's
TAG_WORD = 0x6CC837              # DAT_006cc837, the tag beside it
EXIT_CODE = 0xFFFFFFFF           # the -1 it is given

NODE_SIZE = 0x40                 # a planted node: its +0x38 and nothing past
RECORD_SIZE = 8                  # and the block behind +0x0, whose short this function reads
SLOT_PATTERNS = (0xC0FF_EE00, 0xD1CE_D1CE, 0xA11F_A11F, 0xBEEF_BEEF)    # one per out pointer
NODE_PATTERN = 0x5A0D_E000       # the node's own pattern, so a word read beside a field shows
RECORD_PATTERN = 0xD2D5_0000     # and the record's past its short
LIMIT = 2000

ENTRY_ESP = emu.STACK + emu.STACK_SIZE - 0x1000 - 4 * (1 + WORDS)   # its return word and its five
FINAL_ESP = ENTRY_ESP + 4 + 0x14            # RET 0x14 pops them all
STOP_ESP = ENTRY_ESP - 4                    # PUSH EBP's frame word: that is where the exit stops it
KEEP = {"eax": 0xA11FA11F, "ebx": 0xEB3EB3EB, "ecx": 0xC0FFEE00, "edx": 0xD12ED12E,
        "esi": 0xE51E51E5, "edi": 0xED1ED1ED, "ebp": 0xBB11BB11}
REGISTERS = {name: getattr(x86_const, f"UC_X86_REG_{name.upper()}") for name in
             ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp", "esp", "eip")}

SITE_ANSWER = 0x3C01D            # what the site helper hands back
REPORT_ANSWER = 0xDEAD_BEEF      # and the report of an internal error
FATAL_RETURN = 0xF00D_BEEF       # what the exit hook hands back before it stops us


def word_of(image, offset):
    """A dword of a planted block as game.exe reads it."""
    return int.from_bytes(image[offset:offset + 4], "little")


def short_of(image, offset):
    """The two bytes at an offset of that block."""
    return int.from_bytes(image[offset:offset + 2], "little")


def sign(word):
    """What `MOVSX` leaves of it: the low half read as a short."""
    low = word & 0xFFFF
    return low - 0x1_0000 if low & 0x8000 else low


def slot_image(index):
    """One planted out pointer, a different pattern for each so two trading places shows."""
    return SLOT_PATTERNS[index].to_bytes(4, "little")


class Rig:
    """Hooks the error block's three calls; records each one with a snapshot."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = None
        machine.hook(SITE_HELPER, self.on_site, 0)
        machine.hook(REPORT, self.on_report, 0)
        machine.hook(EXIT, self.on_exit, 1)

    def begin(self, case):
        self.events = []
        self.case = case

    def on_site(self, machine):
        """The line it was handed: the only thing that differs between two assert lines."""
        self.events.append(("site", (machine.arg(0),), world_watch(machine, self.case)))
        return SITE_ANSWER

    def on_report(self, machine):
        """The report of an internal error: its tag, the rendered site and the line."""
        words = tuple(machine.arg(index) for index in range(3))
        self.events.append(("report", words, world_watch(machine, self.case)))
        return REPORT_ANSWER

    def on_exit(self, machine):
        """The exit's code; the run stops where game.exe's own would not come back."""
        self.events.append(("exit", (machine.arg(0),), world_watch(machine, self.case)))
        machine.w32(machine.mu.reg_read(x86_const.UC_X86_REG_ESP), emu.RET_MAGIC)
        return FATAL_RETURN


def world_watch(machine, case):
    """The planted blocks; nothing outside the error block writes either."""
    return (("the node", machine.read(case["planted"], NODE_SIZE)),
            ("the record", machine.read(case["record"], RECORD_SIZE)))


class World:
    """Plants a node, the block behind it and one slot per out pointer that is not null."""

    def __init__(self, machine):
        self.machine = machine

    def plant(self, spec):
        entry, record_short, level, charges, present, node_null = spec
        machine = self.machine
        node = machine.alloc(NODE_SIZE)
        image = bytearray(pattern_image(NODE_PATTERN, NODE_SIZE))
        record = machine.alloc(RECORD_SIZE)
        record_image = bytearray(pattern_image(RECORD_PATTERN, RECORD_SIZE))
        record_image[:2] = (record_short & 0xFFFF).to_bytes(2, "little")
        machine.mu.mem_write(record, bytes(record_image))
        if not node_null:
            image[RECORD_POINTER:RECORD_POINTER + 4] = record.to_bytes(4, "little")
        image[ENTRY_WORD:ENTRY_WORD + 4] = (entry & 0xFFFFFFFF).to_bytes(4, "little")
        image[LEVEL_WORD:LEVEL_WORD + 4] = (level & 0xFFFFFFFF).to_bytes(4, "little")
        image[CHARGES_WORD:CHARGES_WORD + 4] = (charges & 0xFFFFFFFF).to_bytes(4, "little")
        machine.mu.mem_write(node, bytes(image))
        slots = []
        for index in range(WORDS - 1):
            if present[index]:
                slot = machine.alloc(4)
                machine.mu.mem_write(slot, slot_image(index))
                slots.append(slot)
            else:
                slots.append(0)
        return {"node": 0 if node_null else node, "planted": node, "record": record, "entry": entry,
                "level": level, "charges": charges, "present": tuple(present),
                "slots": tuple(slots), "image": bytes(image), "record_image": bytes(record_image)}


def expected_memory(case):
    """What the planted blocks hold after this call: nothing in either is written."""
    return {"the node": case["image"], "the record": case["record_image"]}


def pattern_image(pattern, size):
    """A planted block: a pattern in every word of it."""
    image = bytearray()
    for offset in range(0, size, 4):
        image += ((pattern + offset * 7) & 0xFFFFFFFF).to_bytes(4, "little")
    return bytes(image)


def expected_of(case, bend=None):
    """What the call leaves: its calls in order, then what each out holds and the registers."""
    if case["node"] == 0:            # a null first word reaches the error block
        line = NEIGHBOUR_LINE if bend == "the_assert_line_is_another_function_line" else LINE_ASSERT
        code = 0 if bend == "the_exit_code_is_zero" else EXIT_CODE
        events = [("site", (line,), expected_memory(case)),
                  ("report", (TAG_WORD, SITE_ANSWER, line), expected_memory(case)),
                  ("exit", (code,), expected_memory(case))]
        # ECX holds the first word by the time the block runs: that is what was just tested.
        registers = {"eax": FATAL_RETURN, "ebx": KEEP["ebx"], "ecx": case["node"], "edx": KEEP["edx"],
                     "esi": KEEP["esi"], "edi": KEEP["edi"], "ebp": STOP_ESP,
                     "esp": STOP_ESP, "eip": emu.RET_MAGIC}
        return events, ((), registers)

    # The node's own word says which of the two answers this is; testing it against zero is a
    # reading of its own and only shows where that word is 0 rather than -1.
    base = case["entry"] == -1 if bend != "the_entry_word_is_tested_against_zero_rather_than_minus_one" \
        else case["entry"] == 0
    answer = int(not base) ^ (1 if bend == "the_base_entry_answers_one" else 0)

    # The second out reads through +0x0: the short of the block there, sign-extended. Reading that
    # word of the node itself, taking it unsigned or starting two bytes further on are three other
    # readings, and each leaves a different value behind.
    record_offset = 2 if bend == "the_record_word_starts_two_bytes_further_on" else 0
    if bend == "the_record_word_is_read_from_the_node_itself":
        skill = sign(short_of(case["image"], RECORD_POINTER))
    else:
        taken = short_of(case["record_image"], record_offset)
        skill = sign(taken) if bend != "the_record_word_comes_back_unsigned" else taken
    level_at = LEVEL_WORD + 4 if bend == "the_level_comes_from_another_slot" else LEVEL_WORD
    charges_at = CHARGES_WORD + 4 if bend == "the_charges_come_from_another_slot" else CHARGES_WORD
    values = [case["entry"] & 0xFFFFFFFF, skill & 0xFFFFFFFF,
              word_of(case["image"], level_at), word_of(case["image"], charges_at)]
    if bend == "the_first_out_takes_the_record_word":
        values[0] = values[1]

    # Nothing reaches an out that is null and nothing is written on the base entry's path, where
    # the function answers before any of them is looked at; neither block is written either way.
    slots = tuple(values[index].to_bytes(4, "little") if case["present"][index] and not base
                  else slot_image(index) for index in range(WORDS - 1))

    # ECX holds the first word from the test at the top of the function; once the entry's own path
    # is reached EDX holds the first out pointer, which is what that store tests, and each store
    # then leaves its own value where it ran. A base entry reaches neither load, so EDX keeps the
    # value it came in with there.
    ecx = case["node"]
    edx = KEEP["edx"] if base else case["slots"][0]
    if not base:
        if case["present"][1]:
            edx = values[1]
        if case["present"][2]:
            edx = values[2]
        if case["present"][3]:
            ecx = values[3]
    if bend == "the_stores_leave_edx_as_it_came":
        edx = KEEP["edx"]
    if bend == "the_charges_store_leaves_ecx_on_the_node" and case["present"][3]:
        ecx = case["node"]
    registers = {"eax": answer & 0xFFFFFFFF, "ebx": KEEP["ebx"], "ecx": ecx & 0xFFFFFFFF,
                 "edx": edx & 0xFFFFFFFF, "esi": KEEP["esi"], "edi": KEEP["edi"],
                 "ebp": KEEP["ebp"], "esp": FINAL_ESP, "eip": emu.RET_MAGIC}
    return [], (slots, registers)


def compare(case, rig, expectation, got):
    """Every observable that differs: its calls, the four outs, both planted blocks, the registers."""
    events, (slots, registers) = expectation
    diffs = []
    if got["fault"]:
        return [f"the call faults: {got['fault'][:120]}"]
    for index, (got_event, want_event) in enumerate(zip(rig.events, events, strict=False)):
        if got_event[1] != want_event[1]:
            diffs.append(f"the {index + 1}th call is {describe(got_event)}, want {describe(want_event)}")
        else:
            notes = watch_notes(got_event[2], expected_memory(case))
            if notes:
                diffs.append(f"the memory at the {index + 1}th call differs in {notes}")
    if len(rig.events) != len(events):
        diffs.append(f"{len(rig.events)} calls recorded, {len(events)} expected")
    for index, want in enumerate(slots):
        address = case["slots"][index]
        if address and got["slots"].get(index) != want:
            held = got["slots"].get(index, b"").hex() or "nothing"
            diffs.append(f"the {index + 1}th out holds {held}, want {want.hex()}")
    for name, want in expected_memory(case).items():
        if got["memory"][name] != want:
            diffs.append(f"{name} changed at the end of the call")
    for name, value in registers.items():
        if got[name] != value:
            diffs.append(f"{name.upper()} came back {got[name]:#010x}, want {value:#010x}")
    return diffs


def run(machine, case):
    """One call over its five words; what the outs and the registers hold after it."""
    arguments = [case["node"]] + list(case["slots"])
    try:
        machine.call(FUNC, *arguments, limit=LIMIT, regs=dict(KEEP))
    except RuntimeError as fault:
        return {"fault": str(fault), "slots": {}, "memory": {}}
    slots = {index: machine.read(address, 4) for index, address in enumerate(case["slots"]) if address}
    memory = {"the node": machine.read(case["planted"], NODE_SIZE),
              "the record": machine.read(case["record"], RECORD_SIZE)}
    got = {name: machine.mu.reg_read(register) for name, register in REGISTERS.items()}
    got.update({"fault": "", "slots": slots, "memory": memory})
    return got


MUTATIONS = {
    "the_entry_word_is_tested_against_zero_rather_than_minus_one": "a word of 0 answers 0 as -1 does, so only -1 takes the four stores",
    "the_base_entry_answers_one": "a base entry answers 1 and a real one 0, the two the wrong way round",
    "the_assert_line_is_another_function_line": "a null node reports line 0x657, its neighbour's, rather than 0x641",
    "the_exit_code_is_zero": "the exit is given 0 rather than -1",
    "the_record_word_is_read_from_the_node_itself": "the second out reads the node's own first word rather than through the pointer at +0x0",
    "the_record_word_comes_back_unsigned": "that short is taken unsigned, so a word of 0xfffe comes back 65534",
    "the_record_word_starts_two_bytes_further_on": "those two bytes are read from further into the record",
    "the_level_comes_from_another_slot": "the third out reads +0x2c rather than +0x28",
    "the_charges_come_from_another_slot": "the fourth out reads +0x3c rather than +0x38",
    "the_first_out_takes_the_record_word": "the first out is given that short rather than the entry's own word",
    "the_charges_store_leaves_ecx_on_the_node": "ECX keeps the node at the return where the fourth store leaves its value there",
    "the_stores_leave_edx_as_it_came": "EDX keeps what it came in with rather than what those stores leave",
}


def make_case(rng):
    """A node or not, an entry word that is -1 or none, a short that can be negative and any mix."""
    node_null = rng.randrange(8) == 0
    return [0 if node_null else rng.choice([-1, 0, 1, 0x2A, rng.randrange(1 << 32)]),
            rng.choice([0, 1, 0x41, 0xFFFE, 0x8000, rng.randrange(1 << 16)]),
            rng.randrange(1 << 32), rng.randrange(1 << 32),
            [rng.randrange(2) for _ in range(WORDS - 1)], node_null]


def fixed_cases():
    """One case per path and per interesting word.

    Each is a plant spec: the entry's word, the record's short, the level and the charges, which
    of the four out pointers are given, and whether the node itself is null.
    """
    return [
        (0, 0x41, 3, 7, (1, 1, 1, 1), True),            # a null node: the error block, line 0x641
        (-1, 0x41, 3, 7, (0, 0, 0, 0), False),          # a base entry with no out given
        (-1, 0x41, 3, 7, (1, 1, 1, 1), False),          # the same with all four: nothing is written
        (0, 0xFFFE, 5, 9, (1, 1, 1, 1), False),         # an entry word of 0 answers 1 and stores it
        (0x2A, 0xFFFE, 5, 9, (1, 1, 1, 1), False),      # a negative short: the sign extension shows
        (1, 0x8000, 6, 8, (0, 1, 0, 0), False),         # only the second out: EDX keeps that value
        (2, 0x41, 6, 8, (0, 0, 1, 1), False),           # only the last two: ECX keeps the charges
    ]


def describe(event):
    """One recorded call as words a reader can compare."""
    label, args = event[0], event[1]
    if label == "site":
        return f"the site helper with line {args[0]:#x}"
    if label == "report":
        return f"the report of {args[0]:#x} at site {args[1]:#x}, line {args[2]:#x}"
    return f"the exit with {args[0]:#x}"


def watch_notes(got, want):
    """Which of the watched items differ between two snapshots."""
    got_map, want_map = dict(got), dict(want)
    return [name for name in sorted(set(got_map) | set(want_map))
            if got_map.get(name) != want_map.get(name)]


def attempt(world, rig, machine, spec, bend=None):
    """Plant, work out the model's expectation and run the real thing."""
    case = world.plant(spec)
    events, expectation = expected_of(case, bend)
    rig.begin(case)
    got = run(machine, case)
    return compare(case, rig, (events, expectation), got)


def mutated_check(world, rig, machine, spec, bend):
    """One bent expectation against the real function; None when it matches."""
    diffs = attempt(world, rig, machine, spec, bend)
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
    fixed = fixed_cases()
    cases = list(fixed)
    rng = random.Random(args.seed)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    asserts = 0
    for index, spec in enumerate(cases):
        try:
            diffs = attempt(world, rig, machine, spec)
        except SystemExit as stop:
            raise SystemExit(f"case {index}: {stop}") from None
        asserts += int(spec[5])
        if diffs:
            raise SystemExit(f"case {index}: {'; '.join(diffs)}")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} skill_node_item_info "
          f"({len(fixed)} of them fixed, {asserts} stopping in the error block)")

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