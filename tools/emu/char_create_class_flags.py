#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00431e70: the character-class flag block of the frontend record.

    cd tools/emu && .venv/bin/python char_create_class_flags.py \
        --exe /path/to/game.exe --mutation-check

Disassembly (0x00431e70..0x00431eeb, `ret`, measured 2026-12-23). The class arrives in AL and no
stack word goes with it: both call sites, `0x00433e05` in FUN_00433bf0 (a byte read back from
`0x70cb80`) and `0x00434a61` in FUN_00434a00 (`[EBP + 8]`), pass it in AL alone.

```asm
00431e70  MOV ECX,DWORD PTR [0x007795d4]    ; the frontend record; no null check anywhere
00431e76  MOV BYTE PTR [ECX + 0x1ee],AL     ; the class itself, whatever it is
00431e82  XOR CL,CL                         ; from here on CL is the zero the seven stores use
00431e84  CMP AL,CL
00431e86..00431ece  MOV BYTE PTR [record + n],CL   for n = 0x85,0x89,0x88,0x87,0x86,0x8a,0x8b
00431ed4  JNE 0x00431ee3                    ; a class of zero leaves that block at once
00431ed6  MOV EAX,[0x007795d4] / MOV BYTE PTR [EAX + 0x85],1 / RET     ; class 0
00431ee3  CMP AL,4 ... 0x89 = 1             ; class 4
          CMP AL,2 ... 0x88 = 1             ; class 2
          CMP AL,3 ... 0x86 = 1             ; class 3
          CMP AL,1 ... 0x87 = 1             ; class 1
          CMP AL,5 ... 0x8a = 1             ; class 5
          CMP AL,6 ... 0x8b = 1             ; class 6; anything else returns with all seven clear
```

Each store re-reads `DAT_007795d4`, and no call runs in between, so the record is one throughout.
The mapping is not in order: classes 1 and 3 exchange their bytes, which is why src-frontier.md's
row lists it as (0 +0x85, 1 +0x87, 2 +0x88, 3 +0x86, 4 +0x89, 5 +0x8a, 6 +0x8b).

EAX is part of the claim: the record pointer lands in EAX on the class-0 arm (`MOV EAX,[...]` at
0x431ed6) and on the arms for classes 3 and 5, while every other exit returns the caller's EAX
untouched — including its high bytes, since only AL is ever written.

The observable is therefore the whole record: a byte-for-byte image of it after the call, against a
model that applies the class store, the clearing and the one flag from the case's inputs alone, plus
EAX. Guards around both fields catch a write that runs past them.

# gaps-runs: 00431e70
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00431E70
RECORD_GLOBAL = 0x007795D4                  # the frontend record; read again for every store

CLASS_OFF = 0x1EE                           # where the class byte itself goes
FLAGS_FIRST = 0x85                          # the seven flag bytes, in address order
FLAG_COUNT = 7
RECORD_SIZE = 0x200
CALL_LIMIT = 20000

# The arm each class takes: class -> the offset it sets to 1. Anything else clears all seven.
ARMS = {0: 0x85, 1: 0x87, 2: 0x88, 3: 0x86, 4: 0x89, 5: 0x8A, 6: 0x8B}
# The arms that load the record into EAX on the way out; the rest hand back the caller's EAX.
EAX_ARMS = (0, 3, 5)

CLAIMS = (
    "class_byte_not_stored",
    "class_byte_stored_as_a_word",
    "flags_not_cleared",
    "clear_range_short_by_one",
    "clear_range_starts_one_late",
    "clear_range_wide_on_both_sides",
    "arms_read_in_order",
    "classes_one_and_three_swapped",
    "class_four_arm_skipped",
    "unknown_class_sets_the_first_flag",
    "unknown_class_stores_nothing",
    "class_zero_arm_missing",
    "eax_is_the_record_for_every_class",
    "eax_is_the_callers_own_for_every_class",
)


class CaseFailure(Exception):
    pass


def initial_image(case):
    """The record's bytes before the call: a fixed pattern with the case's own fields in it."""
    image = bytearray((index * 7 + 29) & 0xFF for index in range(RECORD_SIZE))
    image[CLASS_OFF] = case["class_byte"] & 0xFF
    for offset in range(FLAG_COUNT):
        image[FLAGS_FIRST + offset] = case["flags"][offset] & 0xFF
    return image


def model(case, claim=None):
    """The record's bytes and EAX at the exit."""
    image = bytearray(initial_image(case))
    kind = case["class"] & 0xFF

    def store(offset, value):
        """One byte of the predicted image."""
        image[offset] = value & 0xFF

    if claim != "class_byte_not_stored" and not (claim == "unknown_class_stores_nothing"
                                                 and kind not in ARMS):
        store(CLASS_OFF, kind)
        if claim == "class_byte_stored_as_a_word":
            store(CLASS_OFF + 1, 0)

    clearing = range(FLAGS_FIRST, FLAGS_FIRST + FLAG_COUNT)
    if claim == "clear_range_short_by_one":
        clearing = range(FLAGS_FIRST, FLAGS_FIRST + FLAG_COUNT - 1)
    elif claim == "clear_range_starts_one_late":
        clearing = range(FLAGS_FIRST + 1, FLAGS_FIRST + FLAG_COUNT)
    elif claim == "clear_range_wide_on_both_sides":
        clearing = range(FLAGS_FIRST - 1, FLAGS_FIRST + FLAG_COUNT + 1)
    if claim != "flags_not_cleared":
        for offset in clearing:
            store(offset, 0)

    arms = dict(ARMS)
    if claim == "arms_read_in_order":
        arms = {kind_index: FLAGS_FIRST + kind_index for kind_index in range(FLAG_COUNT)}
    elif claim == "classes_one_and_three_swapped":
        arms[1], arms[3] = ARMS[3], ARMS[1]
    elif claim == "class_four_arm_skipped":
        del arms[4]
    elif claim == "class_zero_arm_missing":
        del arms[0]

    if kind in arms:
        store(arms[kind], 1)
    elif claim == "unknown_class_sets_the_first_flag":
        store(FLAGS_FIRST, 1)

    eax = incoming(case)
    if claim != "eax_is_the_callers_own_for_every_class":
        arms_eax = EAX_ARMS if claim != "eax_is_the_record_for_every_class" else range(0x100)
        if kind in arms_eax:
            eax = case["record"] & 0xFFFFFFFF
    return image, eax


