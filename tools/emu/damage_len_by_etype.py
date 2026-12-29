# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0056c840 (damage_len_by_etype) in stock game.exe 1.14d.

    cd tools/emu && ./.venv/bin/python damage_len_by_etype.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0056c840

FUN_0056c840 takes EDX, a damage record, and two stack words it pops with `RET 0x8`: a value at
`[EBP+8]` and a skill id at `[EBP+0xc]`. The id decides whether anything happens: negative, or
not below the signed count word at `[sgptDataTable+0xba0]`, leaves the record alone. Otherwise
the row is `[[0x744304]+0xb98] + id * 0x23c` and a null row leaves it alone too; its byte at
`+0x1dc` is the skill's damage type, and only types 4 to 12 reach the jump table at 0x56c8b0 —
measured by reading those nine words: index 0 stores the value at `+0x30`, 1 at `+0x2c`, 5 at
`+0x44`, 7 at `+0x18` and 8 at `+0x34`, while indices 2, 3, 4 and 6 fall through to the plain
exit. Nothing else of the record is touched.

EAX names which path ran and what it left behind: the id itself on both of its own tests, the row
address where that one is null (0 there), the type less 4 where the window rejects it, and the
value on each of the four stores that load it into EAX. The poison entry at index 1 instead moves
its word through ECX and leaves the type offset in EAX, and ECX holds the data table's pointer on
every path but the one a negative id takes, which reaches that load first.

Its only caller is 0x5c7cad in FUN_005c7c20 (XrefsTo, 2026-12-22), reached from srvdofunc 121;
skill-damage-apply.md and names.tsv have that. The row above is this function's own shape.

The oracle plants a data table of its own — count at `+0xba0`, rows at `+0xb98`, and rows of
0x23c with a pattern in every byte but the type — plus a damage record with a pattern per dword,
then reads back which word of that record took the value, what the table still holds and the nine
registers. It hooks nothing: this function calls nothing. Twelve bends of `--mutation-check` each
move one decision: `the_skill_word_is_tested_against_zero_rather_than_its_sign`,
`the_row_count_is_tested_unsigned`, `the_rows_are_taken_at_another_stride`,
`the_row_base_is_read_from_another_slot`, `the_type_byte_is_taken_from_another_offset`,
`the_type_window_starts_one_lower`, `the_type_window_ends_one_entry_earlier`,
`the_cold_and_poison_entries_trade_places`, `the_stun_entry_changes_nothing`,
`the_burning_store_goes_to_another_slot`, `the_stored_word_comes_from_the_skill_id` and
`the_type_offset_is_left_in_eax_on_every_path`.

d2d has no counterpart: the Rabies damage path is d2d's own (skills-frontier.md).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import x86_const

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x56C840

WORDS = 2                        # a value and a skill id; RET 0x8 pops them both
ROW_STRIDE = 0x23C               # the size of a Skills.txt row
TYPE_WORD = 0x1DC                # a row's damage type byte
ROW_BASE_SLOT = 0xB98            # [table+0xb98] the rows, [table+0xba0] their count
COUNT_SLOT = 0xBA0

TABLE_POINTER = 0x744304         # DAT_00744304, sgptDataTable
JUMP_TABLE = 0x56C8B0            # nine words, one per type 4 to 12 (measured below)
PLAIN_EXIT = 0x56C8AC            # what the four entries that change nothing fall through to

ROW_ROWS = 32                    # how many rows the planted table has
RECORD_SIZE = 0x50               # a damage record: its +0x44 and nothing past
TABLE_PATTERN = 0xD2D5_0000      # the pattern of the data table's own bytes
ROW_PATTERN = 0xC0DE_BEEF        # and of every byte of a row but its type
RECORD_PATTERN = 0xF00D_FACE     # and of the record's words
LIMIT = 2000

# Measured by reading those nine words out of game.exe: an index maps to the record slot its entry
# writes and the register that entry moves its word through, or PLAIN_EXIT where nothing happens.
# Indices 1 and 7 move theirs through ECX rather than EAX, so those two leave the type offset in it.
ENTRIES = {0: (0x30, "eax"), 1: (0x2C, "ecx"), 5: (0x44, "eax"), 7: (0x18, "ecx"), 8: (0x34, "eax")}

