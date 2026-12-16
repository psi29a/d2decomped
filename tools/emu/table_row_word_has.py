# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005dd2d0 (table_row_word_has) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python table_row_word_has.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005dd2d0

FUN_005dd2d0 takes the record in ECX and the search value in EDX and answers with
a plain RET. It returns 0 unless, in order: the record is present; its kind dword at
+0 equals 1; its index at +4 is non-negative and below the count at
[[DAT_00744304] + 0xa80]. The row is then [[DAT_00744304] + 0xa78] + index * 0x1a8,
and when that row is nonzero the function scans the eight sign-extended words at
row + 0x170, answering 1 as soon as one equals EDX and 0 once the eight are checked.

The oracle publishes a fake DAT_00744304 block (base at +0xa78, count at +0xa80),
fills each row's eight words at +0x170, and calls the function with a record and a
value. The single observable is EAX (0 or 1).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5DD2D0               # the membership test itself
TABLES_GLOBAL = 0x744304      # DAT_00744304: pointer to the tables block
BASE_OFF = 0xA78              # tables + 0xa78: row base
COUNT_OFF = 0xA80             # tables + 0xa80: row count
ROW_STRIDE = 0x1A8            # bytes per row
LIST_OFF = 0x170              # the eight-word list lives at row + 0x170
LIST_LEN = 8
RECORD_BLOCK = 0x10
TABLES_BLOCK = 0xA90
LIMIT = 2000


def wrap32(value):
    return value & 0xFFFFFFFF


def sign16(value):
    value &= 0xFFFF
    return value - 0x10000 if value & 0x8000 else value


def signed32(value):
    value &= 0xFFFFFFFF
    return value - 0x100000000 if value & 0x80000000 else value


def build_case(machine, case):
    """Lay out the tables block, the rows, and the record; publish DAT_00744304."""
    tables = machine.alloc(TABLES_BLOCK)
    machine.mu.mem_write(tables, bytes(TABLES_BLOCK))
    if case["row_count"]:
        rows = machine.alloc(case["row_count"] * ROW_STRIDE)
        machine.mu.mem_write(rows, bytes(case["row_count"] * ROW_STRIDE))
    else:
        rows = 0
    machine.w32(tables + BASE_OFF, rows)
    machine.w32(tables + COUNT_OFF, case["row_count"])
    for index in range(case["row_count"]):
        row = rows + index * ROW_STRIDE
        for slot in range(LIST_LEN):
            machine.mu.mem_write(row + LIST_OFF + 2 * slot,
                                 struct.pack("<H", case["words"][index][slot] & 0xFFFF))
    record = machine.alloc(RECORD_BLOCK)
    machine.mu.mem_write(record, bytes(RECORD_BLOCK))
    machine.w32(record + 0x0, case["kind"])
    machine.w32(record + 0x4, case["index"])
    machine.w32(TABLES_GLOBAL, tables)
    return record


def predict(case):
    """The expected answer, from inputs only."""
    if case["kind"] != 1:
        return 0
    index = case["index"]
    if index < 0:
        return 0
    if index >= case["row_count"]:
        return 0
    for word in case["words"][index]:
        if sign16(word) == signed32(case["value"]):
            return 1
    return 0


def mutated_predict(name, case):
    """What a bent model would answer; each bend must diverge somewhere."""
    in_range = case["kind"] == 1 and 0 <= case["index"] < case["row_count"]
    if name == "kind_test_dropped":
        return predict(dict(case, kind=1))
    if name == "only_first_word_checked":
        if in_range:
            return 1 if sign16(case["words"][case["index"]][0]) == signed32(case["value"]) else 0
        return 0
    if name == "list_length_is_nine":
        if in_range:
            words = list(case["words"][case["index"]]) + [0]
            return 1 if any(sign16(w) == signed32(case["value"]) for w in words) else 0
        return 0
    if name == "offset_is_one_seventy_two":
        if in_range:
            # the list read one word early: the word at row + 0x16e, zero here,
            # then the original first seven words (the eighth is not read)
            words = [0] + case["words"][case["index"]][:7]
            return 1 if any(sign16(w) == signed32(case["value"]) for w in words) else 0
        return 0
    if name == "word_zero_extended":
        if in_range:
            # MOVZX instead of MOVSX: the word keeps its low 16 bits, so a negative
            # word fails to match a negative 32-bit value.
            return 1 if any((w & 0xFFFF) == (case["value"] & 0xFFFFFFFF)
                            for w in case["words"][case["index"]]) else 0
        return 0
    if name == "always_one":
        return 1
    return predict(case)


