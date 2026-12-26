#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005086a0 (popup_selected_row) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python popup_selected_row.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 005086a0

FUN_005086a0 runs the open popup list's selected row (d2win-messages.md,
"Mouse buttons"; its single caller is the mouse handler FUN_004fa860; 104
bytes, 0x5086a0..0x508707). Its steps:

1. The open popup at DAT_0087e974 must carry type 0xb in its first word, or
   the internal-error path of runtime-support.md runs: FUN_00408090 (its own
   return address at 0x5086b5), FUN_00408a60 with the empty string at
   0x6cc837 and line 0x90, then exit(-1) at FUN_00681e09.
2. The popup's word at +8 must have both the bit of the mask at 0x6ce268
   (read from game memory: 1) and the bit of the mask at 0x6ce270 (4): its
   enabled and shown bits, as FUN_005085c0's asserts call them.
3. The row index at +0x464 must not be -1; the callback is the dword at row
   x 0x84 + 0xc4 (d2win-messages.md writes those in dwords: 0x21 and 0x31)
   and must not be null. Then game.exe calls it with ECX the popup and EDX
   whatever came in, and answers 1; every failed gate answers 0.

## The oracle

Each case seeds the popup's type, flags word, row index and callback slot,
plus a call site marker in EDX; the callback address is hooked (its answer
is discarded by the MOV EAX,1 after it), the diagnostic records the string
pointer and the site it finds in EAX, and the exit hook raises so an aborted
case ends where game.exe ends it. The type compare, both mask tests, the row
compare and the indexed load run in game.exe's own code. Observations: EAX,
the recorded calls and whether the process exited. Mutants
`type_check_is_skipped`, `the_enabled_bit_is_not_checked`,
`the_visible_bit_is_not_checked`, `row_minus_one_is_a_row`,
`the_null_callback_still_runs` and `the_answer_is_always_one` plant model
faults; each is caught at the default count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x5086A0
NAME = "popup_selected_row"
POPUP_GLOBAL = 0x87E974        # DAT_0087e974, the open popup list
TYPE_WORD = 0xb                # CMP dword ptr [ECX],0xb at 0x5086a6
FLAGS_WORD = 0x8               # the popup's flags word
ROW_WORD = 0x464               # its selected row index
CALLBACK_BASE = 0xC4           # row x 0x84 + 0xc4 holds the callback (dwords 0x31, stride 0x21)
ROW_STRIDE = 0x84              # IMUL EAX,EAX,0x84 at 0x5086e8
ENABLED_BIT = 1                # the mask dword at 0x6ce268, read from game memory
VISIBLE_BIT = 4                # the mask dword at 0x6ce270, read from game memory
DIAG = 0x408A60                # the diagnostic; nstack 0, the ADD ESP,0xC absorbs
EXIT = 0x681E09                # exit(-1); the hook raises, the real one does not return
EMPTY_STRING = 0x6CC837        # the empty string the diagnostic is handed
DIAG_SITE = 0x5086B5           # FUN_00408090's own return address, pushed to it
LIMIT = 20000
STOCK = ("8b 0d 74 e9 87 00" "83 39 0b" "74 1f" "68 90 00 00 00"
         "e8 db f9 ef ff" "50" "68 37 c8 6c 00" "e8 a0 03 f0 ff"
         "83 c4 0c" "6a ff" "e8 3f 97 17 00" "8b 41 08" "85 05 70 e2 6c 00"
         "74 2e" "85 05 68 e2 6c 00" "74 26" "8b 81 64 04 00 00" "83 f8 ff"
         "74 1b" "69 c0 84 00 00 00" "8b 84 08 c4 00 00 00" "85 c0" "74 0a"
         "ff d0" "b8 01 00 00 00" "c2 04 00" "33 c0" "c2 04 00")


def stock_bytes(machine):
    """The body the model rebuilds, so a patched exe claims nothing."""
    want = bytes.fromhex(STOCK.replace(" ", ""))
    got = bytes(machine.read(ADDR, len(want)))
    if got != want:
        raise SystemExit(f"FUN_{ADDR:08x} does not carry the {len(want)} body this oracle "
                         f"reads: {got.hex()}")


class Fatal(Exception):
    """Raised inside the FUN_00681e09 hook: the real exit does not return."""


