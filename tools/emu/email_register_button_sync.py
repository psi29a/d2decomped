# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00436cf0 (email_register_button_sync) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python email_register_button_sync.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00436cf0

FUN_00436cf0 takes no argument (75 bytes, 0x436cf0..0x436d3b). frontend-
mainmenus.md:372 calls it the screen rule that turns REGISTER on when either
email box has text. Measured body:

1. `editbox_text` (FUN_004fdd90) runs on `DAT_007799cc` then `DAT_007799d0`,
   the two boxes, and each result feeds `wide_length` (FUN_00526800): the u16
   units before the 0, null giving 0.
2. Either length passing `SETG` (signed above zero) sets the enable flag; the
   flag goes to EDX and the REGISTER button pointer in `DAT_007799d4` in ECX,
   through a tail JMP to FUN_004f96f0: with the button non-null it ORs
   `DAT_006ce268` into `[button+8]` when set and ANDs `DAT_006ce2e8`
   (0xfffffffe) when clear, a null button writes nothing. The helper leaves
   the mask it ORed in EAX on the enabled path, so the return is that constant
   there and the second box's length otherwise.

## The oracle

Each case plants the two box globals with wide strings (or null), the button
global and the `[button+8]` pattern; `editbox_text` is hooked to hand back
the planted text pointer, so `wide_length` and FUN_004f96f0 run natively. The
observations are EAX, EIP, ESP and the `[button+8]` word against a model from
the disassembly. Mutants `require_both`, `ignore_second_box`,
`ge_zero_instead_of_g`, `boxes_swapped`, `disabled_or_enabled` and
`null_button_writes_anyway` plant model faults; each is caught at the default
count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x436CF0
NAME = "email_register_button_sync"
BOX_ONE = 0x7799CC            # the email box global, first checked
BOX_TWO = 0x7799D0            # the verify box global, second checked
BUTTON = 0x7799D4             # the REGISTER button global
EDITBOX_TEXT = 0x4FDD90       # hook: kind 1's text at +0x5c; faked per box here
ENABLE_MASK = 0x6CE268        # ORed into [button+8] when enabled (reads as 1)
DISABLE_MASK = 0x6CE2E8       # ANDed with [button+8] when disabled (0xfffffffe)
LIMIT = 4000                  # wide_length scans long planted strings
STOCK = ("8b0dcc997700" "56" "57" "e893700c00" "8b0dd0997700" "8bf0"
         "e886700c00" "8bce" "8bf8" "e8edfa0e00" "33c9" "85c0" "0f9fc1"
         "8bf1" "8bcf" "e8ddfa0e00" "8b0dd4997700" "33d2" "85c0" "0f9fc2"
         "5f" "0bf2" "8bd6" "5e" "e9b5290c00")


def stock_bytes(machine):
    """The body the model rebuilds, so a patched exe claims nothing."""
    want = bytes.fromhex(STOCK)
    got = bytes(machine.read(ADDR, len(want)))
    if got != want:
        raise SystemExit(f"FUN_{ADDR:08x} does not carry the {len(want)} body this oracle "
                         f"reads: {got.hex()}")


class Rig:
    """One emulator; each case plants the box, button and pattern globals."""

    def __init__(self, exe):
        self.machine = machine = emu.Emu(exe)
        stock_bytes(machine)
        self.button = machine.alloc(0x20)
        self.enable_mask = machine.r32(ENABLE_MASK)
        self.disable_mask = machine.r32(DISABLE_MASK)
        self.texts = {}
        machine.hook(EDITBOX_TEXT, lambda current: self.texts.get(
            current.mu.reg_read(UC_X86_REG_ECX), 0), 0)

    def run(self, case):
        (seed, first, second, button_null, pattern) = case
        machine = self.machine
        pointers = []
        for text in (first, second):
            if text is None:
                pointers.append(0)
                continue
            buffer = machine.alloc(4 * (len(text) + 1))
            for index, unit in enumerate(text):
                machine.w32(buffer + 2 * index, unit & 0xFFFF)
            pointers.append(buffer)
        self.texts[pointers[0]] = pointers[0]
        if pointers[1]:
            self.texts[pointers[1]] = pointers[1]
        machine.w32(BOX_ONE, pointers[0])
        machine.w32(BOX_TWO, pointers[1])
        machine.w32(BUTTON, 0 if button_null else self.button)
        machine.w32(self.button + 8, pattern & 0xFFFFFFFF)
        result = machine.call(ADDR, limit=LIMIT)
        return {"eax": result,
                "eip": machine.mu.reg_read(UC_X86_REG_EIP),
                "esp": machine.mu.reg_read(UC_X86_REG_ESP),
                "btn": machine.r32(self.button + 8)}


