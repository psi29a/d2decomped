#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005070d0 (pentspin_open) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python pentspin_open.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 005070d0

FUN_005070d0 takes no arguments (97 bytes, 0x5070d0..0x507130) and loads
the front end's pentspin archive, the one menu.md keeps at DAT_87e96c.
Measured body:

1. A non-zero DAT_87e96c is fatal: the assert triple runs (site 0x103 via
   FUN_00408090, report FUN_00408a60 with the text at 0x6cc837) and
   FUN_00681e09 ends the run.
2. Otherwise the wsprintfA import (the cell at [0x6cc468], answered by
   the emulator's own import layer) formats "%s\\UI\\CURSOR\\Pentspin"
   with "DATA\\GLOBAL" into a stack buffer, and OpenFile (FUN_004fa9b0,
   ECX the buffer EDX 0) opens it; its handle is stored in DAT_87e96c.

## The oracle

Each case presets DAT_87e96c and seeds the handle answer; the assert site,
the report, the exit and OpenFile are hooked to record and answer (the
fatal triple follows the house pattern: exit raises and the case ends
"exit" with EAX 0), while wsprintfA runs on the emulator's import layer.
The observations are EAX, whether the run ended, DAT_87e96c afterwards and
the recorded calls, OpenFile's being the formatted path itself. Mutants
`fatal_when_zero`, `exit_argument_is_zero`, `report_uses_delete_string`,
`path_uses_forward_slashes`, `open_mpq_handle_not_zero` and
`stored_word_is_plus_one` plant model faults; each is caught at the
default count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x5070D0
NAME = "pentspin_open"
ASSERT_SITE = 0x408090             # returns the call-site address, nstack 0
REPORT = 0x408A60                  # records its arguments, nstack 0
EXIT = 0x681E09                    # ends the run; raises here
OPEN_FILE = 0x4FA9B0               # (ECX a name, EDX an mpq handle), nstack 0
GLOBAL_WORD = 0x87E96C             # DAT_87e96c, the pentspin handle
TEXT_PTR = 0x6CC837                # the report's assert text
DELETE_PTR = 0x6CC824              # the "delete" string one mutant uses
FORMATTED = r"DATA\GLOBAL\UI\CURSOR\Pentspin"
LIMIT = 20000
STOCK = ("55" "8b ec" "81 ec 04 01 00 00" "83 3d 6c e9 87 00 00" "74 1f"
         "68 03 01 00 00" "e8 a4 0f f0 ff" "50" "68 37 c8 6c 00"
         "e8 69 19 f0 ff" "83 c4 0c" "6a ff" "e8 08 ad 17 00" "68 18 41 6d 00"
         "8d 85 fc fe ff ff" "68 94 65 6d 00" "50" "ff 15 68 c4 6c 00"
         "83 c4 0c" "33 d2" "8d 8d fc fe ff ff" "e8 88 38 ff ff"
         "a3 6c e9 87 00" "8b e5" "5d" "c3")


class Fatal(Exception):
    """FUN_00681e09's exit, raised inside the hook."""


def stock_bytes(machine):
    """The body the model rebuilds, so a patched exe claims nothing."""
    want = bytes.fromhex(STOCK.replace(" ", ""))
    got = bytes(machine.read(ADDR, len(want)))
    if got != want:
        raise SystemExit(f"FUN_{ADDR:08x} does not carry the {len(want)} body this oracle "
                         f"reads: {got.hex()}")


class Rig:
    """One emulator with the assert triple, wsprintfA and OpenFile hooked."""

    def __init__(self, exe):
        self.machine = machine = emu.Emu(exe)
        stock_bytes(machine)
        self.calls = []
        self.handle = 0

        def on_site(e):
            site = e.mu.reg_read(UC_X86_REG_ESP)
            site = e.r32(site)
            self.calls.append(("address", (site & 0xFFFFFFFF,)))
            return site

        def on_report(e):
            self.calls.append(("report", e.arg(0), e.arg(1)))
            return 0

        def on_exit(e):
            self.calls.append(("exit", e.arg(0) & 0xFFFFFFFF))
            raise Fatal()

        def on_open(e):
            ptr = e.mu.reg_read(UC_X86_REG_ECX)
            raw = bytes(e.mu.mem_read(ptr, 64))
            text = raw.split(b"\x00", 1)[0].decode("latin-1")
            self.calls.append(("open", text, e.mu.reg_read(UC_X86_REG_EDX)))
            return self.handle

        machine.hook(ASSERT_SITE, on_site, 0)
        machine.hook(REPORT, on_report, 0)
        machine.hook(EXIT, on_exit, 0)
        machine.hook(OPEN_FILE, on_open, 0)

    def run(self, case):
        (preset, handle) = case
        machine = self.machine
        self.calls = []
        self.handle = handle & 0xFFFFFFFF
        machine.w32(GLOBAL_WORD, preset & 0xFFFFFFFF)
        ended = "done"
        try:
            result = machine.call(ADDR, limit=LIMIT)
        except Fatal:
            ended = "exit"
            result = 0
        return {"eax": result & 0xFFFFFFFF, "ended": ended,
                "global": machine.r32(GLOBAL_WORD), "calls": tuple(self.calls)}


def model(rig, case, mutation=None):
    """What FUN_005070d0 should leave: the handle word and the recorded calls."""
    (preset, handle) = case
    calls = []
    if (preset != 0) != (mutation == "fatal_when_zero"):
        site = ADDR + 0x1C                 # the call at 0x5070e7 returns here
        calls.append(("address", (site & 0xFFFFFFFF,)))
        text = DELETE_PTR if mutation == "report_uses_delete_string" else TEXT_PTR
        calls.append(("report", text, site & 0xFFFFFFFF))
        exit_word = 0 if mutation == "exit_argument_is_zero" else 0xFFFFFFFF
        calls.append(("exit", exit_word))
        return {"eax": 0, "ended": "exit", "global": preset & 0xFFFFFFFF,
                "calls": tuple(calls)}
    name = FORMATTED.replace("\\", "/") if mutation == "path_uses_forward_slashes" \
        else FORMATTED
    mpq = 1 if mutation == "open_mpq_handle_not_zero" else 0
    calls.append(("open", name, mpq))
    stored = ((handle + 1) & 0xFFFFFFFF) if mutation == "stored_word_is_plus_one" \
        else handle & 0xFFFFFFFF
    return {"eax": handle & 0xFFFFFFFF, "ended": "done", "global": stored,
            "calls": tuple(calls)}


def fixed_cases():
    """(the preset in DAT_87e96c, the handle answer)."""
    return [
        (0, 0x0000_0101),                # first load: the archive opens
        (0, 0xDEAD_BEEF),                # another handle value
        (0x0000_0202, 0x0000_0303),      # already loaded: fatal, word kept
        (0xFFFF_FFFF, 0x0000_0404),      # and fatal with a negative-looking word
    ]


def random_case(rng):
    return (rng.choice((0, 0, rng.getrandbits(32))), rng.getrandbits(32))


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first difference."""
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    rig.cases_run = len(cases)
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(rig, case, mutation)
        for key in ("eax", "ended", "global", "calls"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{ADDR:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
    return None


MUTATIONS = ("fatal_when_zero", "exit_argument_is_zero", "report_uses_delete_string",
             "path_uses_forward_slashes", "open_mpq_handle_not_zero",
             "stored_word_is_plus_one")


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