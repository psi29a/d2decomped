# SPDX-License-Identifier: GPL-3.0-or-later
"""The comma formatter of game.exe 1.14d's table family, against a model from its
disassembly and probes.

Run: cd tools/emu && .venv/bin/python format_int_commas.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00525fb0

`FUN_00525fb0` (0x525fb0..0x526100, 331 bytes; three stack words — an output buffer,
a value and a capacity in units — with `RET 0xc`) writes one integer as UTF-16 units
with comma separators every third digit from the right. tbl-strings.md lists it as
the sibling helper next to FUN_00525350. XrefsTo on 2026-12-15 found its single
caller, FUN_0048a990, which reaches it at three sites (one direct call at 0x48af6f,
two tail jumps) and always passes the capacity 0x80 next to a value clamped near
-100 — a stat display. The function is called directly here instead; the diagnostic
callees are hooked because the assert path only exists for capacities no caller
passes.

The order the instructions show:

    00525fc4  CMP EBX,2 / JG        ; capacity above two (signed) continues, otherwise
                                   ; the FUN_00408090/FUN_00408a60 assert pair under
                                   ; line 0x4b9 and file 0x6cc837 runs, then exit(-1);
                                   ; emu lets execution continue past that call and
                                   ; the main path reloads EAX, so both phases run
    00525ff9  a negative value (signed) writes U+002D at unit zero, moves the cursor
                                   ; one unit and drops one from the capacity word
    0052600f  CALL FUN_00687605     ; the magnitude through the decimal converter,
                                   ; as an unsigned dword (INT_MIN after negation is
                                   ; 0x80000000, so "--2,147,483,648")
    length n of that string; q = (n-1)//3 through the 0x55555556 reciprocal; total
                                   ; = n + q units for the digits; a zero answer exits
                                   ; to the fallback
    gate     total >= capacity-minus-the-sign-word (signed JGE), or an empty string:
                                   ; the fallback copies "*" (the constant at 0x6d5830)
                                   ; through FUN_00526320 and FUN_005267e0
    walk     from the rightmost digit: a zero sentinel sits at unit total, each digit
                                   ; lands one unit lower, and every third digit writes
                                   ; U+002C one slot lower still when the string is
                                   ; longer than three units and a slot remains

Fixed cases cover "0", the sign, no-comma lengths of three, both clamp boundaries,
INT_MIN's unsigned magnitude, capacities on each side of the gate, a negative
capacity (the assert pair plus the fallback that a negative budget forces) and an
assert case whose value still falls through to the formatter. The observables are
the diagnostic call records and the exact output window: written units, the trailing
zero, and untouched filler beyond them. Checks game.exe only; the decimal converter,
the unit encoder and wide_copy run natively.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

FUNC = 0x525FB0
NAME = "format_int_commas"
ASSERT_FN = 0x408090                 # the assert helper behind line 0x4b9
REPORT_FN = 0x408A60                 # the file+message reporter
EXIT_FN = 0x681E09                   # exit(-1); under emu the main path continues
ASSERT_LINE = 0x4B9
REPORT_FILE = 0x6CC837
FALLBACK_UNIT = ord("*")             # the constant at 0x6d5830 through utf8_to_units
WINDOW = 24                          # units compared per case; real writes stay under 15
FILL = 0xABAB                        # sentinel fill so untouched units are visible
MASK = 0xFFFFFFFF
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex(
    "558bec83ec48a1e09d740033c58945fc538b5d1083fb0256578b7d08c745"
    "b8000000007f1f68b9040000e8b120eeff506837c86c00e8762aeeff83c4"
    "0c6affe815be15008b450c85c07d0d66c7072d0083c70283eb01f7d86a0a"
    "8d4dbc5150e8f11516008d45bc83c40c8d50018d49008a0883c00184c975"
    "f72bc28bf00f84920000008d4effb856555555f7e98bc2c1e81f03c203c6"
    "83f8017c7a83c3ff3bc37d7366c70447000085c0745f8b4db8660fbe5435"
    "bb83ee0183c10183e80183f90366891447894db87c2a8d4dbc8d59018a11"
    "83c10184d275f72bcb83f903761485c0c745b8000000007e0983e80166c7"
    "04472c0085f675b05f5e5b8b4dfc33cde893b915008be55dc20c0068d304"
    "0000e915ffffff33c06a02ba30586d008d4db8668945b8668945bae84202"
    "00008d55b88bcfe8f80600008b4dfc5f5e33cd5be853b915008be55dc20c"
    "00")


def s32(value):
    """The signed view of a dword, for the code's signed compares."""
    return ((value + 0x80000000) & MASK) - 0x80000000


def fixed_cases():
    """Plain numbers, the sign, clamp boundaries, the negative-capacity asserts and
    the one-unit slack a negative sign needs."""
    return [
        {"value": 0, "cap": 128},                          # "0"
        {"value": -7, "cap": 128},                         # "-7"
        {"value": 999, "cap": 128},                        # no comma under four digits
        {"value": 1000, "cap": 128},                       # "1,000"
        {"value": 1234567, "cap": 128},                    # two commas
        {"value": -1234567, "cap": 128},                   # signed version
        {"value": 2147483647, "cap": 128},                 # INT_MAX
        {"value": 0x80000000, "cap": 128},                 # INT_MIN's unsigned magnitude
        {"value": 1234567, "cap": 9},                      # gate: total reaches cap-1
        {"value": 1234567, "cap": 10},                     # one unit of slack is not enough
        {"value": 1234567, "cap": 11},                     # exactly enough for digits and NUL slot
        {"value": -1234567, "cap": 8},                     # the sign word shrinks the budget
        {"value": -1234567, "cap": 10},                    # without the shrink this would format
        {"value": -1234567, "cap": 11},                    # one more unit: only the sign-less width fits
        {"value": 7, "cap": -1},                           # negative capacity: assert, then a
                                                          # negative budget forces the fallback
        {"value": -5, "cap": 2},                           # assert plus sign plus fallback: "-*"
    ]


