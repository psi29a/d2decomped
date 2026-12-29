# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004df6c0 (sound_env_set) in stock game.exe 1.14d.

    cd tools/emu && ./.venv/bin/python sound_env_set.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004df6c0

`FUN_004DF6C0` (`0x4df6c0..0x4df76b`, one fastcall pointer in `ECX`, bare `RET`) hands a sound
environment's settings to the sound system. Read from `Disasm.java 0x4df6c0..0x4df780` on
2026-12-22:

    004df6c9  the id in ECX read against [0x72ade4], the environment in use: equal returns at once
    004df6d6  FUN_00481920 on it, whose body is the record of that index in the array at
              [0x7bc9a8] (0x58 bytes each, null outside 0..[0x7bc9ac])
    004df6dd  FUN_00514c90 (sound_get_8817ac) against 2; the settings are built when it reads 2
              or when the id is 0
    004df6eb  FUN_00513b70 (sound_get_881770): zero skips them, else a local frame of 0x34 bytes
              is filled and handed to FUN_00513c50 in ECX
    004df760  [0x72ade4] takes the id

The frame is thirteen fields, nine of them floats each a signed dword of the record divided by
the double at `0x6db9d0` (1000.0), read with `FILD`/`FDIV` and stored with `FSTP float`, and
four dwords copied through:

| frame | from the record | kind  |
|---|---|---|
| +0x00 | +0x24 | dword |
| +0x04 | +0x28 | float |
| +0x08 | +0x2c | float |
| +0x0C | +0x30 | dword |
| +0x10 | +0x34 | dword |
| +0x14 | +0x38 | float |
| +0x18 | +0x3c | float |
| +0x1C | +0x40 | dword |
| +0x20 | +0x44 | float |
| +0x24 | +0x48 | dword |
| +0x28 | +0x4c | float |
| +0x2C | +0x50 | float |
| +0x30 | +0x54 | float, `FIDIVR` — the record's word over the divisor like the rest |

## The oracle

Four callees are hooked: the record getter answers with an arena block the case fills, the two
sound getters answer with the values a case gives them, and the apply records its `ECX` and the
0x34 bytes there. Everything else runs stock, so Unicorn's x87 does the arithmetic; the model
rebuilds each float exactly, as a rational over the divisor read from game.exe rounded once to
the nearest 32-bit value with ties to even, which is what `FSTP float` stores. Twelve defects
are planted in that model and each has to be caught:
`the_matching_environment_still_builds_the_frame`,
`the_record_call_comes_before_the_mode_call`, `the_mode_test_waits_for_one`,
`the_zero_environment_takes_the_other_branch`, `the_flag_gate_is_dropped`,
`the_mode_of_two_still_needs_a_flag`, `the_divisor_is_another_number`,
`the_first_float_keeps_its_dividend`, `the_second_and_third_values_trade_sources`,
`two_dword_fields_trade_places`, `the_signed_reads_are_unsigned` and
`the_environment_is_not_kept`.

Six fixed cases cover an id already in use, the mode-2 route with the flag clear, a zero id
whose settings are skipped for that flag, a full frame whose record carries negative words at
two of its float sources, an id other than zero taking the skip too, and a mode of 1. Random
cases draw those shapes, 1000 by default and `--seed 7 --count 4000`.

