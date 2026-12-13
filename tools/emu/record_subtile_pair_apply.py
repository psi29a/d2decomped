# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00650aa0 (record_subtile_pair_apply) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python record_subtile_pair_apply.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00650aa0

FUN_00650aa0 applies a subtile pair to a record. EAX holds the record, two stack
words follow (arg1 a room pointer, arg2 a packed pair whose low and high words are
the two coordinates) and the call is `ret 0xc`; XrefsTo for the entry (measured
2026-12-13) finds one caller, FUN_00650c20, which packs its own args 4 and 5 into
that dword.

The record's dword at +0x30 picks the arm: when it is non-null and its first dword
is 3 the record carries grid stamp fields, and the pair goes to `FUN_0064eba0`
(grid_clear_shape_bits) when the pair is (0, 0) or to `FUN_0064eed0`
(grid_stamp_pair_relay) otherwise, both with the shape word at +0x44. With the
pointer null or its word elsewhere the unit fields take the place and `FUN_0064ec10`
lifts the pattern or `FUN_0064efa0` (unit_coll_move) moves it, both with the shape
word at +0x48. In both arms EDX carries the word at +2 and the first stack dword is
the word at +6, then arg1 and the two pair words.

Then bit 0 of +0x34 is taken when +0x1c differs from arg1, `FUN_0064fb90` sets the
dynamic pair from ((lo << 16) + 0x8000, (hi << 16) + 0x8000) with arg1 on the
stack, and a pair that is not (0, 0) is put to `FUN_00463740` with arg1 in ECX, the
low word in EDX and the high word on the stack: a zero answer runs the assert trio
(`FUN_00408090` with id 0x4cc, `FUN_00408a60`, `FUN_00681e09` with -1) and the run
carries on. `FUN_006507b0` ends the record on its own spot and one comes back.

The oracle hooks the seven callees with their real stack cleanups (5, 5, 6, 6, 3, 1
and 0 dwords) plus the three assert helpers, records each call tuple and answers
from the case. The model predicts the call sequence in order, the return word and
the record bytes; the record outside the touched words stays a fixed pattern and
guard blocks around it stay poisoned. `--mutation-check` plants one defect at a
time in that prediction and requires each of them to be caught.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x650AA0
CLEAR_SHAPE = 0x64EBA0             # FUN_0064eba0 (grid_clear_shape_bits)
LIFT_PATTERN = 0x64EC10            # FUN_0064ec10, the pattern lift
STAMP_RELAY = 0x64EED0             # FUN_0064eed0 (grid_stamp_pair_relay)
UNIT_MOVE = 0x64EFA0               # FUN_0064efa0 (unit_coll_move)
SET_PAIR = 0x64FB90                # FUN_0064fb90, the dynamic-pair setter
ACCEPTS = 0x463740                 # FUN_00463740, does the room take the spot
END_ON_SPOT = 0x6507B0             # FUN_006507b0, ends the record on its own spot
NOTE_ID = 0x408090                 # the assert-id loader
PRINT_FATAL = 0x408A60             # the report helper, inert under the hook
EXIT_HERE = 0x681E09               # the fatal handler, answered inertly
FATAL_ID = 0x4CC                   # the id FUN_00408090 is handed on the assert path
MODULE_NAME = 0x6CC837             # the module-name word the report helper reads
RECORD_BYTES = 0x58                # the record words this function touches run to +0x4c
GUARD = 16
POISON = 0x5A
LIMIT = 2000
OFF_X = 0x02
OFF_Y = 0x06
OFF_ROOM = 0x1C
OFF_ARM = 0x30
OFF_FLAGS = 0x34
OFF_SHAPE = 0x44
OFF_MASK = 0x48
OFF_BITS = 0x4C
ARM_WORD = 3                       # the word at [record+0x30] that picks the grid arm
BIT0 = 0x01


