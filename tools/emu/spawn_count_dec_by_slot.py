# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00547ed0 (spawn_count_dec_by_slot) in stock game.exe 1.14d.

    cd tools/emu && ./.venv/bin/python spawn_count_dec_by_slot.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00547ed0

FUN_00547ed0 reads two of the per-level records its base points at — the one at EDX and the one
at the first stack word — and takes a unit from the fifth (`[EBP+0x18]`), the other three stack
words being tests. With no unit it drops the record's `+0x2cc`, the spawned count, by one when
those three words are all zero; nothing else moves.

With a unit it first calls `FUN_00573500(unit, EDX)` — that stores EDX at the monster data's
`+0x58` for a type-1 unit whose data exists — unless both slots hold the same record. Then, when
the fourth word is zero and `FUN_006259B0` answers 0 for the unit (its alignment), it drops that
other record's `+0x2cc`, calls `FUN_005A0180(unit, answer + 1)` — the monster flag test of
names.tsv, always given mask 1 here because the alignment answer is 0 by then — and drops
`+0x2c8` too when that answers nonzero. ESI and EDI are spilled below the frame and restored on
both exits, so they come back as they went in.

EAX names whichever of those three calls answered last, or the record at EDX where none did; ECX
holds the base until either of the other two loads the unit into it, that alignment call taking
its argument on the stack instead; and EDX keeps its incoming index except past the flag test. Its only caller is 0x542954 in `quest_panel_build` (names.tsv:2397),
which passes `[EDI+0xf0]` as the base, a quest word as EDX and five stack words whose first is
`FUN_0061a1b0`'s answer; quests.md "A monster dies" ties these counters to the Den's. names.tsv
had no row for this function; one is added beside its neighbours.

The oracle plants an array of four slots over four records of its own, each with a pattern per
dword, and a unit block, then hooks the three callees: each answers a marker of its own and what
it was given is recorded. It compares those calls in order, every planted block afterwards — so a
counter that moved on the wrong record shows — and the nine registers at the return. Twelve bends
of `--mutation-check` each move one decision, and each of them is caught by a fixed case:
`the_three_words_no_longer_gate_the_count`, `the_count_grows_rather_than_falls_without_a_unit`,
`the_record_at_the_second_index_takes_the_count_without_a_unit`,
`the_second_index_is_read_at_the_first_one`, `the_store_call_runs_whether_the_slots_match`,
`the_store_call_is_given_the_record_rather_than_the_index`,
`the_fourth_word_no_longer_gates_the_unit_path`, `the_alignment_call_is_asked_about_the_record`,
`the_alignment_answer_no_longer_leaves_this_function`,
`the_flag_mask_is_not_the_alignment_answer_plus_one`, `the_flag_test_is_asked_about_the_record`
and `the_other_counter_moves_when_the_flag_answers_zero`.

The three callees are stubbed, so what they do inside game.exe is traced rather than run here:
the store's write to the monster data, the alignment answer's own conditions and the flag test's
bit at `+0x16` lie beyond this call (spawn-count-or-unit-mark.md). d2d has no counterpart.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import x86_const

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x547ED0

WORDS = 5                        # two indexes' worth of words, and the unit; RET 0x14 pops them
SLOTS = 4                        # how many slots the planted array has
RECORD_SIZE = 0x2D0              # a per-level record: its +0x2cc and nothing past it
COUNTER_WORD = 0x2CC             # the spawned count, which this function drops by one
OTHER_WORD = 0x2C8               # and the one that moves behind the flag test

UNIT_STORE = 0x573500            # stores EDX at a monster's data +0x58 when it has one
ALIGNMENT = 0x6259B0             # answers nonzero for a unit this path leaves alone
FLAG_TEST = 0x5A0180             # the monster flag test of names.tsv (ECX unit, DX mask)

RECORD_PATTERN = 0xFACE_0000     # a record's own pattern, a different one per record
UNIT_PATTERN = 0x5E11C0DE        # and the unit block's
UNIT_STORE_ANSWER = 0xB00B_1C0C  # a marker per callee, so EAX names whose answer came last
LIMIT = 2000

ENTRY_ESP = emu.STACK + emu.STACK_SIZE - 0x1000 - 4 * (1 + WORDS)   # its return word and its five
FINAL_ESP = ENTRY_ESP + 4 + 0x14            # RET 0x14 pops them all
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
    """Plants the array over its records and the unit block; keeps each block's own image."""

    def __init__(self, machine):
        self.machine = machine

    def plant(self, spec):
        index_a, index_b, word_c, word_d, word_e, with_unit, alignment, flag = spec
        machine = self.machine
        images = {}
        records = []
        for index in range(SLOTS):
            record = machine.alloc(RECORD_SIZE)
            image = pattern_image(RECORD_PATTERN + index * 0x100_0000, RECORD_SIZE)
            machine.mu.mem_write(record, image)
            images[record] = image
            records.append(record)
        array = machine.alloc(SLOTS * 4)
        array_image = bytearray()
        for index, record in enumerate(records):
            machine.w32(array + index * 4, record)
            array_image += record.to_bytes(4, "little")
        images[array] = bytes(array_image)
        unit = 0
        if with_unit:
            unit = machine.alloc(16)
            image = pattern_image(UNIT_PATTERN, 16)
            machine.mu.mem_write(unit, image)
            images[unit] = image
        return {"array": array, "records": tuple(records), "unit": unit, "index_a": index_a,
                "index_b": index_b, "words": (word_c, word_d, word_e), "alignment": alignment,
                "flag": flag, "images": images}