Run it with `cd tools/emu && ./.venv/bin/python sound_env_set.py --exe /path/to/game.exe`.
d2d has no sound environment of this shape, so there is nothing to compare a port against.
"""
import argparse
import hashlib
import math
import os
import random
import struct
from fractions import Fraction
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4DF6C0            # sound_env_set: one fastcall pointer, bare RET
CURRENT_AT = 0x72ADE4      # the environment in use
RECORD_OF = 0x481920       # an id's record; hooked, the case answers with its own block
MODE_OF = 0x514C90         # sound_get_8817ac: 2 takes the settings whatever the id
FLAG_OF = 0x513B70         # sound_get_881770: zero skips them
APPLY = 0x513C50           # takes the frame in ECX; hooked, it records its bytes
DIVISOR_AT = 0x6DB9D0      # the double every float is divided by (1000.0)
DIVISOR_OTHER = Fraction(100)                      # another number, for a planted defect
RECORD_SIZE = 0x58         # what FUN_00481920 indexes
FRAME_SIZE = 0x34
CALL_LIMIT = 20_000
# (frame offset, record offset, kind): a dword copied through or a float divided
FRAME = ((0x00, 0x24, False), (0x04, 0x28, True), (0x08, 0x2C, True), (0x0C, 0x30, False),
         (0x10, 0x34, False), (0x14, 0x38, True), (0x18, 0x3C, True), (0x1C, 0x40, False),
         (0x20, 0x44, True), (0x24, 0x48, False), (0x28, 0x4C, True), (0x2C, 0x50, True),
         (0x30, 0x54, True))


class CaseFailure(RuntimeError):
    """A run could not produce its observations."""


def half_even(value):
    """The nearest integer of a Fraction, ties to even: what an x87 store rounds to."""
    floor = value.numerator // value.denominator
    rest = value - floor
    if rest > Fraction(1, 2) or (rest == Fraction(1, 2) and floor % 2):
        return floor + 1
    return floor


def shifted(value, power):
    """value / 2**power as a Fraction, for any sign of power."""
    return value / (Fraction(2) ** power)


def float_bits(value):
    """The 32 bits an FSTP float store leaves for this exact rational."""
    if value == 0:
        return 0
    negative = value < 0
    magnitude = -value if negative else value
    exponent = math.floor(math.log2(float(magnitude)))
    while shifted(magnitude, exponent + 1) >= 2:      # settle on 2**e <= magnitude < 2**(e+1)
        exponent += 1
    while shifted(magnitude, exponent - 1) < 1:
        exponent -= 1
    mantissa = half_even(shifted(magnitude, exponent - 23))
    if mantissa == (1 << 24):                        # rounding carried into the next exponent
        exponent += 1
        mantissa >>= 1
    return ((int(negative) << 31) | (((exponent + 127) & 0xFF) << 23) | (mantissa - (1 << 23)))


class Rig:
    """Runs FUN_004df6c0 with the four callees answered and the frame recorded."""

    def __init__(self, machine):
        self.machine = machine
        self.calls = []
        self.frame = None
        self.record = 0
        self.mode_value = 0
        self.flag_value = 0
        # the double game.exe keeps there, kept exactly: eight fixed bytes, no length to check
        self.divisor = Fraction(*struct.unpack("<d", bytes(machine.read(DIVISOR_AT, 8))))

    def install(self):
        def record(e):
            self.calls.append(("record", e.mu.reg_read(emu.UC_X86_REG_ECX)))
            return self.record

        def mode(e):
            self.calls.append(("mode",))
            return self.mode_value

        def flag(e):
            self.calls.append(("flag",))
            return self.flag_value

        def apply(e):                               # a plain RET: no word for it to pop
            self.frame = bytes(self.machine.read(e.mu.reg_read(emu.UC_X86_REG_ECX), FRAME_SIZE))
            self.calls.append(("apply",))
            return 0

        self.machine.hook(RECORD_OF, record, 0)
        self.machine.hook(MODE_OF, mode, 0)
        self.machine.hook(FLAG_OF, flag, 0)
        self.machine.hook(APPLY, apply, 0)


def seed(machine, rig, case):
    """A block for the record getter to answer with, filled as the case says."""
    rig.record = machine.alloc(RECORD_SIZE)
    for index in range(RECORD_SIZE // 4):
        machine.w32(rig.record + 4 * index, case["words"][index] & 0xFFFFFFFF)


def model(machine, rig, case, claim=None):
    """What the function should leave behind: its calls, the frame and the environment word."""
    current = case["current"]            # what the word held before the call
    wanted = case["wanted"]
    mode = case["mode"]
    flag = case["flag"]
    if claim == "the_matching_environment_still_builds_the_frame":
        same = False
    else:
        same = wanted == current

    def enters():
        takes_mode = (mode == 1) if claim == "the_mode_test_waits_for_one" else (mode == 2)
        zero_id = wanted != 0 if claim == "the_zero_environment_takes_the_other_branch" else wanted == 0
        return takes_mode or zero_id

    def settings_built():
        if claim == "the_flag_gate_is_dropped":
            return True
        needs_flag = (mode == 2) if claim == "the_mode_of_two_still_needs_a_flag" else True
        return flag != 0 or not needs_flag

    inside = enters() and not same
    built = inside and settings_built()
    calls = [] if same else [("record", wanted), ("mode",)] \
        + ([("flag",), ("apply",)] if built else [("flag",)] if inside else [])
    swapped = (claim == "the_record_call_comes_before_the_mode_call" and len(calls) > 1
               and calls[0][0] == "record" and calls[1][0] == "mode")
    if swapped:
        calls = [calls[1], calls[0]] + calls[2:]

    words = list(case["words"])
    frame = bytearray(FRAME_SIZE)
    for offset, source, is_float in FRAME:
        word = words[source // 4]
        if claim == "the_second_and_third_values_trade_sources" and source == 0x2C:
            word = words[0x38 // 4]
        elif claim == "the_second_and_third_values_trade_sources" and source == 0x38:
            word = words[0x2C // 4]
        if is_float:
            pattern_value = word & 0xFFFFFFFF           # what the dword in the record reads
            signed = pattern_value - (1 << 32) if pattern_value >> 31 else pattern_value
            numerator = Fraction(pattern_value if claim == "the_signed_reads_are_unsigned"
                                  else signed)
            divisor = rig.divisor
            if claim == "the_divisor_is_another_number":
                divisor = DIVISOR_OTHER
            if claim == "the_first_float_keeps_its_dividend" and offset == 0x04:
                frame[offset:offset + 4] = struct.pack("<f", float(numerator))
                continue
            bits = float_bits(numerator / divisor) if not same and built else 0
            frame[offset:offset + 4] = struct.pack("<I", bits)
        else:
            if claim == "two_dword_fields_trade_places" and source == 0x24:
                word = words[0x30 // 4]
            elif claim == "two_dword_fields_trade_places" and source == 0x30:
                word = words[0x24 // 4]
            frame[offset:offset + 4] = (word & 0xFFFFFFFF).to_bytes(4, "little")

    kept = current if claim == "the_environment_is_not_kept" else wanted
    return {"calls": calls, "frame": bytes(frame) if built else None, "kept": kept}


def check(machine, rig, case, claim):
    """Runs one case and diffs the calls, the frame and the environment word."""
    seed(machine, rig, case)
    rig.mode_value = case["mode"]
    rig.flag_value = case["flag"]
    machine.w32(CURRENT_AT, case["current"])
    rig.calls.clear()
    rig.frame = None
    machine.call(FUNC, regs={"ecx": case["wanted"]}, limit=CALL_LIMIT)
    if machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"FUN_{FUNC:08x} did not return within the budget")

    want = model(machine, rig, case, claim)
    if rig.calls != want["calls"]:
        shared = min(len(want["calls"]), len(rig.calls))
        position = next((index for index in range(shared)
                         if want["calls"][index] != rig.calls[index]), shared)
        found = show(rig.calls[position]) if position < len(rig.calls) else "no call"
        expected_call = show(want["calls"][position]) if position < len(want["calls"]) else "none further"
        return (f"call {position} is {found} where the model says {expected_call} "
                f"({len(rig.calls)} calls, {len(want['calls'])} expected)")

    got_frame = rig.frame
    if want["frame"] is None:
        if got_frame is not None:
            return "the settings went out where the model says they did not"
    elif got_frame != want["frame"]:
        return f"the frame differs: {diff_bytes(got_frame, want['frame'])}"

    kept = machine.r32(CURRENT_AT)
    if kept != want["kept"]:
        return f"[{CURRENT_AT:#x}] is {kept:#010x} where the model says {want['kept']:#010x}"
    return None


def show(call):
    return " ".join(f"{word:#x}" if isinstance(word, int) else str(word) for word in call)


def diff_bytes(got, want):
    for index in range(min(len(got), len(want))):
        if got[index] != want[index]:
            return (f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                    f"want=0x{want[index]:02x}")
    return "the lengths differ"


MUTATIONS = ("the_matching_environment_still_builds_the_frame",
             "the_record_call_comes_before_the_mode_call", "the_mode_test_waits_for_one",
             "the_zero_environment_takes_the_other_branch", "the_flag_gate_is_dropped",
             "the_mode_of_two_still_needs_a_flag", "the_divisor_is_another_number",
             "the_first_float_keeps_its_dividend", "the_second_and_third_values_trade_sources",
             "two_dword_fields_trade_places", "the_signed_reads_are_unsigned",
             "the_environment_is_not_kept")


def make_case(rng):
    words = [rng.choice((rng.getrandbits(32), rng.getrandbits(31) | 0x8000_0000, 0, 1000, -1000))
             for _ in range(RECORD_SIZE // 4)]
    return {"current": rng.choice((0, 1, 2, 3, rng.getrandbits(32))),
            "wanted": rng.choice((0, 0, 1, 2, 3, rng.getrandbits(32))),
            "mode": rng.choice((0, 1, 2, 2, 3, 0x8000_0000)),
            "flag": rng.choice((0, 0, 1, -1)),
            "words": words}


def fixed_cases():
    """Cases whose id, mode or flag make one model defect show."""
    plain = [0] * (RECORD_SIZE // 4)
    for offset in (0x24, 0x30, 0x34, 0x40, 0x48):
        plain[offset // 4] = 0x1000 + offset
    signed = list(plain)
    signed[0x28 // 4] = -4_000
    signed[0x38 // 4] = -125

    def case(**overrides):
        base = {"current": 7, "wanted": 3, "mode": 0, "flag": 1, "words": list(plain)}
        base.update(overrides)
        return base

    return [
        case(current=3, wanted=3),                  # the id already in use
        case(mode=2, flag=0),                       # the mode-2 route with the flag clear
        case(wanted=0, mode=5, flag=0),             # a zero id whose settings are skipped
        case(wanted=0, words=signed),               # negative words at two float sources
        case(mode=1, flag=0),                       # a mode of 1 and an id of its own
        case(wanted=0, mode=4, flag=1),             # the zero route with the settings built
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
    rig.install()

    cases = list(fixed_cases())
    rng = random.Random(args.seed)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    def run(claim):
        for index, case in enumerate(cases):
            try:
                difference = check(machine, rig, case, claim)
            except CaseFailure as err:
                return f"case {index}: {err}"
            if difference:
                return f"case {index}: {difference}"
        return None

    difference = run(None)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} (sound_env_set, "
          f"{len(fixed_cases())} of them fixed)")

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