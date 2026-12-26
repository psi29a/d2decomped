# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0062ea30 (itemtype_always_normal) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python itemtype_always_normal.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0062ea30

FUN_0062ea30 answers whether an ItemTypes row marks its type always-normal
(drops.py's fifth flag; d2d's `type.always_normal`, components/rules/items/
drops.cpp:92). Stdcall with the item record on the stack and RET 4, and it
differs from its sibling FUN_0062e9e0 in two ways: the byte it reads is at
row +0x16, and every gate failure answers 1 (mov eax,1 at 0x62ea6f), not 0.
A null record or one whose first dword is not 4 answers 1 without another
call; otherwise it asks FUN_0062b400 (item_unit_type) for the record's type,
a negative type answers 1; the type must be signed below the count at
[DAT_00744304]+0xbfc; the row is DAT_00744304's table base at +0xbf8 plus
type * 0xe4, and a null row answers 1 else the zero-extended byte at row
+0x16 (0x62ea3a..0x62ea6c). drops.py reads this getter for every code but
only diffs whole drops against a d2d binary that is not built here, so this
harness executes the body directly: it plants the record, a fake data block
with the count and the row table (rows whose +0x14, +0x16 and +0x18 bytes
all differ, plus a decoy byte inside row 0 for the stride mutant) and checks
the answer — 1 on every failed gate, the row's byte otherwise — that the type
call happens exactly when the gates pass, and that nothing is written.

Mutants, each on the model side only: the null record expected to ask the
type anyway; any kind expected past the 4 gate; the bound expected inclusive
of the count; the row index expected without the 0xe4 stride (a decoy byte
inside row 0 answers for type 1); the byte expected at +0x14, the sibling's
offset; a failed gate expected to answer 0 like the sibling; the type call's
argument expected as record + 4. Each must fail some case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

FUNC = 0x62EA30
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
                                 bytes([case["row_bytes"][row][0]]))
            machine.mu.mem_write(case["table"] + row * ROW_SIZE + 0x16,
                                 bytes([case["row_bytes"][row][1]]))
            decoy = (case["row_bytes"][row][1] + 0x37) & 0xFF
            machine.mu.mem_write(case["table"] + row * ROW_SIZE + 0x18, bytes([decoy]))
        # the stride mutant reads this byte for type 1 (base + 1 + 0x16)
        stride_decoy = ((case["row_bytes"][min(1, case["count"] + 1)][1] + 0x5B) & 0xFF)
        machine.mu.mem_write(case["table"] + 0x17, bytes([stride_decoy]))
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


def gates_pass(case, claim):
    """Whether the model's scan gets past the kind and type gates."""
    if case["record"] == 0:
        return False, False                                   # a failed gate even when called anyway
    if machine_kind(case) != 4 and claim != "kind_any_passes":
        return False, False
    if s32(case["type"] & M32) < 0:
        return True, False
    count = case["count"] & M32
    type_value = case["type"] & M32
    within = (type_value <= count) if claim == "bound_inclusive" else s32(type_value) < s32(count)
    return True, within


def machine_kind(case):
    """The record's first dword as the model knows it."""
    return case["kind"] & M32


def expected_log(machine, case, claim):
    record = case["record"] & M32
    if record == 0 and claim != "null_record_calls_type":
        return []
    if record != 0 and machine_kind(case) != 4 and claim != "kind_any_passes":
        return []
    argument = (record + 4) & M32 if claim == "type_arg_plus_4" else record
    return [("type", argument)]


def expected_answer(machine, case, claim):
    reached, within = gates_pass(case, claim)
    if not reached:
        return 0 if claim == "gates_answer_zero" else 1
    if s32(case["type"] & M32) < 0 or not within or case["table"] == 0:
        return 0 if claim == "gates_answer_zero" else 1
    type_value = case["type"] & M32
    index = type_value if claim == "stride_ignored" else type_value * ROW_SIZE
    offset = 0x14 if claim == "byte_at_plus_14" else 0x16
    return machine.mu.mem_read((case["table"] + index + offset) & M32, 1)[0]


def verify(rig, case, claim=None):
    machine = rig.machine
    entry_stack = emu.STACK + emu.STACK_SIZE - 0x1000
    problems = []
    rig.log.clear()
    rig.type_value = case["type"] & M32
    record_before, table_before = plant(machine, case)
    machine.call(FUNC, case["record"], limit=50_000)
    if machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
        problems.append("did not return to the stub")
    want_eax = expected_answer(machine, case, claim)
    got_eax = machine.mu.reg_read(emu.UC_X86_REG_EAX) & M32
    if got_eax != (want_eax & M32):
        problems.append(f"EAX {got_eax:#x}, want {want_eax:#x}")
    if (machine.mu.reg_read(emu.UC_X86_REG_ESP) & M32) != entry_stack:
        problems.append("stack not back at its entry")
    want_log = expected_log(machine, case, claim)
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
    return problems


def fixed_cases():
    def case(kind=4, type_value=0, count=2, table=True, row_bytes=None, junk=0xA5A5_0000):
        if row_bytes is None:
            row_bytes = [((0x11 + 0x2A * index) & 0xFF, (0x3D + 0x1F * index) & 0xFF)
                         for index in range(ROWS_MAX + 2)]
        padded = list(row_bytes)
        while len(padded) < count + 2:
            last = padded[-1]
            padded.append(((last[0] * 7 + 0x2A) & 0xFF, (last[1] * 5 + 0x13) & 0xFF))
        return {"kind": kind & M32, "type": type_value & M32, "count": count & M32,
                "table": table, "row_bytes": padded[:count + 2], "junk": junk}

    return [
        case(kind=0),                                                   # null record handled below
        case(kind=3),                                                   # kind 3: answers 1
        case(kind=5),                                                   # kind 5: answers 1
        case(kind=4, type_value=-1),                                    # a negative type: 1
        case(kind=4, type_value=0, row_bytes=((0x5A, 0xA7), (0x11, 0xC3), (0x9C, 0x66))),
        case(kind=4, type_value=1, row_bytes=((0x11, 0x22), (0xC3, 0xEE), (0x9C, 0x44))),
        case(kind=4, type_value=2, count=2),                            # the bound: type == count -> 1
        case(kind=4, type_value=0, table=False),                        # a null table: 1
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
            "row_bytes": [(rng.randrange(256), rng.randrange(256))
                          for _ in range(count_value + 2)],
            "junk": rng.randrange(M32 + 1),
        })
    return cases


CLAIMS = ("null_record_calls_type", "kind_any_passes", "bound_inclusive", "stride_ignored",
          "byte_at_plus_14", "gates_answer_zero", "type_arg_plus_4")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261225)
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--mutation-check", action="store_true")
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
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} itemtype_always_normal")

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