def random_case(rng):
    """A value from anywhere in the dword range against a small or large capacity."""
    return {"value": rng.getrandbits(32),
            "cap": (rng.choice([3, 4, 5, 8, 12, 20, 64, 128]) if rng.randrange(4)
                    else -rng.randrange(0, 5))}


class Rig:
    """One emulator; each case plants a filled output window and reads it back."""

    def __init__(self, exe):
        self.machine = emu.Emu(str(exe))
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        self.events = []
        self.out = machine.alloc(WINDOW * 2 + 64)
        machine.mu.mem_write(self.out, bytes([FILL & 0xFF, FILL >> 8] * (WINDOW + 32)))
        machine.hook(ASSERT_FN, self.on_assert, 0)
        machine.hook(REPORT_FN, self.on_report, 0)
        machine.hook(EXIT_FN, self.on_exit, 1)

    def on_assert(self, current):
        """FUN_00408090: the line number; a marker stands in for its answer."""
        self.events.append(("assert", current.arg(0) & MASK))
        return 0xCAFEBABE

    def on_report(self, current):
        """FUN_00408a60: the file string and the assert's marker."""
        self.events.append(("report", current.arg(0) & MASK, current.arg(1) & MASK))
        return 0

    def on_exit(self, current):
        """exit(-1); the hook returns and the main path carries on under emu."""
        self.events.append(("exit", s32(current.arg(0))))
        return 0

    def run(self, case):
        machine = self.machine
        self.events = []
        machine.mu.mem_write(self.out, bytes([FILL & 0xFF, FILL >> 8] * (WINDOW + 32)))
        machine.call(FUNC, self.out, case["value"] & MASK, case["cap"] & MASK)
        units = [int.from_bytes(machine.mu.mem_read(self.out + 2 * i, 2), "little")
                 for i in range(WINDOW)]
        return {"events": list(self.events), "units": units}


def expected(case, mutation=None):
    """The events and the output window this case should produce, from its inputs."""
    value, cap = case["value"] & MASK, case["cap"] & MASK
    negative = s32(value) < 0
    events = []
    signed_cap = s32(cap) if mutation != "cap_gate_unsigned" else cap
    if not signed_cap > 2:
        events.extend([("assert", ASSERT_LINE), ("report", REPORT_FILE, 0xCAFEBABE),
                       ("exit", -1)])
    # gate: star fallback when the text plus its NUL slot does not fit; a negative
    # value gives up one more unit of budget than an unsigned one.
    width = s32(cap) - 1
    if negative and mutation not in ("sign_phase_dropped", "sign_cap_not_adjusted"):
        width -= 1
    magnitude = value if not negative else (-value) & MASK
    digits = (str(s32(value)) if mutation == "decimal_signed_view" else
              str(magnitude if magnitude < 0x80000000 else s32(magnitude)))
    n = len(digits)
    q = n // 3 if mutation == "comma_budget_ceil" else (n - 1) // 3
    total = n + q
    units = [FILL] * WINDOW
    if not n or total >= width:
        start = 1 if negative and mutation != "sign_phase_dropped" else 0
        if start:
            units[0] = ord("-")
        units[start] = ord("!") if mutation == "fallback_marker_wrong" else FALLBACK_UNIT
        units[start + 1] = 0
        return events, units
    base = 1 if negative and mutation != "sign_phase_dropped" else 0
    if base:
        units[0] = ord("-")
    sequence = list(digits) if mutation == "digits_left_to_right" else digits[::-1]
    position = total
    counter = 0
    for ch in sequence:
        position -= 1
        units[base + position] = ord(ch)
        counter += 1
        step = 2 if mutation == "comma_after_two" else 3
        if counter >= step and n > 3 and position > 0:
            counter = 0
            if mutation != "comma_slot_skipped":
                position -= 1
            units[base + position] = ord(",")
    if mutation != "sentinel_missing":
        units[base + total] = 0
    return events, units


MUTATIONS = ("comma_after_two", "comma_slot_skipped", "sentinel_missing",
             "sign_phase_dropped", "sign_cap_not_adjusted", "decimal_signed_view",
             "fallback_marker_wrong", "cap_gate_unsigned", "digits_left_to_right")


def describe(got, want):
    """The first difference between two event lists."""
    if len(got) != len(want):
        return f"event count got={len(got)} want={len(want)}"
    for number, (left, right) in enumerate(zip(got, want, strict=True)):
        if left != right:
            return f"event {number}: got={left!r} want={right!r}"
    return None


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; report the first difference."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want_events, want_units = expected(case, mutation)
        difference = describe(got["events"], want_events)
        if difference:
            return f"case {number} FUN_{FUNC:08x}: {difference}"
        for index, (left, right) in enumerate(zip(got["units"], want_units, strict=True)):
            if left != right:
                return (f"case {number} FUN_{FUNC:08x}: units[{index}] got={hex(left)} "
                        f"want={hex(right)} (value={case['value']:#x} cap={case['cap']})")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    fixed = len(fixed_cases())
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()