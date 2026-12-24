# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's keyconfig pair test, FUN_00469d90.

    cd tools/emu
    (ulimit -v 8000000; timeout 300 .venv/bin/python -u keyconfig_pair_has_key.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 00469d90

ECX a function, EDX a slot. The body walks the 114 ten-byte records controls.md
describes at 0x7a6f90 — `{i32 function, u16 key, i32 slot}`, the function at
+0, the key word at +4 and the slot at +6 — and stops on the first record whose
function and slot both equal the arguments. That record's key decides: 1 when
the key is a real virtual key and 0 when it is the 0xffff "none". A pair with no
record answers 0 too, so the answer reads "this pair has a key".

The guard record just past the 114th sits at 0x7a7404; its slot field at
0x7a740a is the loop bound (`CMP EAX,0x7a740a; JL`) that keeps it out of the scan.

The oracle writes a random table per case, calls the function and compares the
answer against a model computed from that table. It checks the answer, the
preserved ESI/EBX/EDI/EBP/EDX, ECX carrying the same answer out (both exits do
`XOR ECX,ECX` then `SETNZ CL`), `ESP` after the plain `RET` and the stop at
RET_MAGIC.
"""
import argparse
import hashlib
import random
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EBX, UC_X86_REG_EBP, UC_X86_REG_ECX, UC_X86_REG_EDX
from unicorn.x86_const import UC_X86_REG_EDI, UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x469D90
TABLE = 0x7A6F90                          # the 114 records (controls.md "The table")
ENTRY = 10                                # bytes per record
COUNT = 114
FUNC_OFF, KEY_OFF, SLOT_OFF = 0x0, 0x4, 0x6
KEY_NONE = 0xFFFF                         # "no key bound"
END = TABLE + ENTRY * COUNT               # 0x7a7404: the guard record base, one past the 114th
GUARD = END                               # written, and out of the scan; loop bound is GUARD + SLOT_OFF
KEY_FIELD = TABLE + KEY_OFF               # 0x7a6f94, what the match leg reads through
NONE = 0
YES = 1
EBX_IN, ESI_IN, EDI_IN, EBP_IN = 0x5150, 0x8182, 0x9192, 0x41424344
CALL_LIMIT = 4000


class CaseFailure(Exception):
    pass


class Case:
    """One call: the pair asked for, the table to scan and the record just past it."""

    def __init__(self, function, slot, records, guard):
        self.function = function
        self.slot = slot
        self.records = records
        self.guard = guard


def write_table(machine, case):
    """The 114 records and the guard record, as the game.exe layout wants them."""
    for index, (function, key, slot) in enumerate(case.records):
        machine.mu.mem_write(TABLE + ENTRY * index, struct.pack("<IHI", function & 0xFFFFFFFF,
                                                                key & 0xFFFF, slot & 0xFFFFFFFF))
    function, key, slot = case.guard
    machine.mu.mem_write(GUARD, struct.pack("<IHI", function & 0xFFFFFFFF, key & 0xFFFF,
                                            slot & 0xFFFFFFFF))


def matches(record, function, slot):
    """Both fields equal, as the dword compares at 0x469d98 and 0x469d9d ask."""
    return record[0] == function and record[2] == slot


def model(case, claim=None):
    """The answer from the case alone."""
    function = case.function & 0xFFFFFFFF
    slot = case.slot & 0xFFFFFFFF
    records = case.records
    if claim == "scan_from_the_second":
        records = records[1:]
    elif claim == "reads_one_record_past_the_end":
        records = records + [case.guard]
    elif claim == "last_record_skipped":
        records = records[:-1]
    if claim == "slot_field_offset_wrong":
        records = [(r[0], r[1], r[1]) for r in records]

    def hit(record):
        if claim in ("slot_high_word_ignored", "function_high_word_ignored"):
            return ((record[0] & 0xFFFF) == (function & 0xFFFF)
                    and (record[2] & 0xFFFF) == (slot & 0xFFFF))
        return matches(record, function, slot)

    if claim == "slot_ignored_for_the_answer":
        for record in case.records:
            if record[0] == function and record[1] != KEY_NONE:
                return YES
        return NONE

    for record in records:
        if not hit(record):
            continue
        if claim == "keep_scanning_past_a_bound_miss":
            if record[1] == KEY_NONE:
                continue
            return YES
        if claim == "key_none_counts_as_bound":
            return YES
        if claim == "bound_returns_zero":
            return NONE
        if claim == "returns_the_key":
            return record[1] & 0xFFFF
        return NONE if record[1] == KEY_NONE else YES
    if claim == "no_match_returns_one":
        return YES
    return NONE


CLAIMS = (
    "key_none_counts_as_bound",
    "keep_scanning_past_a_bound_miss",
    "slot_ignored_for_the_answer",
    "returns_the_key",
    "reads_one_record_past_the_end",
    "last_record_skipped",
    "slot_high_word_ignored",
    "function_high_word_ignored",
    "no_match_returns_one",
    "bound_returns_zero",
    "scan_from_the_second",
    "slot_field_offset_wrong",
)


def rec(function, key, slot):
    return (function, key, slot)


def random_table(rng, pairs):
    """114 records: `pairs` planted at spread-out indices, the rest random."""
    records = [rec(rng.getrandbits(32), rng.getrandbits(16), rng.getrandbits(32))
               for _ in range(COUNT)]
    for index, pair in pairs:
        records[index] = pair
    return records


def fixed_cases():
    """(name, Case): a bound hit, an unbound first match, a miss, the edges, wide fields."""
    filler = random.Random(0x469D90)
    return [
        ("bound_first_record", Case(5, 1, random_table(filler, [(0, rec(5, 0x41, 1))]),
                                    rec(0x77, 0x42, 0))),
        ("unbound_first_match", Case(5, 1, random_table(filler, [(0, rec(5, KEY_NONE, 1)),
                                                                 (1, rec(5, 0x42, 1))]),
                                     rec(0x77, 0x42, 0))),
        ("no_record_matches", Case(9, 3, random_table(filler, []), rec(0x77, 0x42, 0))),
        ("match_in_the_last_record",
         Case(7, 0, random_table(filler, [(COUNT - 1, rec(7, 0x43, 0))]), rec(0x77, 0x42, 0))),
        ("match_just_past_the_end", Case(7, 0, random_table(filler, []), rec(7, 0x43, 0))),
        ("slot_high_word_differs",
         Case(5, 0, random_table(filler, [(0, rec(5, 0x44, 0x00010000))]), rec(0x77, 0x42, 0))),
        ("function_high_word_differs",
         Case(0, 1, random_table(filler, [(0, rec(0x00010000, 0x45, 1))]), rec(0x77, 0x42, 0))),
        ("two_slots_of_one_function",
         Case(5, 1, random_table(filler, [(0, rec(5, 0x41, 0)), (1, rec(5, 0x42, 1))]),
              rec(0x77, 0x42, 0))),
        ("unbound_and_no_later_match",
         Case(5, 1, random_table(filler, [(0, rec(5, KEY_NONE, 1))]), rec(0x77, 0x42, 0))),
        ("the_other_slot_is_bound",
         Case(5, 0, random_table(filler, [(0, rec(5, KEY_NONE, 0)), (1, rec(5, 0x42, 1))]),
              rec(0x77, 0x42, 0))),
    ]


def random_cases(rng, count):
    cases = []
    for _ in range(count):
        function = rng.randrange(0, 0x40)
        slot = rng.randrange(0, 2)
        pairs = []
        for index in sorted(rng.sample(range(COUNT), rng.randrange(0, 4))):
            key = rng.choice([KEY_NONE, rng.randrange(0, 0x105), rng.getrandbits(16)])
            pairs.append((index, rec(rng.choice([function, rng.getrandbits(32)]), key,
                                     rng.choice([slot, rng.getrandbits(32)]))))
        guard = rec(rng.choice([function, rng.getrandbits(32)]), rng.getrandbits(16),
                    rng.choice([slot, rng.getrandbits(32)]))
        cases.append(("random", Case(function, slot, random_table(rng, pairs), guard)))
    return cases


def describe(case):
    return f"function={case.function:#x} slot={case.slot:#x} records={len(case.records)}"


def verify(machine, case, claim=None):
    """One real call against the model, or against a bent model when a claim is given."""
    write_table(machine, case)
    want = model(case, claim)
    sp = emu.STACK + emu.STACK_SIZE - 0x1000 - 4
    answer = machine.call(ADDR, ecx=case.function, edx=case.slot, limit=CALL_LIMIT,
                          regs={"ebx": EBX_IN, "esi": ESI_IN, "edi": EDI_IN, "ebp": EBP_IN})
    diffs = []
    if answer != (want & 0xFFFFFFFF):
        diffs.append(f"the call answered {answer:#x}, the model wants {want & 0xFFFFFFFF:#x}")
    if machine.mu.reg_read(UC_X86_REG_ESP) != sp + 4:
        diffs.append(f"ESP left at {machine.mu.reg_read(UC_X86_REG_ESP):#x}, the plain RET wants "
                     f"{sp + 4:#x}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {machine.mu.reg_read(UC_X86_REG_EIP):#x}")
    for register, name, value in ((UC_X86_REG_ESI, "ESI", ESI_IN), (UC_X86_REG_EBX, "EBX", EBX_IN),
                                  (UC_X86_REG_EDI, "EDI", EDI_IN), (UC_X86_REG_EBP, "EBP", EBP_IN),
                                  (UC_X86_REG_EDX, "EDX", case.slot & 0xFFFFFFFF),
                                  (UC_X86_REG_ECX, "ECX", want & 0xFFFFFFFF)):
        if machine.mu.reg_read(register) != value:
            diffs.append(f"{name} left at {machine.mu.reg_read(register):#x}, the body wants "
                         f"{value:#x}")
    if diffs:
        raise CaseFailure(f"{describe(case)}: " + "; ".join(diffs))
    return 0


def main():
    parser = argparse.ArgumentParser(description="the keyconfig pair test of game.exe")
    parser.add_argument("--exe", default="../../../deps/bin/game.exe")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261214)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    exe = Path(args.exe)
    if not exe.exists():
        raise SystemExit(f"no {exe}")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe ({digest})")

    machine = emu.Emu(str(exe))
    rng = random.Random(args.seed)
    cases = fixed_cases()
    cases += random_cases(rng, max(0, args.count - len(cases)))

    for number, (name, case) in enumerate(cases):
        try:
            verify(machine, case)
        except CaseFailure as err:
            raise SystemExit(f"case {number} {name} failed: {err}") from None
    print(f"ok: {len(cases)} cases for FUN_00469d90 keyconfig_pair_has_key")

    if args.mutation_check:
        for claim in CLAIMS:
            found = None
            for number, (name, case) in enumerate(cases):
                try:
                    verify(machine, case, claim)
                except CaseFailure as err:
                    found = (number, name, str(err))
                    break
            if found is None:
                raise SystemExit(f"mutant {claim} was not caught")
            number, name, note = found
            print(f"caught FUN_00469d90.{claim} — case {number} {name}: {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()