def fixed_cases():
    """Every class the table knows, three it does not, and flags that have to be cleared."""
    base = {"class_byte": 0x5A, "flags": [3, 9, 4, 12, 7, 8, 6], "eax_high": 0xDEAD_0000}

    def case(kind, **overrides):
        """One case: its class, and any field the caller would have left behind."""
        return {**base, "class": kind, **overrides}

    return [
        case(0),                                                                      # class 0 leaves early
        case(1),                                                                      # the odd mapping starts here
        case(2),
        case(3),                                                                      # its byte is +0x86, and EAX
        case(4),
        case(5),                                                                      # its byte is +0x8a, and EAX
        case(6),                                                                      # the last byte of the range
        case(7, flags=[0] * FLAG_COUNT),                                              # past the table: nothing set
        case(0xFF, flags=[255] * FLAG_COUNT, eax_high=0),                            # the -1 a caller's byte holds
        case(0x80, flags=[1, 1, 1, 1, 1, 1, 1], class_byte=0,                        # only AL is ever written
             eax_high=0x1234_5600),
    ]


def random_cases(count, seed):
    """Classes on and off the table, with flags and a caller's EAX of its own."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        kind = rng.choice([rng.randrange(0, 8), rng.randrange(0, 0x100), rng.randrange(0xF0, 0x100)])
        cases.append({"class": kind,
                      "class_byte": rng.randrange(0, 0x100),
                      "flags": [rng.randrange(0, 4) for _ in range(FLAG_COUNT)],
                      "eax_high": rng.choice([0, rng.randrange(0x10000) << 8,
                                              rng.randrange(0x10000) << 24]),
                      "record": 0})
    return cases


def incoming(case):
    """The EAX the call starts with: this case's class in its low byte over the caller's own."""
    return ((case["eax_high"] & 0xFFFFFF00) | (case["class"] & 0xFF)) & 0xFFFFFFFF


def prepare(machine, case):
    """Lay the record out with this case's fields and point the global at it."""
    image = initial_image(case)
    record = machine.alloc(RECORD_SIZE)
    machine.mu.mem_write(record, bytes(image))
    machine.w32(RECORD_GLOBAL, record)
    case["record"] = record
    return image


def verify(machine, case, claim=None):
    """Run one class and diff the whole record image and EAX against the model."""
    prepare(machine, case)
    eax = machine.call(FUNC, regs={"EAX": incoming(case)}, limit=CALL_LIMIT)
    got = machine.read(case["record"], RECORD_SIZE)
    want_image, want_eax = model(case, claim)
    diffs = []
    if bytes(got) != bytes(want_image):
        for index, (got_byte, want_byte) in enumerate(zip(got, want_image)):
            if got_byte != want_byte:
                diffs.append(f"record +{index:#x}: {got_byte:#02x} want {want_byte:#02x}")
                break
    if eax != want_eax:
        diffs.append(f"eax={eax:#x} want {want_eax:#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def run_suite(machine, cases, claim=None):
    for index, case in enumerate(cases):
        try:
            verify(machine, case, claim)
        except CaseFailure as failure:
            raise CaseFailure(f"{failure} [case {index}, class {case['class']}]") from None


def main():
    """Run the cases and the planted-defect check."""
    parser = argparse.ArgumentParser(description="Oracle for FUN_00431e70 (char_create_class_flags)")
    parser.add_argument("--exe", required=True, help="path to stock 1.14d Game.exe")
    parser.add_argument("--count", type=int, default=40, help="minimum total cases to run")
    parser.add_argument("--seed", type=int, default=20261223, help="PRNG seed")
    parser.add_argument("--mutation-check", action="store_true", help="verify planted model bugs fail")
    args = parser.parse_args()

    digest = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected exe sha256: {digest}")

    machine = emu.Emu(args.exe)
    cases = random_cases(args.count, args.seed)
    run_suite(machine, cases)
    print(f"FUN_00431e70 (char_create_class_flags): {len(cases)} cases ok")

    if args.mutation_check:
        escaped = []
        for claim in CLAIMS:
            try:
                run_suite(machine, cases, claim=claim)
            except CaseFailure:
                print(f"  mutation {claim}: caught")
            else:
                print(f"  mutation {claim}: ESCAPED")
                escaped.append(claim)
        if escaped:
            raise SystemExit(f"escaped mutations: {', '.join(escaped)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())