def blank_case():
    """A case with the pieces a plain grid stamp needs."""
    return {
        "x": 0x12,
        "y": 0x34,
        "arm": ARM_WORD,            # the dword at [record+0x30]; 3 picks the grid arm
        "arm_pointer": True,        # False leaves [record+0x30] null
        "flags0": 0x02,
        "shape": 0x11111111,        # +0x44, the grid arm's shape word
        "mask": 0x22222222,         # +0x48, the unit arm's shape word
        "bits": 0x33333333,         # +0x4c, the bits both arms forward
        "same_room": False,         # arg1 equals [record+0x1c]
        "lo": 1,
        "hi": 2,
        "accepts": 1,               # what FUN_00463740 answers
    }


def record_image(case, room, arm_cell):
    """The record's starting bytes: a fixed pattern with the touched words set."""
    image = bytearray([POISON]) * RECORD_BYTES
    image[OFF_X:OFF_X + 2] = (case["x"] & 0xFFFF).to_bytes(2, "little")
    image[OFF_Y:OFF_Y + 2] = (case["y"] & 0xFFFF).to_bytes(2, "little")
    for offset, value in ((OFF_ROOM, room), (OFF_ARM, arm_cell), (OFF_FLAGS, case["flags0"]),
                          (OFF_SHAPE, case["shape"]), (OFF_MASK, case["mask"]), (OFF_BITS, case["bits"])):
        image[offset:offset + 4] = (value & 0xFFFFFFFF).to_bytes(4, "little")
    return bytes(image)


def run_case(exe, case):
    """Run FUN_00650aa0 once over one case."""
    machine = emu.Emu(str(exe))
    machine.alloc(GUARD)
    record = machine.alloc(RECORD_BYTES)
    machine.alloc(GUARD)
    room = machine.alloc(8)
    other = machine.alloc(8)
    arm_cell = machine.alloc(8)
    machine.alloc(GUARD)
    machine.w32(arm_cell, case["arm"])
    arm_pointer = arm_cell if case["arm_pointer"] else 0
    machine.mu.mem_write(record, record_image(case, room, arm_pointer))
    for address in (record - GUARD, record + RECORD_BYTES):
        machine.mu.mem_write(address, bytes([POISON]) * GUARD)
    arg1 = room if case["same_room"] else other
    script = {"calls": [], "accepts": case["accepts"]}
    machine.hook(CLEAR_SHAPE, lambda e: on_call(e, script, "clear_shape", ("ECX", "EDX"), 5), 5)
    machine.hook(LIFT_PATTERN, lambda e: on_call(e, script, "lift_pattern", ("ECX", "EDX"), 5), 5)
    machine.hook(STAMP_RELAY, lambda e: on_call(e, script, "stamp_relay", ("ECX", "EDX"), 6), 6)
    machine.hook(UNIT_MOVE, lambda e: on_call(e, script, "unit_move", ("ECX", "EDX"), 6), 6)
    machine.hook(SET_PAIR, lambda e: on_call(e, script, "set_pair", ("EAX", "ECX", "EDX"), 3), 3)
    machine.hook(ACCEPTS, lambda e: on_accepts(e, script), 1)
    machine.hook(END_ON_SPOT, lambda e: on_call(e, script, "end_on_spot", ("ESI",), 0), 0)
    machine.hook(NOTE_ID, lambda e: on_call(e, script, "note_id", (), 1), 0)
    machine.hook(PRINT_FATAL, lambda e: on_call(e, script, "print_fatal", (), 2), 0)
    machine.hook(EXIT_HERE, lambda e: on_call(e, script, "exit_here", (), 1), 0)
    result = machine.call(ADDR, arg1, (case["hi"] << 16) | (case["lo"] & 0xFFFF),
                          regs={"EAX": record, "EBX": 0, "ESI": 0, "EDI": 0}, limit=LIMIT)
    labels = {room: "room", other: "other", record: "record", arm_cell: "arm"}
    calls = [tuple(labels.get(value, value) for value in call) for call in script["calls"]]
    return {
        "result": result,
        "calls": calls,
        "image": machine.read(record, RECORD_BYTES),
        "guards": machine.read(record - GUARD, GUARD) + machine.read(record + RECORD_BYTES, GUARD),
        "labels": labels,
        "env": {"room": room, "other": other, "record": record, "arm": arm_pointer},
    }