def slot_of(case, index, bend):
    """Which planted record that slot holds; a reading of its own takes the first one."""
    at = case["index_a"] if bend == "the_second_index_is_read_at_the_first_one" else index
    return case["records"][at]


def move(image, word, step):
    """One counter of a planted block, moved on the model's reading."""
    value = int.from_bytes(image[word:word + 4], "little")
    image[word:word + 4] = ((value + step) & 0xFFFFFFFF).to_bytes(4, "little")


def expected_of(case, bend=None):
    """What the call leaves: its calls in order with what each was given, and the nine registers."""
    word_c, word_d, word_e = case["words"]
    unit = case["unit"]
    first = slot_of(case, case["index_a"], bend)
    second = slot_of(case, case["index_b"], bend)
    images = {record: bytearray(image) for record, image in case["images"].items()}

    events = []
    ecx = case["array"]           # the base until one of those three calls loads a unit into it
    edx = case["index_a"]         # and EDX keeps the incoming index until the flag test
    eax = first

    if unit == 0:
        # Without a unit only the record at EDX loses its count, and only when the three words are
        # all zero. Nothing is called on this path.
        gated = bool(word_c or word_d or word_e)
        if bend == "the_three_words_no_longer_gate_the_count":
            gated = False
        if not gated:
            record = first if bend != "the_record_at_the_second_index_takes_the_count_without_a_unit" \
                else second
            step = 1 if bend == "the_count_grows_rather_than_falls_without_a_unit" else -1
            move(images[record], COUNTER_WORD, step)
        return (events, images, registers_of(ecx, edx, eax))

    # With a unit the store call runs unless both slots hold the same record.
    given = first if bend == "the_store_call_is_given_the_record_rather_than_the_index" else case["index_a"]
    different = second != first or bend == "the_store_call_runs_whether_the_slots_match"
    if different:
        events.append(("store", (unit, given)))
        ecx, eax = unit, UNIT_STORE_ANSWER

    if word_e and bend != "the_fourth_word_no_longer_gates_the_unit_path":
        return (events, images, registers_of(ecx, edx, eax))

    asked = second if bend == "the_alignment_call_is_asked_about_the_record" else unit
    events.append(("alignment", (asked,)))
    flagged = second if bend == "the_flag_test_is_asked_about_the_record" else unit
    eax = case["alignment"]
    if case["alignment"] and bend != "the_alignment_answer_no_longer_leaves_this_function":
        return (events, images, registers_of(ecx, edx, eax))

    move(images[second], COUNTER_WORD, -1)
    mask = 0 if bend == "the_flag_mask_is_not_the_alignment_answer_plus_one" else case["alignment"] + 1
    ecx = unit                 # the flag test loads the unit into ECX too, wherever that leaves it
    events.append(("flag", (flagged, mask)))
    eax, edx = case["flag"], mask & 0xFFFFFFFF
    takes_it_down = not case["flag"] if bend == "the_other_counter_moves_when_the_flag_answers_zero" \
        else bool(case["flag"])
    if takes_it_down:
        move(images[second], OTHER_WORD, -1)

    return (events, images, registers_of(ecx, edx, eax))


def registers_of(ecx, edx, eax):
    """The nine registers at the return; the spilled pair comes back as it went in."""
    return {"eax": eax & 0xFFFFFFFF, "ebx": KEEP["ebx"], "ecx": ecx & 0xFFFFFFFF,
            "edx": edx & 0xFFFFFFFF, "esi": KEEP["esi"], "edi": KEEP["edi"],
            "ebp": KEEP["ebp"], "esp": FINAL_ESP, "eip": emu.RET_MAGIC}


class Rig:
    """Hooks the three callees; each records what it was given and answers a marker of its own."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = None
        machine.hook(UNIT_STORE, self.on_unit_store, 0)
        machine.hook(ALIGNMENT, self.on_alignment, 1)
        machine.hook(FLAG_TEST, self.on_flag_test, 0)

    def begin(self, case):
        self.events = []
        self.case = case

    def on_unit_store(self, machine):
        """The store call: the unit and the index it was handed."""
        self.events.append(("store", given_of(machine, ("ecx", "edx"))))
        return UNIT_STORE_ANSWER

    def on_alignment(self, machine):
        """The alignment call: the unit it was asked about."""
        self.events.append(("alignment", (machine.arg(0),)))
        return self.case["alignment"]

    def on_flag_test(self, machine):
        """The flag test: the unit and the mask it was given."""
        self.events.append(("flag", given_of(machine, ("ecx", "edx"))))
        return self.case["flag"]


def given_of(machine, names):
    """The named registers as the callee found them."""
    mu = machine.mu
    return tuple(mu.reg_read(getattr(x86_const, f"UC_X86_REG_{name.upper()}")) for name in names)


def blocks(case):
    """Every planted block: the array's slots, each record and the unit where there is one."""
    watched = [("the array", case["array"], SLOTS * 4)]
    watched += [(f"record {index}", record, RECORD_SIZE) for index, record in enumerate(case["records"])]
    if case["unit"]:
        watched.append(("the unit", case["unit"], 16))
    return watched