class Rig:
    """One emulator with the row callback, the diagnostic and the exit hooked."""

    def __init__(self, exe):
        self.machine = machine = emu.Emu(exe)
        stock_bytes(machine)
        self.calls = []
        self.popup = machine.alloc(0x1000)
        self.callback_addr = machine.alloc(0x40)

        def on_callback(e):
            self.calls.append(("callback", e.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF,
                               e.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF))
            return 0

        def on_diag(e):
            site = e.mu.reg_read(UC_X86_REG_EAX) & 0xFFFFFFFF
            self.calls.append(("diag", e.arg(0) & 0xFFFFFFFF, site))
            return 0

        def on_exit(e):
            self.calls.append(("exit", e.arg(0) & 0xFFFFFFFF))
            raise Fatal(e.arg(0) & 0xFFFFFFFF)

        machine.hook(self.callback_addr, on_callback, 0)
        machine.hook(DIAG, on_diag, 0)
        machine.hook(EXIT, on_exit, 1)

    def run(self, case):
        (type_word, flags, row, cb_set) = case
        machine = self.machine
        self.calls = []
        machine.w32(self.popup, type_word & 0xFFFFFFFF)
        machine.w32(self.popup + FLAGS_WORD, flags & 0xFFFFFFFF)
        machine.w32(self.popup + ROW_WORD, row & 0xFFFFFFFF)
        # Plant the row -1 slot too (0xC4 - 0x84 = 0x40), so the row guard is
        # observable independently of the null-callback guard.
        machine.w32(self.popup + CALLBACK_BASE + row * ROW_STRIDE,
                    self.callback_addr if cb_set else 0)
        machine.w32(POPUP_GLOBAL, self.popup)
        marker = 0xC0DE_0000 + (type_word & 0xFF)
        try:
            result = machine.call(ADDR, 0xBEEF, edx=marker, limit=LIMIT)
            exited = False
        except Fatal:
            result = None
            exited = True
        return {"eax": result & 0xFFFFFFFF if result is not None else None,
                "calls": tuple(self.calls), "exited": exited}


def model(rig, case, mutation=None):
    """What FUN_005086a0 should leave: EAX, the recorded calls and the exit."""
    (type_word, flags, row, cb_set) = case
    if type_word != TYPE_WORD and mutation != "type_check_is_skipped":
        return {"eax": None, "exited": True,
                "calls": (("diag", EMPTY_STRING, DIAG_SITE), ("exit", 0xFFFF_FFFF))}
    enabled = flags & ENABLED_BIT
    visible = flags & VISIBLE_BIT
    if mutation == "the_enabled_bit_is_not_checked":
        enabled = VISIBLE_BIT
    if mutation == "the_visible_bit_is_not_checked":
        visible = ENABLED_BIT
    selected = row != -1 or mutation == "row_minus_one_is_a_row"
    has_callback = cb_set or mutation == "the_null_callback_still_runs"
    marker = 0xC0DE_0000 + (type_word & 0xFF)
    if enabled and visible and selected and has_callback:
        return {"eax": 1, "calls": (("callback", rig.popup, marker),), "exited": False}
    if mutation == "the_answer_is_always_one":
        return {"eax": 1, "calls": (), "exited": False}
    return {"eax": 0, "calls": (), "exited": False}


def fixed_cases():
    """(the popup's type word, its flags, the row index, a callback at the row)."""
    return [
        (0xb, ENABLED_BIT | VISIBLE_BIT, 2, True),   # open, enabled, shown, a row selected: runs
        (0xb, ENABLED_BIT, 0, True),                 # not shown: nothing runs
        (0xb, VISIBLE_BIT, 0, True),                 # not enabled: nothing runs
        (0xb, ENABLED_BIT | VISIBLE_BIT, -1, True),  # no row selected: nothing runs
        (0xb, ENABLED_BIT | VISIBLE_BIT, 1, False),  # the row's callback is null: nothing runs
        (0xa, ENABLED_BIT | VISIBLE_BIT, 3, True),   # the wrong type: the internal-error path
    ]


def random_case(rng):
    return (rng.choice([TYPE_WORD] * 4 + [rng.getrandbits(32)]),
            rng.randrange(0, 16), rng.choice([-1] + list(range(0, 8))), rng.random() < 0.5)


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first difference."""
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    rig.cases_run = len(cases)
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(rig, case, mutation)
        for key in ("eax", "calls", "exited"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{ADDR:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
    return None


MUTATIONS = ("type_check_is_skipped", "the_enabled_bit_is_not_checked",
             "the_visible_bit_is_not_checked", "row_minus_one_is_a_row",
             "the_null_callback_still_runs", "the_answer_is_always_one")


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
    if not exe.exists():
        raise SystemExit(f"{exe} does not exist")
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