def on_call(machine, script, name, registers, count):
    """Record one callee's registers and stack words."""
    values = [machine.mu.reg_read(getattr(emu, "UC_X86_REG_" + register)) for register in registers]
    script["calls"].append((name,) + tuple(values) + tuple(machine.arg(i) for i in range(count)))
    return 0


def on_accepts(machine, script):
    script["calls"].append(("accepts", machine.mu.reg_read(emu.UC_X86_REG_ECX),
                            machine.mu.reg_read(emu.UC_X86_REG_EDX), machine.arg(0)))
    return script["accepts"]


def model(case, env, defect=None):
    """Predict the outcome: the return word, the calls and the record bytes left behind."""
    room, other = env["room"], env["other"]
    image = bytearray(record_image(case, room, env["arm"]))
    calls = []
    lo = case["lo"] & 0xFFFF
    hi = case["hi"] & 0xFFFF
    if defect == "pair_words_swapped":
        lo, hi = hi, lo
    empty = lo == 0 if defect == "empty_pair_lo_only" else (lo == 0 and hi == 0)
    grid = case["arm_pointer"] and case["arm"] == ARM_WORD
    shape = case["shape"] if defect != "field_44_48_swapped" else case["mask"]
    mask = case["mask"] if defect != "field_44_48_swapped" else case["shape"]
    x, y = case["x"], case["y"]
    arg1 = room if case["same_room"] else other

    def put(offset, value):
        image[offset:offset + 4] = (value & 0xFFFFFFFF).to_bytes(4, "little")

    def outcome(result):
        return {"result": result, "calls": calls, "image": bytes(image)}

    if grid and not empty and defect != "stamp_call_dropped":
        calls.append(("stamp_relay", room, x, y, arg1, lo, hi, shape, case["bits"]))
    elif grid and empty and defect != "stamp_call_dropped":
        calls.append(("clear_shape", y, x, room, x, y, shape, case["bits"]))
    elif not grid and not empty and defect != "stamp_call_dropped":
        calls.append(("unit_move", room, x, y, arg1, lo, hi, mask, case["bits"]))
    elif not grid and empty and defect != "stamp_call_dropped":
        calls.append(("lift_pattern", y, x, room, x, y, mask, case["bits"]))

    takes_bit = not case["same_room"] or defect == "flag_always_set"
    if takes_bit and defect != "flag_or_dropped":
        put(OFF_FLAGS, case["flags0"] | BIT0)

    if defect != "relocate_skipped":
        if defect == "pair_words_raw":
            low_word, high_word = lo, hi
        else:
            low_word, high_word = (lo << 16) + 0x8000, (hi << 16) + 0x8000
        calls.append(("set_pair", env["record"], high_word, arg1, low_word, high_word, arg1))

    checked = not empty and defect != "pair_check_dropped"
    if checked:
        calls.append(("accepts", arg1, lo, hi))
        if case["accepts"] == 0 and defect != "accepts_zero_ok":
            calls.append(("note_id", FATAL_ID))
            calls.append(("print_fatal", MODULE_NAME, 0))
            calls.append(("exit_here", 0xFFFFFFFF))

    if defect != "end_dropped":
        calls.append(("end_on_spot", env["record"]))
    return outcome(0 if defect == "return_zero" else 1)


def check(exe, case, defect):
    """Compare one run with the prediction; a list of problems, empty when they agree."""
    got = run_case(exe, case)
    want = model(case, got["env"], defect)
    want["calls"] = [tuple(got["labels"].get(value, value) for value in call) for call in want["calls"]]
    problems = []
    if got["result"] != want["result"]:
        problems.append(f"returned {got['result']:#x} want {want['result']:#x}")
    if got["calls"] != want["calls"]:
        problems.append(f"calls {got['calls']} want {want['calls']}")
    for index, (g, w) in enumerate(zip(got["image"], want["image"])):
        if g != w:
            problems.append(f"record byte {index:#x} got {g:#04x} want {w:#04x}")
            break
    if got["guards"] != bytes([POISON]) * (GUARD * 2):
        problems.append("a guard changed")
    return problems