def describe(event):
    """One recorded call as words a reader can compare."""
    label, given = event[0], event[1]
    if label == "store":
        return f"the store call with ECX {given[0]:#x} and EDX {given[1]:#x}"
    if label == "alignment":
        return f"the alignment call with {given[0]:#x}"
    return f"the flag test with ECX {given[0]:#x} and mask {given[1]:#x}"


def compare(case, rig, expectation, got):
    """Every observable that differs: its calls, what each block holds and the registers."""
    events, images, registers = expectation
    if got["fault"]:
        return [f"the call faults: {got['fault'][:120]}"]
    diffs = []
    for index, (got_event, want_event) in enumerate(zip(rig.events, events, strict=False)):
        if got_event != want_event:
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
    """One call over its five words; what the blocks and the registers hold after it."""
    incoming = {**KEEP, "ecx": case["array"], "edx": case["index_a"]}
    try:
        machine.call(FUNC, case["index_b"], *case["words"], case["unit"], limit=LIMIT, regs=incoming)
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
    "the_three_words_no_longer_gate_the_count": "the three words no longer have to be zero before that count goes down",
    "the_count_grows_rather_than_falls_without_a_unit": "that counter grows by one where it loses one",
    "the_record_at_the_second_index_takes_the_count_without_a_unit": "the count falls on the other record without a unit",
    "the_second_index_is_read_at_the_first_one": "the second slot is read at the first index rather than its own",
    "the_store_call_runs_whether_the_slots_match": "the store call runs where both slots hold the same record",
    "the_store_call_is_given_the_record_rather_than_the_index": "the store call is given a record pointer rather than the index",
    "the_fourth_word_no_longer_gates_the_unit_path": "a nonzero fourth word no longer stops the unit's path",
    "the_alignment_call_is_asked_about_the_record": "the alignment call asks about the record rather than the unit",
    "the_alignment_answer_no_longer_leaves_this_function": "this function carries on past an answer that leaves it",
    "the_flag_mask_is_not_the_alignment_answer_plus_one": "the flag test is given 0 rather than that answer plus one",
    "the_flag_test_is_asked_about_the_record": "the flag test is asked about the record rather than the unit",
    "the_other_counter_moves_when_the_flag_answers_zero": "a zero flag answer takes that counter down and a nonzero one leaves it",
}


def make_case(rng):
    """Two indexes, equal or apart; any words; a unit or not; either answer from each callee."""
    index_a = rng.randrange(SLOTS)
    index_b = index_a if rng.randrange(2) else rng.choice([i for i in range(SLOTS) if i != index_a])
    return [index_a, index_b, rng.choice([0, 0, 1, rng.randrange(1 << 32)]),
            rng.choice([0, 0, 1, rng.randrange(1 << 32)]),
            rng.choice([0, 0, 7, rng.randrange(1 << 32)]), rng.randrange(2),
            rng.choice([0, 0, 0x5A, rng.randrange(1 << 32)]),
            rng.choice([0, 0, 0x37, rng.randrange(1 << 32)])]


def fixed_cases():
    """One case per path and per interesting word.

    Each is a plant spec: the two slots read out of the array, three words, whether a unit comes
    with them, then the answer that call gives and the one the flag test answers. The records are
    planted in array order, so "record 1" means slot 1's own block.
    """
    return [
        (0, 1, 0, 0, 0, True, 0, 0x37),          # a unit and neither test bites: both counters of record 1
        (2, 3, 0, 0, 0, True, 0x5A, 0x37),       # an alignment answer: no counter moves at all
        (2, 3, 0, 0, 0, True, 0, 0),             # a zero flag answer: only +0x2cc of record 3 moves
        (1, 1, 0, 0, 0, True, 0, 0x37),          # one record in both slots: no store call, and both counters
        (0, 1, 0, 0, 7, True, 0, 0x37),          # the fourth word stops it after the store call
        (3, 0, 0, 0, 0, False, 0x5A, 0x37),      # no unit: record 3's +0x2cc falls
        (3, 1, 9, 0, 0, False, 0, 0x37),         # and a second word that is not zero stops that too
        (1, 0, 0, 4, 0, False, 0, 0x37),         # the middle word alone does it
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

    without_unit = 0
    for index, spec in enumerate(cases):
        try:
            diffs = attempt(world, rig, machine, spec)
        except SystemExit as stop:
            raise SystemExit(f"case {index}: {stop}") from None
        without_unit += int(not spec[5])
        if diffs:
            raise SystemExit(f"case {index}: {'; '.join(diffs)}")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} spawn_count_dec_by_slot "
          f"({len(fixed)} of them fixed, {without_unit} with no unit at all)")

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