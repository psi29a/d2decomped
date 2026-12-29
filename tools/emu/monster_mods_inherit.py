# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005a0930 (monster_mods_inherit) in stock game.exe 1.14d.

    cd tools/emu && ./.venv/bin/python monster_mods_inherit.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005a0930

`FUN_005A0930` (`0x5a0930..0x5a09d0`, one stack word, `RET 0x4`; unnamed-frontier.md's
`monster_boss_setup`) copies mod ids from one unit onto another. Read from
`Disasm.java 0x5a0930..0x5a0a40` on 2026-12-23, with its caller at `0x5a0c8f`:

    005a0939  EAX a unit whose word 0 reads 1 and whose [unit+0x14] record is set gives
              EBX = [[EAX+0x14]+0x1c], its nine mod ids; anything else leaves EBX at 0
    005a0950  the same test on ECX gives ESI, the destination list, and either zero there
              or in EBX returns without a write
    005a096b  EDX is zeroed and then compared with the stack word: a clear word puts the
              first of those nine bytes that is clear there (9 when none is), while any
              other value leaves it at 0 and the run starts at the list's head
    005a0988  an index at or past 9 returns; otherwise ESI points there and the run reads
              source bytes while its counter goes up to 9
    005a0994  a clear source byte, an id at or past the count at [[0x744304]+0xc54], or a
              null row each end the run; otherwise the id's monumod row (base
              [[0x744304]+0xc50] + 32 * id) has its byte at +7 tested, and only when that is
              set is the id written at ESI, which then advances

Its caller passes a boss in EAX and the unit it just spawned in ECX with the stack word 0, so
the run fills that unit's free slots from the boss's list. The answer word stays out of the
comparison: that caller drops it.

## The oracle

The function calls no game.exe code of its own, so a case prefills two units, their records
and the monumod table, runs it, and diffs each record's bytes against a model that
transcribes those instructions; `[0x744304]` points at a block whose base and count the case
writes. Twelve defects are planted in that model and each has to be caught:
`the_type_word_gate_takes_any_unit`, `the_source_record_comes_from_another_field`,
`the_mod_bytes_start_at_another_offset`, `the_first_free_scan_takes_the_last_clear_byte`,
`the_first_free_scan_when_none_is_clear`, `the_stack_word_is_ignored`,
`the_ids_are_read_from_the_destination_unit`,
`the_out_of_range_id_is_skipped_rather_than_ending_the_run`,
`the_entry_flag_comes_from_another_offset`, `the_row_count_comes_from_another_field`,
`the_copy_does_not_advance_the_destination` and `the_run_limit_is_one_shorter`.

Ten fixed cases cover ids copied into free slots, a list that runs out before nine ids, an id
past the count, a row whose flag byte is clear, an explicit index, that index at 9, no free
slot at all, a type word other than 1 and a record missing on either side. Random cases draw
those shapes: 1000 by default and `--seed 7 --count 4000`.

Run it with `cd tools/emu && ./.venv/bin/python monster_mods_inherit.py --exe /path/to/game.exe`;
d2d spawns a boss's minions in the same place, so those bytes are what to compare a port of
this row against.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5A0930            # monster_mods_inherit: EAX a unit, ECX another, one stack word
TABLES_GLOBAL = 0x744304   # points at the block carrying each table's base and count
MONUMOD_BASE = 0xC50       # the monumod rows ...
MONUMOD_COUNT = 0xC54      # ... and how many there are (datatbls.md)
ENTRY_STRIDE = 0x20
ENTRY_FLAG_AT = 0x7        # in a row, the byte whose set means the id may be copied
UNIT_TYPE_WORD = 0         # a unit this reads only when it reads 1
UNIT_RECORD = 0x14         # its record pointer
RECORD_MODS_AT = 0x1C      # nine mod ids from there (monster_umod_add's bytes)
MOD_COUNT = 9
UNIT_BLOCK = 0x40
RECORD_BLOCK = 0x30
CALL_LIMIT = 20_000


class CaseFailure(RuntimeError):
    """A run could not produce its records."""