def wide_length(text):
    """The u16 units before the first zero: wide_length stops on a zero unit as on the
    terminator, so a zero inside the text ends it there."""
    if text is None:
        return 0
    for index, unit in enumerate(text):
        if (unit & 0xFFFF) == 0:
            return index
    return len(text)


def model(rig, case, mutation=None):
    """What FUN_00436cf0 should answer, from the disassembly and the case."""
    (seed, first, second, button_null, pattern) = case
    length_one = wide_length(first)
    length_two = wide_length(second)
    if mutation == "require_both":
        enable = length_one > 0 and length_two > 0
    elif mutation == "ignore_second_box":
        enable = length_one > 0
    elif mutation == "ge_zero_instead_of_g":
        enable = True
    else:
        enable = length_one > 0 or length_two > 0
    first_out, second_out = (length_two, length_one) if mutation == "boxes_swapped" \
        else (length_one, length_two)
    button_word = pattern & 0xFFFFFFFF
    writes = not button_null or mutation == "null_button_writes_anyway"
    if writes and (enable or mutation == "disabled_or_enabled"):
        button_word = button_word | rig.enable_mask
    elif writes:
        button_word = button_word & rig.disable_mask
    # the helper leaves the mask it ORed in EAX when it writes and enables.
    eax_out = rig.enable_mask if writes and enable else second_out
    return {"eax": eax_out & 0xFFFFFFFF,
            "eip": emu.RET_MAGIC,
            # The pushes and the helper's RET balance; ESP ends at the base.
            "esp": emu.STACK + emu.STACK_SIZE - 0x1000,
            "btn": button_word}


def fixed_cases():
    """(seed, first_text, second_text, button_null, pattern): u16 tuples or None."""
    return [
        (0, (), (), False, 0x5A5A5A5A),                  # both empty: disabled
        (1, (), (65,), False, 0x5A5A5A5A),               # only the verify box
        (2, (65,), None, True, 0x5A5A5A5B),              # one text, null button
        (3, (65, 66, 67), (68,), False, 0x5A5A5A5A),     # unequal lengths
        (4, None, None, True, 0x5A5A5A5B),               # null boxes, null button
        (5, None, (0, 65, 66), False, 1),                # a zero unit ends the second box
    ]


def random_text(rng):
    choice = rng.choice(("null", "empty", "short", "long"))
    if choice == "null":
        return None
    if choice == "empty":
        return ()
    length = 3 if choice == "short" else rng.getrandbits(6) + 1
    return tuple(rng.getrandbits(16) for _ in range(length))


def random_case(rng):
    return (rng.getrandbits(16), random_text(rng), random_text(rng),
            rng.random() < 0.15, rng.getrandbits(32))


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first difference."""
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    rig.cases_run = len(cases)
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(rig, case, mutation)
        for key in ("eax", "eip", "esp", "btn"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{ADDR:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
    return None


MUTATIONS = ("require_both", "ignore_second_box", "ge_zero_instead_of_g",
             "boxes_swapped", "disabled_or_enabled", "null_button_writes_anyway")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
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
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{ADDR:08x} {NAME}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{ADDR:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()