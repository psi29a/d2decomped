#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004045f0 (report_folder_make) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python report_folder_make.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004045f0

FUN_004045f0 takes one stack argument, a path (99 bytes, 0x4045f0..0x404652;
crash-report.md "Where the report goes": it makes the report's folder).
Measured body:

1. MultiByteToWideChar (the import at [0x6cc29c], code page 0xfde9) copies
   the path, NUL-terminated (count -1), into a stack buffer at ebp-0x20c
   with room for 0x104 units. The emulator's import layer runs it for real.
2. A non-zero result calls the folder step FUN_00404560 with ECX the buffer
   (the CreateDirectory retry over the 0x5c and 0x2f separators); a zero
   result returns through the cookie helper with AL cleared. The cases take
   the non-zero exit, the one an invalid source would need under the import
   layer.
3. The cookie helper FUN_00681a48 runs on both exits and preserves EAX: the
   nonzero path returns the folder step's result (1 in the hooked step), the
   zero path clears AL and returns 0.

## The oracle

Each case plants a path; the folder step and the helper are hooked to record
and answer, and the folder hook reads the wide buffer back so the conversion
itself is observed. The cookie hook preserves EAX. The observations are EAX
and the recorded calls. Mutants `folder_step_skipped`, `eax_is_zero`,
`buffer_offset_one_unit`, `text_is_utf8_decoded` and `nul_in_source_is_copied`
plant model faults; each is caught at the default count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x4045F0
NAME = "report_folder_make"
STEP = 0x404560                  # the folder step, thiscall with ECX the wide buffer
SEAL = 0x681A48                  # cookie helper; preserves EAX
WIDE_UNITS = 0x104               # room for the converted path at ebp-0x20c
LIMIT = 20000
STOCK = ("55" "8b ec" "81 ec 0c 02 00 00" "a1 e0 9d 74 00" "33 c5" "89 45 fc"
         "8b 45 08" "68 04 01 00 00" "8d 8d f4 fd ff ff" "51" "6a ff" "50"
         "6a 00" "68 e9 fd 00 00" "ff 15 9c c2 6c 00" "85 c0" "75 12" "32 c0"
         "8b 4d fc" "33 cd" "e8 16 d4 27 00" "8b e5" "5d" "c2 04 00"
         "8d 8d f4 fd ff ff" "e8 1d ff ff ff" "8b 4d fc" "33 cd"
         "e8 fb d3 27 00" "8b e5" "5d" "c2 04 00")


def stock_bytes(machine):
    """The body the model rebuilds, so a patched exe claims nothing."""
    want = bytes.fromhex(STOCK.replace(" ", ""))
    got = bytes(machine.read(ADDR, len(want)))
    if got != want:
        raise SystemExit(f"FUN_{ADDR:08x} does not carry the {len(want)} body this oracle "
                         f"reads: {got.hex()}")


class Rig:
    """One emulator with the folder step and the cookie helper hooked."""

    def __init__(self, exe):
        self.machine = machine = emu.Emu(exe)
        stock_bytes(machine)
        self.calls = []
        self.source = machine.alloc(0x300)

        def on_step(e):
            buffer = e.mu.reg_read(UC_X86_REG_ECX)
            text = bytearray()
            for offset in range(0, WIDE_UNITS * 2, 2):
                unit = int.from_bytes(bytes(e.mu.mem_read(buffer + offset, 2)), "little")
                if not unit:
                    break
                text.append(unit & 0xFF)      # the import writes one byte per unit
            self.calls.append(("folder", text.decode("latin-1")))
            return 1

        def on_seal(e):
            self.calls.append(("seal",))
            return e.mu.reg_read(UC_X86_REG_EAX) & 0xFFFFFFFF

        machine.hook(STEP, on_step, 0)
        machine.hook(SEAL, on_seal, 0)

    def run(self, case):
        path = case
        machine = self.machine
        self.calls = []
        machine.mu.mem_write(self.source, path + b"\x00")
        result = machine.call(ADDR, self.source, limit=LIMIT)
        return {"eax": result & 0xFFFFFFFF, "calls": tuple(self.calls)}


def converted(path):
    """What the import layer leaves in the buffer: count -1 stops at the first NUL."""
    return path.split(b"\x00", 1)[0].decode("latin-1")


def model(rig, case, mutation=None):
    """What FUN_004045f0 should leave: EAX and the recorded calls."""
    path = case
    text = converted(path)
    if mutation == "text_is_utf8_decoded":
        text = path.decode("utf-8")
    if mutation == "nul_in_source_is_copied":
        text = path.decode("latin-1")
    if mutation == "buffer_offset_one_unit":
        text = text[1:]
    calls = []
    if mutation != "folder_step_skipped":
        calls.append(("folder", text))
    eax = 1
    if mutation == "eax_is_zero":
        eax = 0
    calls.append(("seal",))
    return {"eax": eax, "calls": tuple(calls)}


def fixed_cases():
    """The planted path bytes."""
    return [
        b"BlizzardError",         # a plain relative folder name
        b"A" * 0x103,             # the longest path the buffer holds
        b"\xc3\xa9name",          # UTF-8 bytes read as Latin-1 units
        b"AB\x00CD",              # an embedded NUL ends the copy
    ]


def random_case(rng):
    length = rng.choice((0, rng.randrange(1, 0x40), rng.randrange(0x40, 0x104)))
    path = bytes(rng.randrange(1, 0x100) for _ in range(length))
    return path


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first difference."""
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    rig.cases_run = len(cases)
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(rig, case, mutation)
        for key in ("eax", "calls"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{ADDR:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
    return None


MUTATIONS = ("folder_step_skipped", "eax_is_zero", "buffer_offset_one_unit",
             "text_is_utf8_decoded", "nul_in_source_is_copied")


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