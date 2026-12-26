# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0062e9e0 (itemtype_always_magic) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python itemtype_always_magic.py --exe /path/to/game.exe --mutation-check
    cd tools/emu && .venv/bin/python itemtype_always_magic.py --exe /path/to/game.exe --dump ../../tests/itemtype_always_magic_cases.inc

# gaps-runs: 0062e9e0

FUN_0062e9e0 answers whether an ItemTypes row marks its type always-magic
(drops.md:523; d2d's `type.always_magic`, components/rules/items/drops.cpp:89).
Stdcall with the item record on the stack and RET 4. A null record or one
whose first dword is not 4 answers 0 without another call; otherwise it asks
FUN_0062b400 (item_unit_type) for the record's type, and a negative type
answers 0; the type must be signed below the count at [DAT_00744304]+0xbfc;
the row is DAT_00744304's table base at +0xbf8 plus type * 0xe4, and a null
row answers 0 else the zero-extended byte at row +0x14 (0x62e9ea..0x62ea1c).
drops.py reads this getter for every code but only diffs whole drops against
a d2d binary that is not built here, so this harness executes the body
directly: it plants the record, a fake data block with the count and the row
table (rows whose +0x14 and +0x18 bytes differ, plus a decoy byte inside row
0 for the stride mutant) and checks the answer, that the type call happens
exactly when the gates pass, and that nothing is written.

Mutants, each on the model side only: the null record expected to ask the
type anyway; any kind expected past the 4 gate; the bound expected inclusive
of the count; the row index expected without the 0xe4 stride (a decoy byte
inside row 0 answers for type 1); the byte expected at +0x18; the type call's
argument expected as record + 4. Each must fail some case.

`--dump` writes the fixed and seeded cases, with their measured answers, to
tests/itemtype_always_magic_cases.inc for test_itemtype_always_magic.cpp.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

FUNC = 0x62E9E0
TYPE_G = 0x62B400                   # item_unit_type(record), ret 4; asserts on null
DATA_G = 0x744304                   # the item data global: +0xbfc count, +0xbf8 row table

ROW_SIZE = 0xE4
ROWS_MAX = 10

M32 = 0xFFFFFFFF


def s32(value):
    value &= M32
    return value - 0x100000000 if value >= 0x80000000 else value


class Rig:
    """The machine and the log of type calls."""

    def __init__(self, machine):
        self.machine = machine
        self.log = []
        self.type_value = 0
        machine.hook(TYPE_G, self.type_call, 1)

    def type_call(self, machine):
        self.log.append(("type", machine.arg(0) & M32))
        return self.type_value


def plant(machine, case):
    """The record, the data global and the row table; returns the planted bytes."""
    machine.w32(DATA_G, case["data"])
    machine.w32(case["data"] + 0xBFC, case["count"] & M32)
    table_before = b""
    if case["table"]:
        blob = bytearray()
        for index in range((case["count"] + 2) * ROW_SIZE + 16):
            blob.append((case["junk"] ^ (index * 0x9E3779B1)) & 0xFF)
        machine.mu.mem_write(case["table"], bytes(blob))
        for row in range(case["count"] + 2):
            machine.mu.mem_write(case["table"] + row * ROW_SIZE + 0x14,
                                 bytes([case["row_bytes"][row]]))
            decoy = (case["row_bytes"][row] + 0x37) & 0xFF
            machine.mu.mem_write(case["table"] + row * ROW_SIZE + 0x18, bytes([decoy]))
        # the stride mutant reads this byte for type 1 (base + 1 + 0x14)
        stride_decoy = (case["row_bytes"][min(1, case["count"] + 1)] + 0x5B) & 0xFF
        machine.mu.mem_write(case["table"] + 0x15, bytes([stride_decoy]))
        machine.w32(case["data"] + 0xBF8, case["table"])
        table_before = bytes(machine.read(case["table"], (case["count"] + 2) * ROW_SIZE + 16))
    else:
        machine.w32(case["data"] + 0xBF8, 0)
    record_before = b""
    if case["record"]:
        blob = bytearray()
        for index in range(16):
            blob.append((case["junk"] ^ (index * 0x5D93B7C1)) & 0xFF)
        machine.mu.mem_write(case["record"], bytes(blob))
        machine.w32(case["record"], case["kind"])
        record_before = bytes(machine.read(case["record"], 16))
    return record_before, table_before


def expected_log(machine, case, claim):
    record = case["record"] & M32
    if record == 0:
        return [("type", 0)] if claim == "null_record_calls_type" else []
    kind = machine.r32(record)
    if kind != 4 and claim != "kind_any_passes":
        return []
    argument = (record + 4) & M32 if claim == "type_arg_plus_4" else record
    return [("type", argument)]


def expected_answer(machine, case, claim):
    record = case["record"] & M32
    if record == 0:
        return 0
    kind = machine.r32(record)
    if kind != 4 and claim != "kind_any_passes":
        return 0
    if s32(case["type"] & M32) < 0:
        return 0
    count = machine.r32(case["data"] + 0xBFC) & M32
    table = machine.r32(case["data"] + 0xBF8) & M32
    type_value = case["type"] & M32
    within = (type_value <= count) if claim == "bound_inclusive" else s32(type_value) < s32(count)
    if not within or table == 0:
        return 0
    index = type_value if claim == "stride_ignored" else type_value * ROW_SIZE
    offset = 0x18 if claim == "byte_at_plus_18" else 0x14
    return machine.mu.mem_read((table + index + offset) & M32, 1)[0]


def verify(rig, case, claim=None):
    machine = rig.machine
    entry_stack = emu.STACK + emu.STACK_SIZE - 0x1000
    problems = []
    rig.log.clear()
    rig.type_value = case["type"] & M32
    record_before, table_before = plant(machine, case)
    global_before = bytes(machine.read(DATA_G, 4))
    fields_before = bytes(machine.read(case["data"] + 0xBF8, 8))
    # The expectations must come from the planted state, before game.exe runs.
    want_eax = expected_answer(machine, case, claim)
    want_log = expected_log(machine, case, claim)
    machine.call(FUNC, case["record"], limit=50_000)
    if machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
        problems.append("did not return to the stub")
    got_eax = machine.mu.reg_read(emu.UC_X86_REG_EAX) & M32
    if got_eax != (want_eax & M32):
        problems.append(f"EAX {got_eax:#x}, want {want_eax:#x}")
    if (machine.mu.reg_read(emu.UC_X86_REG_ESP) & M32) != entry_stack:
        problems.append("stack not back at its entry")
    if rig.log != want_log:
        for index, (got_entry, expect) in enumerate(zip(rig.log, want_log)):
            if got_entry != expect:
                rendered = " ".join(v if isinstance(v, str) else f"{v:#x}" for v in got_entry)
                wanted = " ".join(v if isinstance(v, str) else f"{v:#x}" for v in expect)
                problems.append(f"call {index}: {rendered}, want {wanted}")
                break
        else:
            problems.append(f"{len(rig.log)} calls, want {len(want_log)}")
    if case["record"]:
        after = bytes(machine.read(case["record"], 16))
        for index in range(16):
            if after[index] != record_before[index]:
                problems.append(f"record byte {index:#x} is {after[index]:#02x}, "
                                f"want {record_before[index]:#02x}")
                break
    if case["table"]:
        size = (case["count"] + 2) * ROW_SIZE + 16
        after = bytes(machine.read(case["table"], size))
        for index in range(size):
            if after[index] != table_before[index]:
                problems.append(f"table byte {index:#x} is {after[index]:#02x}, "
                                f"want {table_before[index]:#02x}")
                break
    if bytes(machine.read(DATA_G, 4)) != global_before:
        problems.append("DATA_G changed")
    if bytes(machine.read(case["data"] + 0xBF8, 8)) != fields_before:
        problems.append("item table pointer or count changed")
    return problems


def fixture_row(machine, case):
    """One frozen row, measured while this case's state is still planted."""
    kind = s32(case["kind"] & M32)
    type_value = s32(case["type"] & M32)
    count = case["count"]
    table = int(bool(case["table"]))
    row_byte = 0
    if table and 0 <= type_value < count:
        row_byte = case["row_bytes"][type_value] & 0xFF
    answer = expected_answer(machine, case, None) & 0xFF
    return f"    {{ {kind}, {type_value}, {count}, {table}, {row_byte}, {answer} }},"


def write_fixture(path, rows):
    """Freeze the measured oracle cases for the C++ test (no game.exe in CI)."""
    lines = [
        "// Generated by tools/emu/itemtype_always_magic.py --dump (stock game.exe 1.14d).",
        "// kind, type, count, table, row_byte, answer",
    ]
    path.write_text("\n".join(lines + rows) + "\n", encoding="utf-8")


def fixed_cases():
    def case(kind=4, type_value=0, count=2, table=True, row_bytes=None, junk=0xA5A5_0000):
        if row_bytes is None:
            row_bytes = [(0x11 + 0x2A * index) & 0xFF for index in range(ROWS_MAX + 2)]
        padded = list(row_bytes)
        while len(padded) < count + 2:
            padded.append((padded[-1] * 7 + 0x2A) & 0xFF)
        return {"kind": kind & M32, "type": type_value & M32, "count": count & M32,
                "table": table, "row_bytes": padded[:count + 2], "junk": junk}

    return [
        case(kind=0),                                                   # null record handled below
        case(kind=3),                                                   # kind 3: no type call
        case(kind=5),                                                   # kind 5: no type call
        case(kind=4, type_value=-1),                                    # a negative type: 0
        case(kind=4, type_value=0, row_bytes=(0x5A, 0xC3, 0x11)),       # row 0 answers 0x5A
        case(kind=4, type_value=1, row_bytes=(0x11, 0xC3, 0x9C)),       # row 1 answers 0xC3
        case(kind=4, type_value=2, count=2),                            # the bound: type == count -> 0
        case(kind=4, type_value=0, table=False),                        # a null table: 0
    ]


def random_cases(rng, count):
    cases = []
    for _ in range(count):
        row_total = rng.randrange(ROWS_MAX + 1)
        count_value = rng.choice((0, 1, row_total))
        cases.append({
            "kind": rng.choice((3, 4, 5, 0, rng.randrange(M32 + 1))),
            "type": rng.choice((-1, -5, 0, 1, row_total - 1, row_total,
                                rng.randrange(M32 + 1))),
            "count": count_value,
            "table": rng.random() >= 0.25,
            "row_bytes": [rng.randrange(256) for _ in range(count_value + 2)],
            "junk": rng.randrange(M32 + 1),
        })
    return cases


CLAIMS = ("null_record_calls_type", "kind_any_passes", "bound_inclusive", "stride_ignored",
          "byte_at_plus_18", "type_arg_plus_4")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261225)
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--mutation-check", action="store_true")
    parser.add_argument("--dump", type=Path, help="write the frozen C++ fixture")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rng = random.Random(args.seed)
    fixed = fixed_cases()
    cases = fixed + random_cases(rng, args.count - len(fixed))
    fixture_rows = []
    for number, case in enumerate(cases):
        if number == 0:
            case["record"] = 0
        else:
            case["record"] = machine.alloc(32)
        case["data"] = machine.alloc(0xC10)
        case["table"] = machine.alloc((case["count"] + 2) * ROW_SIZE + 16) if case["table"] else 0
        if not case["table"] and case["type"] != 0 and 0 <= s32(case["type"]) < case["count"]:
            # a null table still forms row = type * 0xe4 and reads it; keep low memory out of it
            case["type"] = (-2) & M32
        problems = verify(rig, case)
        if problems:
            raise SystemExit(f"case {number}: " + "; ".join(problems))
        if args.dump:
            fixture_rows.append(fixture_row(machine, case))
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} itemtype_always_magic")

    if args.dump:
        write_fixture(args.dump, fixture_rows)
        print(f"wrote {args.dump}")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = None
            for number, case in enumerate(cases):
                problems = verify(rig, case, claim)
                if problems:
                    caught = (number, problems[0])
                    break
            if caught is None:
                raise SystemExit(f"FAIL {claim} not caught")
            print(f"caught FUN_{FUNC:08x}.{claim} — case {caught[0]}: {caught[1]}")
        print("mutants ok")


if __name__ == "__main__":
    main()