ENTRY_ESP = emu.STACK + emu.STACK_SIZE - 0x1000 - 4 * (1 + WORDS)   # its return word and its two
FINAL_ESP = ENTRY_ESP + 4 + 8                   # RET 0x8 pops them both
KEEP = {"eax": 0xA11FA11F, "ebx": 0xEB3EB3EB, "ecx": 0xC0FFEE00, "edx": 0xD12ED12E,
        "esi": 0xE51E51E5, "edi": 0xED1ED1ED, "ebp": 0xBB11BB11}
REGISTERS = {name: getattr(x86_const, f"UC_X86_REG_{name.upper()}") for name in
             ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp", "esp", "eip")}


def pattern_image(pattern, size):
    """A planted block: a pattern in every word of it."""
    image = bytearray()
    for offset in range(0, size, 4):
        image += ((pattern + offset * 7) & 0xFFFFFFFF).to_bytes(4, "little")
    return bytes(image)


def signed(word):
    """A word read as the signed value game.exe's `JL` and `JGE` compare."""
    return word - (1 << 32) if word & 0x8000_0000 else word


class World:
    """Plants a data table, its rows and the damage record; points DAT_00744304 at it."""

    def __init__(self, machine):
        self.machine = machine

    def plant(self, spec):
        entry_type, value, skill, count, zero_rows = spec
        machine = self.machine
        table_size = COUNT_SLOT + 4
        rows_size = ROW_ROWS * ROW_STRIDE
        table = machine.alloc(table_size)
        rows = 0 if zero_rows else machine.alloc(rows_size)
        record = machine.alloc(RECORD_SIZE)

        table_image = bytearray(pattern_image(TABLE_PATTERN, table_size))
        table_image[ROW_BASE_SLOT:ROW_BASE_SLOT + 4] = rows.to_bytes(4, "little")
        table_image[COUNT_SLOT:COUNT_SLOT + 4] = (count & 0xFFFFFFFF).to_bytes(4, "little")
        machine.mu.mem_write(table, bytes(table_image))

        row_image = bytearray(bytearray([ROW_PATTERN & 0xFF]) * rows_size)
        for index in range(ROW_ROWS):
            # Each row's own type, so a row read at another stride is not the same one.
            row_image[index * ROW_STRIDE + TYPE_WORD] = (entry_type + index) & 0xFF
        if rows:
            machine.mu.mem_write(rows, bytes(row_image))

        record_image = bytearray(pattern_image(RECORD_PATTERN, RECORD_SIZE))
        machine.mu.mem_write(record, bytes(record_image))
        machine.w32(TABLE_POINTER, table)
        return {"table": table, "rows": rows, "record": record, "entry_type": entry_type,
                "value": value & 0xFFFFFFFF, "skill": skill & 0xFFFFFFFF, "count": count,
                "count_word": count & 0xFFFFFFFF,
                "zero_rows": zero_rows, "table_image": bytes(table_image),
                "row_image": bytes(row_image), "record_image": bytes(record_image)}


def row_read(case, bend=None):
    """The row of this id: its address and where inside the planted rows that row is."""
    base_slot = ROW_BASE_SLOT + 4 if bend == "the_row_base_is_read_from_another_slot" else ROW_BASE_SLOT
    base = int.from_bytes(case["table_image"][base_slot:base_slot + 4], "little")
    stride = 0x40 if bend == "the_rows_are_taken_at_another_stride" else ROW_STRIDE
    offset = case["skill"] * stride
    return (base + offset) & 0xFFFFFFFF, offset


def type_of(inside, case, bend=None):
    """A row's damage type byte, and the offset it is subtracted from before the window test."""
    at = TYPE_WORD + 4 if bend == "the_type_byte_is_taken_from_another_offset" else TYPE_WORD
    entry = int.from_bytes(case["row_image"][inside + at:inside + at + 1], "little")
    start = 3 if bend == "the_type_window_starts_one_lower" else 4
    return entry, entry - start


def window_allows(offset, bend):
    """The unsigned `CMP offset,8 / JA`: types from the start up to and including 12."""
    last = 7 if bend == "the_type_window_ends_one_entry_earlier" else 8
    return 0 <= offset <= last


def entry_at(offset, case, bend):
    """What the jump table does for that type: a record slot and the register it moves through."""
    index = offset - (1 if bend == "the_cold_and_poison_entries_trade_places" else 0) \
        if bend == "the_cold_and_poison_entries_trade_places" and offset in (0, 1) else offset
    if bend == "the_stun_entry_changes_nothing" and index == 5:
        return None
    return ENTRIES.get(index)


def expected_of(case, bend=None):
    """What the call leaves: what the record holds afterwards and the nine registers."""
    count = signed(case["count"])
    skill = signed(case["skill"])
    # A negative id leaves before the data table is read; testing it against zero is a reading of
    # its own. The count compares signed too, so a planted negative count takes ids an unsigned
    # test would let through.
    below = skill < 0 if bend != "the_skill_word_is_tested_against_zero_rather_than_its_sign" \
        else skill <= 0
    over_count = skill >= count if bend != "the_row_count_is_tested_unsigned" \
        else case["skill"] >= case["count_word"]

    # EDX carries the record through this call and nothing writes it again.
    registers = {**KEEP, "edx": case["record"], "esp": FINAL_ESP, "eip": emu.RET_MAGIC}
    if below or over_count:
        # Both of those tests leave the id itself in EAX; only the first has not read the table.
        registers["eax"] = case["skill"]
        registers["ecx"] = KEEP["ecx"] if below else case["table"]
        return case["record_image"], registers

    row, inside = row_read(case, bend)
    registers["ecx"] = case["table"]
    if row == 0:
        registers["eax"] = row               # a null row leaves that address, which is 0 here
        return case["record_image"], registers

    entry_type, offset = type_of(inside, case, bend)
    if not window_allows(offset, bend):
        registers["eax"] = offset & 0xFFFFFFFF
        return case["record_image"], registers

    entry = entry_at(offset, case, bend)
    if entry is None:
        registers["eax"] = offset & 0xFFFFFFFF
        return case["record_image"], registers

    slot, through = entry
    stored = case["skill"] if bend == "the_stored_word_comes_from_the_skill_id" else case["value"]
    at = slot + 4 if bend == "the_burning_store_goes_to_another_slot" and slot == 0x18 else slot
    image = bytearray(case["record_image"])
    image[at:at + 4] = stored.to_bytes(4, "little")
    registers["eax"] = (offset & 0xFFFFFFFF if bend == "the_type_offset_is_left_in_eax_on_every_path"
                        else stored) if through == "eax" else offset & 0xFFFFFFFF
    if through == "ecx":
        registers["ecx"] = stored
    return bytes(image), registers


class Rig:
    """Nothing to hook here: this function calls nothing. Kept so both oracles read alike."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []

    def begin(self, _case):
        self.events = []


def expected_watch(case):
    """What the record and the data table hold after this call."""
    return (("the damage record", case["expected_record"]), ("the data table", case["table_image"]))


def watch_notes(got, want):
    """Which of the watched items differ between two snapshots."""
    got_map, want_map = dict(got), dict(want)
    return [name for name in sorted(set(got_map) | set(want_map))
            if got_map.get(name) != want_map.get(name)]


def run(machine, case):
    """One call over its two words; what the record and the registers hold after it."""
    try:
        incoming = {**KEEP, "edx": case["record"]}
        machine.call(FUNC, case["value"], case["skill"], limit=LIMIT, regs=incoming)
    except RuntimeError as fault:
        return {"fault": str(fault)}
    got = {name: machine.mu.reg_read(register) for name, register in REGISTERS.items()}
    got["memory"] = (("the damage record", machine.read(case["record"], RECORD_SIZE)),
                     ("the data table", machine.read(case["table"], COUNT_SLOT + 4)))
    got["fault"] = ""
    return got


MUTATIONS = {
    "the_skill_word_is_tested_against_zero_rather_than_its_sign": "an id of 0 is left alone as a negative one is",
    "the_row_count_is_tested_unsigned": "the count compares unsigned, so a planted negative count lets its ids through",
    "the_rows_are_taken_at_another_stride": "the rows are 0x40 bytes apart rather than a full Skills.txt row",
    "the_row_base_is_read_from_another_slot": "the rows' base is read from +0xb9c rather than +0xb98",
    "the_type_byte_is_taken_from_another_offset": "the damage type is read at +0x1e0 of the row rather than +0x1dc",
    "the_type_window_starts_one_lower": "type 3 reaches the jump table as well as 4 to 12",
    "the_type_window_ends_one_entry_earlier": "type 12 no longer reaches it, so freeze changes nothing",
    "the_cold_and_poison_entries_trade_places": "the cold and poison entries store in each other's slot",
    "the_stun_entry_changes_nothing": "type 9 falls through to the plain exit rather than writing +0x44",
    "the_burning_store_goes_to_another_slot": "that entry stores at +0x1c rather than +0x18",
    "the_stored_word_comes_from_the_skill_id": "the record takes the id rather than the value it was handed",
    "the_type_offset_is_left_in_eax_on_every_path": "EAX keeps the type offset where those stores leave their value there",
}


def make_case(rng):
    """A type inside or outside the window, an id negative, past the count or within its rows."""
    count = rng.choice([0, 4, ROW_ROWS, -16, rng.randrange(1 << 32)])
    zero_rows = rng.randrange(16) == 0
    # An id past the planted rows would read outside them; the bound check lets one through only up
    # to the count, so an id is kept inside either way.
    within = min(max(count - 1, 0), ROW_ROWS - 1)
    skill = 0 if zero_rows else rng.choice([-1, -7, 1, 5, within, rng.randrange(ROW_ROWS)])
    return [rng.choice(list(range(0, 16)) + [20, 100, 255]), rng.randrange(1 << 32), skill, count,
            zero_rows]


def fixed_cases():
    """One case per path and per interesting word.

    Each is a plant spec: the first row's damage type, the value handed over, the id, the count
    word at `[table+0xba0]`, and whether the rows' base is left null rather than pointing at
    planted rows. Every row carries the first row's type plus its own index, so the type a case
    reads is that sum; the comments name the type each one ends up reading.
    """
    return [
        (1, 0x2A, 3, 16, False),                 # type 4, cold: the value lands at +0x30
        (3, 0x1B, 2, 16, False),                 # type 5, poison: through ECX, EAX keeps 1
        (7, 0x2C, 2, ROW_ROWS, False),           # type 9, stun: +0x44
        (9, -7, 3, 16, False),                   # type 12, freeze: +0x34 from a negative value
        (8, 0x81, 3, 16, False),                 # type 11, burning: +0x18
        (5, 0x3D, 0, -16, False),                # type 5 under a count that reads as unsigned
        (4, 0x4E, 2, 16, False),                 # type 6: in the window, its entry changes nothing
        (2, 0x5F, 1, 16, False),                 # type 3, below the window: EAX keeps -1 from it
        (11, 0x70, 2, 16, False),                # type 13, above it: EAX keeps 9 from it
        (4, 0x81, 0, 16, True),                  # a null rows base: the row address is 0
    ]


def compare(case, rig, expectation, got):
    """Every observable that differs: what the record and the table hold and the registers."""
    if got["fault"]:
        return [f"the call faults: {got['fault'][:120]}"]
    want_watch = expected_watch(case)
    diffs = []
    got_map, want_map = dict(got["memory"]), dict(want_watch)
    for name in sorted(set(got_map) | set(want_map)):
        if got_map.get(name) != want_map.get(name):
            diffs.append(f"{name} changed at the end of the call")
    _, registers = expectation
    for name, value in registers.items():
        if got[name] != value:
            diffs.append(f"{name.upper()} came back {got[name]:#010x}, want {value:#010x}")
    return diffs


def attempt(world, rig, machine, spec, bend=None):
    """Plant, work out the model's expectation and run the real thing."""
    case = world.plant(spec)
    record_image, registers = expected_of(case, bend)
    case["expected_record"] = record_image
    rig.begin(case)
    got = run(machine, case)
    return compare(case, rig, (record_image, registers), got)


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

    untouched = 0
    for index, spec in enumerate(cases):
        try:
            diffs = attempt(world, rig, machine, spec)
        except SystemExit as stop:
            raise SystemExit(f"case {index}: {stop}") from None
        untouched += int(spec[2] < 0 or spec[3] <= 0)
        if diffs:
            raise SystemExit(f"case {index}: {'; '.join(diffs)}")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} damage_len_by_etype "
          f"({len(fixed)} of them fixed, {untouched} leaving the record alone)")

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