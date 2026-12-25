# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0044db60 (lvltypes_names_by_act) in stock game.exe 1.14d.

    cd tools/emu && ./.venv/bin/python lvltypes_names_by_act.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0044db60

FUN_0044db60 gathers the file names of every lvltypes row belonging to one act. Its own stack word is
bumped first, `ADD byte ptr [EBP + 0x8],0x1`, and that bumped word is what the rest of the call reads:
`EBX` takes it once and `FUN_0061EAE0(row, word)` (a lvltypes row's act against that word, names.tsv:3396)
is asked about for every one of the 0x24 rows.

A row whose act matches has its files copied: `FUN_0061EB40(row, index, buffer)` for each of the 0x20
file names (names.tsv:3397), and when the byte that copy left at `[EBP - 0x3c]` is neither '0' nor NUL
the string goes to `FUN_00600790` with the address of this function's own stack slot. Those two tests
are all a name has to pass; anything else about it is left alone. Two fixed strings go last, in that
order: `data\\global\\tiles\\act1\\acts\\wrap.dt1` at 0x6d5d94 and
`data\\global\\tiles\\act1\\outdoors\\blank.dt1` at 0x6d5d68 (`DumpBytes 0x6d5d60..0x6d5de0`,
2026-12-22). Then `POP EDI/ESI/EBX` give those three back what they were given and the epilogue's
`RET 4` pops this function's own word.

Its only call site is 0x44e10b in `FUN_0044e100`, which passes ECX (unnamed-frontier.md has no row for
it; net-join.md:439 carries this one). d2d has no lvltypes table yet.

The oracle hooks the three callees — all of them take their words on the stack, so they are read with
`machine.arg`, and each pops its own (RET 8, RET 0xc, RET 8). The name copy writes the byte its case
planted at the buffer it was handed and a NUL after it, which is what the two tests then look at; the
append hook answers `0x4310` plus the number of appends already made, so EAX at the return says how
many there were. Observables are that call stream in order, the caller's own word after the return and
the eight registers. Six fixed cases cover a matching row with mixed name bytes, no matching row, a
word whose low byte wraps, all rows matching, names that are all '0' and names that are all empty;
random cases re-roll them. Twelve bends of `--mutation-check` each move one decision:
`the_low_byte_bump_takes_the_whole_word`, `the_bump_never_reaches_the_callers_word`,
`one_row_is_never_asked_about`, `the_last_file_name_is_not_copied`,
`a_refusing_row_still_has_its_names_taken`, `an_empty_name_is_appended_all_the_same`,
`a_name_starting_with_zero_is_appended_all_the_same`, `the_digit_test_looks_for_another_character`,
`the_row_index_and_the_act_change_places`, `the_name_lookup_swaps_the_row_and_the_file`,
`the_append_is_given_the_buffer_rather_than_that_slot` and
`the_fixed_strings_go_in_the_other_order`. The three callees are stubbed, so the lvltypes table itself
and the string work behind the append are traced rather than run here.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import x86_const

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x44DB60

WORDS = 1                        # one stack word, and the function's own `RET 4` pops it again
ROWS = 0x24                      # the outer loop runs while its row counter is below this
FILES = 0x20                     # the inner one runs while its file counter is below this

ACT_TEST = 0x61EAE0              # a lvltypes row's act against a word; RET 8 (names.tsv:3396)
NAME_OF = 0x61EB40               # copies that row's file name into a buffer; RET 0xc (names.tsv:3397)
APPEND = 0x600790                # takes the slot's address and a string; RET 8
FIRST_STRING = 0x6D5D94          # data\global\tiles\act1\acts\wrap.dt1
SECOND_STRING = 0x6D5D68         # data\global\tiles\act1\outdoors\blank.dt1
APPEND_BASE = 0x4310             # what the append hook answers, plus its count
LIMIT = 200_000

ENTRY_ESP = emu.STACK + emu.STACK_SIZE - 0x1000 - 4 * (1 + WORDS)
# Its epilogue sets ESP from EBP after three pops, so the frame cancels: only its own `RET 4` counts.
FINAL_ESP = ENTRY_ESP + 4 + 4 * WORDS
SLOT = ENTRY_ESP + 4             # [EBP + 8]: the caller's word, and what the append is handed
BUFFER = ENTRY_ESP - 0x40        # [EBP - 0x3c]: where the name copy leaves its first byte
KEEP = {"eax": 0xA11FA11F, "ebx": 0xEB3EB3EB, "ecx": 0xC0FFEE00, "edx": 0xD12ED12E,
        "esi": 0xE51E51E5, "edi": 0xED1ED1ED, "ebp": 0xBB11BB11}
REGISTERS = {name: getattr(x86_const, f"UC_X86_REG_{name.upper()}") for name in
             ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp", "esp")}

ECX = x86_const.UC_X86_REG_ECX   # read at the registers: none of these three takes ECX or EDX as an


class Rig:                      # argument, so what they receive is only those stack words
    """Hooks the three callees; each records its words and answers for the caller."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.answers = {}
        machine.hook(ACT_TEST, self.on_act_test, 2)
        machine.hook(NAME_OF, self.on_name_of, 3)
        machine.hook(APPEND, self.on_append, 2)

    def begin(self, case):
        """Plant this case's answers and start recording."""
        self.answers = {"matching": case["matching"], "name_bytes": case["name_bytes"]}
        self.events = []
        self.appends = 0

    def on_act_test(self, machine):
        row = machine.arg(0) & 0xFFFFFFFF
        word = machine.arg(1) & 0xFFFFFFFF
        self.events.append(("act", (row, word)))
        return 1 if row in self.answers["matching"] else 0

    def on_name_of(self, machine):
        row = machine.arg(0) & 0xFFFFFFFF
        index = machine.arg(1) & 0xFFFFFFFF
        buffer = machine.arg(2) & 0xFFFFFFFF
        first = self.answers["name_bytes"][(row + index) % len(self.answers["name_bytes"])]
        self.machine.mu.mem_write(buffer, bytes([first & 0xFF, 0x00]))
        self.events.append(("name", (row, index, buffer)))
        return 0

    def on_append(self, machine):
        given = [machine.arg(index) & 0xFFFFFFFF for index in range(2)]
        self.events.append(("append", (*given,)))
        answer = APPEND_BASE + self.appends
        self.appends += 1
        return answer


def name_byte(case, row, index):
    """The byte a copy leaves at the buffer: its case cycles them over the pairs it asks for."""
    return case["name_bytes"][(row + index) % len(case["name_bytes"])]


def registers_of(eax, edx, case):
    """The eight registers at the return.

    EBX, ESI and EDI come back from their pops with what they were given; ECX holds this function's own
    stack slot because its last instruction before that call was a `LEA` of it.
    """
    return {**KEEP, "eax": eax & 0xFFFFFFFF, "ebx": case["ebx"] & 0xFFFFFFFF,
            "ecx": SLOT & 0xFFFFFFFF, "edx": edx & 0xFFFFFFFF, "esp": FINAL_ESP}


def expected_of(case, bend=None):
    """What the call leaves: its calls in order, that word afterwards and each register."""
    events = []
    word = case["word"]
    bumped_word = ((word + 1) & 0xFF) | (word & 0xFFFF_FF00)
    if bend == "the_low_byte_bump_takes_the_whole_word":
        bumped_word = (word + 1) & 0xFFFFFFFF
    rows = ROWS - 1 if bend == "one_row_is_never_asked_about" else ROWS

    # The bytes a copy is dropped for: '0', an empty name, and whatever that test looks for instead.
    kept_byte = 0x2E if bend == "the_digit_test_looks_for_another_character" else 0x30
    dropped = {kept_byte}
    if bend != "an_empty_name_is_appended_all_the_same":
        dropped.add(0x00)
    if bend == "a_name_starting_with_zero_is_appended_all_the_same":
        dropped.discard(0x30)
    slot_word = SLOT
    if bend == "the_append_is_given_the_buffer_rather_than_that_slot":
        slot_word = BUFFER

    appends = 0
    inner_appends = 0
    for row in range(rows):
        asked_row, asked_word = (row, bumped_word)
        if bend == "the_row_index_and_the_act_change_places":
            asked_row, asked_word = bumped_word, row
        events.append(("act", (asked_row, asked_word)))

        matching = row in case["matching"] or bend == "a_refusing_row_still_has_its_names_taken"
        if not matching:
            continue
        files = FILES - 1 if bend == "the_last_file_name_is_not_copied" else FILES
        for index in range(files):
            given = (index, row) if bend == "the_name_lookup_swaps_the_row_and_the_file" \
                else (row, index)
            events.append(("name", (*given, BUFFER)))
            # The copy writes what it was really asked for; the swap only changes the sum it reads.
            first = name_byte(case, row, index)
            if first in dropped:
                continue
            events.append(("append", (slot_word, BUFFER)))
            appends += 1
            inner_appends += 1

    strings = (SECOND_STRING, FIRST_STRING) if bend == "the_fixed_strings_go_in_the_other_order" \
        else (FIRST_STRING, SECOND_STRING)
    for address in strings:
        events.append(("append", (slot_word, address)))
        appends += 1

    # EDX only ever takes that slot's address inside the inner loop, just before an append.
    edx = case["edx"] if inner_appends == 0 else SLOT
    registers = registers_of(APPEND_BASE + appends - 1, edx, case)
    slot_after = word if bend == "the_bump_never_reaches_the_callers_word" else bumped_word
    return events, registers, slot_after


def describe(event):
    """One recorded call as words a reader can compare."""
    label = event[0]
    given = event[1]
    return f"{label} with {', '.join(f'{word:#x}' for word in given)}"


def compare(case, rig, expectation, got):
    """Every observable that differs: its calls, the caller's word and the eight registers."""
    events, registers, slot_after = expectation
    diffs = []
    if got["fault"]:
        return [f"the call faults: {got['fault'][:120]}"]
    for index, (got_event, want_event) in enumerate(zip(rig.events, events, strict=False)):
        if tuple(got_event) != tuple(want_event):
            diffs.append(f"call {index + 1} is {describe(got_event)}, want {describe(want_event)}")
    if len(rig.events) != len(events):
        diffs.append(f"{len(rig.events)} calls recorded, {len(events)} expected")
    if got["slot"] != slot_after:
        diffs.append(f"the caller's word came back {got['slot']:#010x}, want {slot_after:#010x}")
    for name, value in registers.items():
        if got[name] != value:
            diffs.append(f"{name.upper()} came back {got[name]:#010x}, want {value:#010x}")
    return diffs


def run(machine, case):
    """One call over its word; what the calls were, that word and the registers after it."""
    try:
        # ECX and EDX come in through their own arguments; the rest through `regs`.
        machine.call(FUNC, case["word"], ecx=KEEP["ecx"], edx=case["edx"], limit=LIMIT,
                     regs={"eax": KEEP["eax"], "ebx": case["ebx"], "esi": KEEP["esi"],
                           "edi": KEEP["edi"], "ebp": KEEP["ebp"]})
    except RuntimeError as stop:
        return {"fault": str(stop)}
    got = {name: machine.mu.reg_read(register) for name, register in REGISTERS.items()}
    got.update({"slot": int.from_bytes(machine.read(SLOT, 4), "little"), "fault": ""})
    return got


def attempt(rig, machine, case, bend=None):
    """Plant, work out the model's expectation and run the real thing."""
    events, registers, slot_after = expected_of(case, bend)
    rig.begin(case)
    got = run(machine, case)
    return compare(case, rig, (events, registers, slot_after), got)


def mutated_check(rig, machine, case, bend):
    """One bent expectation against the real function; None when it matches."""
    diffs = attempt(rig, machine, case, bend)
    return "; ".join(diffs) if diffs else None


MUTATIONS = {
    "the_low_byte_bump_takes_the_whole_word": "the bump adds 1 to the whole word",
    "the_bump_never_reaches_the_callers_word": "the bumped word never lands in that slot",
    "one_row_is_never_asked_about": "the row loop stops one short",
    "the_last_file_name_is_not_copied": "the file loop stops one short",
    "a_refusing_row_still_has_its_names_taken": "a row whose act does not match still has its files",
    "an_empty_name_is_appended_all_the_same": "an empty name goes to the append as well",
    "a_name_starting_with_zero_is_appended_all_the_same": "a name starting with '0' goes too",
    "the_digit_test_looks_for_another_character": "that test looks for a character other than '0'",
    "the_row_index_and_the_act_change_places": "the row index and the word change places",
    "the_name_lookup_swaps_the_row_and_the_file": "the name lookup's two indices change places",
    "the_append_is_given_the_buffer_rather_than_that_slot": "the append is handed the buffer",
    "the_fixed_strings_go_in_the_other_order": "the two fixed strings go in the other order",
}


def make_case(rng):
    """A word, the rows whose act matches and the bytes a name can start with."""
    return [rng.randrange(0x1_0000),
            [row for row in range(ROWS) if rng.random() > 0.6],
            [rng.choice([0x30, 0x2E, 0x41, 0x00]) for _ in range(rng.randrange(1, 4))],
            rng.randrange(0x1000_0000, 0x7F00_0000), rng.randrange(1, 0xF000_0000)]


def fixed_cases():
    """One case per shape worth pinning.

    Each is [the caller's word, the rows whose act matches, the bytes a name can start with, EDX and EBX
    as they come in]: mixed names on one matching row, no match at all, a low byte that wraps past 0xff,
    every row matching, names that are all '0' and names that are all empty.
    """
    return [
        (0x1111_2222, [3], [0x41, 0x30, 0x00], 0x5678_0000, 0x9AAA_0001),
        (0x1111_2222, [], [0x41, 0x30, 0x00], 0x5678_0000, 0x9AAA_0002),
        (0x0000_00FF, [0, ROWS - 1], [0x41, 0x30, 0x2E], 0x5678_0000, 0x9AAA_0003),
        (0x4321_0000, list(range(ROWS)), [0x41, 0x42], 0x5678_0000, 0x9AAA_0004),
        (0x7FFF_FFFE, [1, 2], [0x30, 0x30, 0x30], 0x5678_0000, 0x9AAA_0005),
        (0x0000_0000, [4], [0x00, 0x00], 0x5678_0000, 0x9AAA_0006),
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
    fixed = fixed_cases()
    cases = list(fixed)
    rng = random.Random(args.seed)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    for index, spec in enumerate(cases):
        case = {"word": spec[0], "matching": set(spec[1]), "name_bytes": spec[2],
                "edx": spec[3], "ebx": spec[4]}
        try:
            diffs = attempt(rig, machine, case)
        except SystemExit as stop:
            raise SystemExit(f"case {index}: {stop}") from None
        if diffs:
            raise SystemExit(f"case {index}: {'; '.join(diffs)}")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} lvltypes_names_by_act "
          f"({len(fixed)} of them fixed)")

    if not args.mutation_check:
        return

    uncaught = []
    for name, reason in MUTATIONS.items():
        caught_at = None
        for index, spec in enumerate(cases[:len(fixed)]):
            case = {"word": spec[0], "matching": set(spec[1]), "name_bytes": spec[2],
                    "edx": spec[3], "ebx": spec[4]}
            problem = mutated_check(rig, machine, case, name)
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