def seed(machine, case):
    """Builds the two units, their records and the monumod table's fixture."""
    tables = machine.r32(TABLES_GLOBAL)
    rows = machine.alloc(ENTRY_STRIDE * max(len(case["row_flags"]), case["row_count"], 1))
    for index, flag in enumerate(case["row_flags"]):
        machine.mu.mem_write(rows + index * ENTRY_STRIDE + ENTRY_FLAG_AT, bytes([flag]))
    machine.w32(tables + MONUMOD_BASE, rows)
    machine.w32(tables + MONUMOD_COUNT, case["row_count"])
    machine.w32(tables + MONUMOD_BASE + 8, case["other_count"])   # a field nothing else reads

    built = {"rows": rows, "tables": tables}
    for name in ("source", "destination"):
        unit = machine.alloc(UNIT_BLOCK)
        record = 0
        if case[name]["record"]:
            record = machine.alloc(RECORD_BLOCK)
            machine.mu.mem_write(record + RECORD_MODS_AT, bytes(case[name]["mods"]))
        machine.w32(unit + UNIT_TYPE_WORD, case[name]["type_word"])
        machine.w32(unit + UNIT_RECORD, record)
        built[name] = {"unit": unit, "record": record}
    return built


def model(machine, case, built, claim=None):
    """The bytes this reading says land in the destination's list, as (offset, id)."""

    def words_of(name):
        record_at = UNIT_RECORD - 4 if name == "source" \
            and claim == "the_source_record_comes_from_another_field" else UNIT_RECORD
        unit = built[name]["unit"]
        record = machine.r32(unit + record_at)
        if not record or (claim != "the_type_word_gate_takes_any_unit"
                          and machine.r32(unit + UNIT_TYPE_WORD) != 1):
            return 0, []
        start = RECORD_MODS_AT - 4 if claim == "the_mod_bytes_start_at_another_offset" \
            else RECORD_MODS_AT
        return record, [machine.read(record + start + offset, 1)[0] for offset in range(MOD_COUNT)]

    destination_record, destination_words = words_of("destination")
    ids_from = "destination" if claim == "the_ids_are_read_from_the_destination_unit" else "source"
    source_record, source_words = words_of(ids_from)
    if not destination_record or not source_record:
        return []

    if claim != "the_stack_word_is_ignored" and case["index"]:
        start = 0                         # a set stack word leaves the zeroed EDX there
    else:
        clear = [offset for offset, byte in enumerate(destination_words) if not byte]
        if claim == "the_first_free_scan_takes_the_last_clear_byte":
            start = clear[-1] if clear else MOD_COUNT
        elif claim == "the_first_free_scan_when_none_is_clear":
            start = clear[0] if clear else 0     # the 9 becomes the first slot instead
        else:
            start = clear[0] if clear else MOD_COUNT

    rows_at = built["rows"]
    count_field = MONUMOD_BASE + 8 \
        if claim == "the_row_count_comes_from_another_field" else MONUMOD_COUNT
    count = machine.r32(built["tables"] + count_field)

    steps = MOD_COUNT - start
    if claim == "the_run_limit_is_one_shorter":
        steps -= 1
    stores = []
    slot = start                         # ESI already points at that slot (ADD at 0x5a0986)
    for step in range(steps):
        word = source_words[step] if step < len(source_words) else 0
        if not word:
            break
        skip_out_of_range = claim == "the_out_of_range_id_is_skipped_rather_than_ending_the_run"
        if word >= count and not skip_out_of_range:
            break
        flag_at = ENTRY_FLAG_AT + 1 \
            if claim == "the_entry_flag_comes_from_another_offset" else ENTRY_FLAG_AT
        row_at = rows_at + (word % max(count, 1)) * ENTRY_STRIDE
        if machine.read(row_at + flag_at, 1)[0]:
            stores.append((slot, word))
            slot += 1 if claim != "the_copy_does_not_advance_the_destination" else 0
    return stores


def check(machine, case, claim):
    """Runs one case and diffs both records' bytes against the model's stores."""
    built = seed(machine, case)
    before = {name: (bytes(machine.read(built[name]["record"], RECORD_BLOCK))
                     if built[name]["record"] else b"")
              for name in ("source", "destination")}

    stores = model(machine, case, built, claim)   # before the run: it reads those same blocks
    machine.call(FUNC, case["index"], ecx=built["destination"]["unit"],
                 regs={"eax": built["source"]["unit"]}, limit=CALL_LIMIT)
    if machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"FUN_{FUNC:08x} did not return within the budget")
    for name in ("source", "destination"):
        record = built[name]["record"]
        if not record:
            continue
        wanted = bytearray(before[name])
        if name == "destination":
            for offset, word in stores:
                wanted[RECORD_MODS_AT + offset] = word
        got = bytes(machine.read(record, RECORD_BLOCK))
        if got != bytes(wanted):
            return (f"{name} index={case['index']} rows={case['row_count']}: "
                    f"{diff(before[name], got)} where the model says {bytes(wanted) != got}")
    return None