MUTATIONS = {
    "kind_test_dropped": "the kind-1 test at +0 is skipped",
    "only_first_word_checked": "only the first word of the list is compared",
    "list_length_is_nine": "the scan runs over nine words",
    "offset_is_one_seventy_two": "the list is read one word too early",
    "word_zero_extended": "the word is zero-extended instead of sign-extended",
    "always_one": "the function answers 1 whatever the inputs",
}


def make_case(rng):
    row_count = rng.choice([1, 2, 4])
    words = []
    for _ in range(row_count):
        row = [rng.choice([0, 1, 5, -3, 0x2a]) for _ in range(LIST_LEN)]
        words.append(row)
    # aim the value at a word that is present or clearly absent
    if rng.random() < 0.6 and row_count:
        index = rng.randrange(row_count)
        value = rng.choice([words[index][rng.randrange(LIST_LEN)], 0x77])
    else:
        value = rng.choice([0, 1, 5, -3, 0x2a, 0x77])
    return {
        "kind": rng.choice([1, 1, 2]),
        "index": rng.choice([0, 1, 3, -1]),
        "row_count": row_count,
        "words": words,
        "value": value,
    }


FIXED_CASES = [
    {"kind": 1, "index": 0, "row_count": 1,
     "words": [[3, 1, 2, 3, 4, 5, 6, 7]], "value": 3},    # match in slot 0
    {"kind": 1, "index": 0, "row_count": 1,
     "words": [[0, 1, 2, 0, 4, 5, 6, 3]], "value": 3},    # match in the last slot
    {"kind": 1, "index": 0, "row_count": 1,
     "words": [[1, 2, 3, 4, 5, 6, 7, 8]], "value": 0},    # no match, value 0
    {"kind": 2, "index": 0, "row_count": 1,
     "words": [[3, 1, 2, 3, 4, 5, 6, 7]], "value": 3},    # kind is not 1
    {"kind": 1, "index": -1, "row_count": 1,
     "words": [[3, 1, 2, 3, 4, 5, 6, 7]], "value": 3},    # negative index
    {"kind": 1, "index": 5, "row_count": 2,
     "words": [[3, 1, 2, 3, 4, 5, 6, 7], [3, 1, 2, 3, 4, 5, 6, 7]], "value": 3},  # index past count
    {"kind": 1, "index": 1, "row_count": 2,
     "words": [[9, 9, 9, 9, 9, 9, 9, 9], [3, 1, 2, 3, 4, 5, 6, 7]], "value": 3},  # second row matches
    {"kind": 1, "index": 0, "row_count": 1,
     "words": [[-3, 1, 2, 3, 4, 5, 6, 7]], "value": -3},   # negative word, sign-extended match
    {"kind": 1, "index": 0, "row_count": 1,
     "words": [[-3, 1, 2, 3, 4, 5, 6, 7]], "value": 65533},  # 0xfffd does not match -3
]


def run(machine, case):
    """One call; the observable is EAX."""
    record = build_case(machine, case)
    value = machine.call(FUNC, ecx=record, edx=case["value"], limit=LIMIT)
    eip = machine.mu.reg_read(UC_X86_REG_EIP)
    if eip != emu.RET_MAGIC:
        raise SystemExit(f"FUN_{FUNC:08x} did not return cleanly: eip=0x{eip:08x}")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
        raise SystemExit(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")
    return wrap32(value)


def check_case(machine, case):
    want = predict(case)
    got = run(machine, case)
    if got != want:
        raise SystemExit(f"case {case}: EAX is {got}, the model says {want}")


def mutated_check(machine, name, case):
    """One bent-expectation run against the real function; None when it matches."""
    bent = mutated_predict(name, case)
    got = run(machine, case)
    if got == bent:
        return None
    return f"the real run answered {got}, the bent model says {bent}"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=20261215)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rng = random.Random(args.seed)
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    for index, case in enumerate(cases):
        try:
            check_case(machine, case)
        except SystemExit as stop:
            raise SystemExit(f"case {index}: {stop}") from None
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} table_row_word_has")

    if not args.mutation_check:
        return

    uncaught = []
    for name, reason in MUTATIONS.items():
        caught_at = None
        for index, case in enumerate(FIXED_CASES):
            problem = mutated_check(machine, name, case)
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