FIXED = [
    ("the grid arm with a pair", {}),
    ("the grid arm clearing", {"lo": 0, "hi": 0}),
    ("the unit arm with a pair", {"arm_pointer": False, "lo": 3, "hi": 4}),
    ("the unit arm lifting", {"arm": 7, "lo": 0, "hi": 0}),
    ("the arm word elsewhere", {"arm": 0x515, "lo": 5, "hi": 6}),
    ("the room changed", {"same_room": True}),
    ("the spot rejected", {"accepts": 0}),
    ("the low word zero", {"lo": 0, "hi": 5}),
    ("the high word zero", {"lo": 5, "hi": 0}),
    ("the flag bit already set", {"flags0": 0xFF}),
    ("the flags clear", {"flags0": 0}),
    ("the pair words differ", {"lo": 0x1234, "hi": 0x5678}),
    ("the shape and mask differ", {"shape": 1, "mask": 2, "bits": 3}),
    ("rejected and the room changed", {"accepts": 0, "same_room": True, "lo": 9, "hi": 0}),
]

DEFECTS = (
    "stamp_call_dropped",
    "flag_or_dropped",
    "flag_always_set",
    "relocate_skipped",
    "pair_words_raw",
    "pair_words_swapped",
    "pair_check_dropped",
    "empty_pair_lo_only",
    "accepts_zero_ok",
    "field_44_48_swapped",
    "end_dropped",
    "return_zero",
)


def draw_cases(rng, count):
    """Random cases."""
    out = []
    for number in range(count):
        case = blank_case()
        case["x"] = rng.randrange(1 << 16)
        case["y"] = rng.randrange(1 << 16)
        case["arm"] = rng.choice([ARM_WORD, ARM_WORD, 0, 1, 2, 4, 5, 0x515, rng.randrange(1 << 32)])
        case["arm_pointer"] = rng.randrange(8) != 0
        case["flags0"] = rng.randrange(1 << 32)
        case["shape"] = rng.randrange(1 << 32)
        case["mask"] = rng.randrange(1 << 32)
        case["bits"] = rng.randrange(1 << 32)
        case["same_room"] = rng.randrange(2) == 0
        case["lo"] = rng.choice([0, 0, 1, 5, 0x1234, 0xFFFF, rng.randrange(1 << 16)])
        case["hi"] = rng.choice([0, 0, 1, 5, 0x5678, 0xFFFF, rng.randrange(1 << 16)])
        case["accepts"] = rng.choice([0, 1, 1, 2, 0x80])
        out.append((f"random {number}", case))
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=23)
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    cases = [(label, dict(blank_case(), **overrides)) for label, overrides in FIXED]
    cases += draw_cases(random.Random(args.seed), max(0, args.count - len(FIXED)))
    failures = 0
    for number, (label, case) in enumerate(cases):
        problems = check(exe, case, None)
        if problems:
            failures += 1
            print(f"case {number} ({label}): " + "; ".join(problems[:3]))
    if failures:
        raise SystemExit(f"FAIL: {failures} of {len(cases)} cases")
    print(f"ok: {len(cases)} cases of FUN_00650aa0 (record_subtile_pair_apply)")

    if args.mutation_check:
        for defect in DEFECTS:
            caught = False
            for number, (label, case) in enumerate(cases):
                problems = check(exe, case, defect)
                if problems:
                    print(f"caught {defect}: case {number} ({label}): {problems[0]}")
                    caught = True
                    break
            if not caught:
                raise SystemExit(f"FAIL defect {defect} not caught")
        print("mutants ok")


if __name__ == "__main__":
    main()