def diff(before, after):
    changes = [f"+{RECORD_MODS_AT + offset:#x}: {before[RECORD_MODS_AT + offset]:#02x}"
               f"->{after[RECORD_MODS_AT + offset]:#02x}" for offset in range(MOD_COUNT)
               if before[RECORD_MODS_AT + offset] != after[RECORD_MODS_AT + offset]]
    return " ".join(changes) or "no byte moved"


MUTATIONS = ("the_type_word_gate_takes_any_unit", "the_source_record_comes_from_another_field",
             "the_mod_bytes_start_at_another_offset",
             "the_first_free_scan_takes_the_last_clear_byte",
             "the_first_free_scan_when_none_is_clear", "the_stack_word_is_ignored",
             "the_ids_are_read_from_the_destination_unit",
             "the_out_of_range_id_is_skipped_rather_than_ending_the_run",
             "the_entry_flag_comes_from_another_offset", "the_row_count_comes_from_another_field",
             "the_copy_does_not_advance_the_destination", "the_run_limit_is_one_shorter")


def make_case(rng):
    def unit(mods=None, record=True, type_word=1):
        return {"mods": mods if mods is not None
                else [rng.choice((0, 1, 2, 3, 5)) for _ in range(MOD_COUNT)],
                "record": rng.random() < 0.9, "type_word": type_word}

    return {"index": rng.choice((0, 0, 0, 1, 3, 8, 9, 0xFFFF_FFFF)),
            "row_flags": [rng.choice((0, 1, 1)) for _ in range(rng.choice((1, 2, 4, 6)))],
            "row_count": rng.randrange(0, 7), "other_count": rng.choice((0, 4, 9)),
            "source": unit(), "destination": unit()}


def fixed_cases():
    """Cases whose lists or rows make one model defect show."""

    def unit(mods=None, record=True, type_word=1):
        return {"mods": mods if mods is not None else [0] * MOD_COUNT,
                "record": record, "type_word": type_word}

    def case(**overrides):
        base = {"index": 0, "row_flags": [1, 1, 1], "row_count": 3, "other_count": 4,
                "source": unit([1, 2, 0, 0, 0, 0, 0, 0, 0]),
                "destination": unit()}
        base.update(overrides)
        return base

    return [
        case(),                                                           # ids into the free slots
        case(source=unit([1, 5, 2, 0, 0, 0, 0, 0, 0])),                    # an id its row refuses
        case(row_count=2),                                              # an id past the count ends it
        case(row_flags=[1, 0, 1]),                                      # a row whose flag is clear
        case(index=4, destination=unit([7, 7, 7, 0] + [0] * (MOD_COUNT - 4))),
                                                     # a set stack word: slot 0 anyway
        case(destination=unit([7, 0] + [7] * (MOD_COUNT - 2))),          # one free slot late in it
        case(destination=unit([7] * MOD_COUNT)),                         # no free slot at all
        case(source=unit([1, 2], True, 2)),                               # a type word other than 1
        case(destination=unit(record=False)),                            # no record to write into
        case(source=unit([2] * MOD_COUNT)),                                # nine ids, every slot used
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=20261223)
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
    fixed = fixed_cases()
    cases = list(fixed)
    rng = random.Random(args.seed)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    def run(claim):
        for index, case in enumerate(cases):
            try:
                difference = check(machine, case, claim)
            except CaseFailure as err:
                return f"case {index}: {err}"
            if difference:
                return f"case {index}: {difference}"
        return None

    difference = run(None)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} (monster_mods_inherit, "
          f"{len(fixed)} of them fixed)")

    if not args.mutation_check:
        return
    for mutation in MUTATIONS:
        caught = run(mutation)
        if not caught:
            raise SystemExit(f"FAIL mutation {mutation} was not caught")
        print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:150]}")
    print(f"ok: {len(MUTATIONS)} mutations for FUN_{FUNC:08x}")


if __name__ == "__main__":
    main()