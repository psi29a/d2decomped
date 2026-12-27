#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0040b600 (source_line_lookup) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python source_line_lookup.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0040b600

FUN_0040b600 takes the process handle at [esp + 4] and an address at
[esp + 8], with EDI as the displacement out and EBX as the file buffer
(88 bytes, 0x40b600..0x40b657). exceptions.md "Symbols" describes it: a
SymGetLineFromAddr walk from the address down. Measured body:

1. The function pointer sits at DAT_0075cfe4; when it is clear the call
   returns 0 without trying anything.
2. Otherwise it calls SymGetLineFromAddr(process, address, EDI, EBX) — a
   four-argument stdcall — and retries at each of the 99 bytes below:
   attempt k passes address - k. A success answers 1; 100 failures answer 0.
3. A success found below the first address writes its byte distance to
   [EDI]; a success at the address leaves the cell alone.

## The oracle

Each case plants the pointer slot (this oracle's own stub or clear), seeds
which attempt answers, and calls; the observations are EAX, the recorded
calls (their four arguments) and the displacement cell afterwards. Mutants
`missing_pointer_returns_one`, `off_by_one_attempts`, `walks_upwards`,
`displacement_never_written`, `swapped_output_pointers` and
`first_call_shifted` plant model faults; each is caught at the default
count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x40B600
NAME = "source_line_lookup"
SLOT = 0x75CFE4                # DAT holding SymGetLineFromAddr, planted per case
ATTEMPTS = 100                 # the address and the 99 bytes below it
LIMIT = 20000
STOCK = ("55" "8b ec" "a1 e4 cf 75 00" "85 c0" "75 04" "5d" "c2 08 00"
         "8b 4d 0c" "8b 55 08" "56" "53" "57" "51" "52" "33 f6" "ff d0"
         "85 c0" "75 24" "83 c6 01" "83 fe 64" "74 26" "8b 45 0c"
         "8b 4d 08" "53" "57" "2b c6" "50" "51" "ff 15 e4 cf 75 00"
         "85 c0" "74 e2" "85 f6" "74 02" "89 37" "b8 01 00 00 00"
         "5e" "5d" "c2 08 00" "33 c0" "5e" "5d" "c2 08 00")


def stock_bytes(machine):
    """The body the model rebuilds, so a patched exe claims nothing."""
    want = bytes.fromhex(STOCK.replace(" ", ""))
    got = bytes(machine.read(ADDR, len(want)))
    if got != want:
        raise SystemExit(f"FUN_{ADDR:08x} does not carry the {len(want)} body this oracle "
                         f"reads: {got.hex()}")


class Rig:
    """One emulator; each case plants the pointer slot and seeds one answer."""

    def __init__(self, exe):
        self.machine = machine = emu.Emu(exe)
        stock_bytes(machine)
        self.api_code = machine.alloc(0x40)
        self.disp_cell = machine.alloc(0x20)
        self.fname_block = machine.alloc(0x20)
        self.calls = []
        self.success_at = None
        self.attempt = 0

        def on_api(e):
            answer = 1 if self.success_at == self.attempt else 0
            self.attempt += 1
            self.calls.append((e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
            return answer

        machine.hook(self.api_code, on_api, 4)

    def run(self, case):
        (present, proc, address, disp_in, success_at) = case
        machine = self.machine
        self.calls = []
        self.success_at = success_at if present else None
        self.attempt = 0
        machine.w32(SLOT, self.api_code if present else 0)
        machine.w32(self.disp_cell, disp_in & 0xFFFFFFFF)
        result = machine.call(ADDR, proc, address,
                              regs={"EDI": self.disp_cell, "EBX": self.fname_block},
                              limit=LIMIT)
        return {"eax": result & 0xFFFFFFFF,
                "eip": machine.mu.reg_read(UC_X86_REG_EIP),
                "esp": machine.mu.reg_read(UC_X86_REG_ESP),
                "calls": tuple(self.calls),
                "disp": machine.r32(self.disp_cell)}


def model(rig, case, mutation=None):
    """What FUN_0040b600 should answer: 1 with the walk's distance at [EDI]."""
    (present, proc, address, disp_in, success_at) = case
    result = 0
    calls = ()
    disp = disp_in & 0xFFFFFFFF
    if present or mutation == "missing_pointer_returns_one":
        limit = ATTEMPTS - 1 if mutation == "off_by_one_attempts" else ATTEMPTS
        for index in range(limit):
            base = address - 1 if mutation == "first_call_shifted" else address
            sign = 1 if mutation == "walks_upwards" else -1
            walk_address = (base + sign * index) & 0xFFFFFFFF
            disp_ptr, fname_ptr = ((rig.fname_block, rig.disp_cell)
                                   if mutation == "swapped_output_pointers"
                                   else (rig.disp_cell, rig.fname_block))
            calls += ((proc, walk_address, disp_ptr, fname_ptr),)
            if present and success_at is not None and index == success_at:
                result = 1
                if index > 0 and mutation != "displacement_never_written":
                    disp = index
                break
    return {"eax": result & 0xFFFFFFFF, "eip": emu.RET_MAGIC,
            "esp": emu.STACK + emu.STACK_SIZE - 0x1000, "calls": calls, "disp": disp}


def fixed_cases():
    """(slot present?, process, address, displacement cell in, the answering attempt)."""
    return [
        (False, 0x1234, 0x401000, 0x5A5A5A5A, None),          # no pointer: nothing tried
        (True, 0x999, 0x401000, 0x11, 0),                     # the address itself answers
        (True, 0x999, 0x402AB0, 0x22, 1),                     # one byte below writes 1
        (True, 0x7, 0x408F00, 0x33, 37),                      # late in the walk
        (True, 0x999, 0x403C10, 0x44, ATTEMPTS - 1),          # the last of the hundred
        (True, 0x8, 0x405500, 0x55, None),                    # none of them answers
    ]


def random_case(rng):
    present = rng.random() >= 0.2
    return (present, rng.getrandbits(32), 0x400000 + rng.getrandbits(20),
            rng.getrandbits(32),
            None if not present else rng.choice((0, 1, 2, 98, 99, rng.getrandbits(7))))


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first difference."""
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    rig.cases_run = len(cases)
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(rig, case, mutation)
        for key in ("eax", "eip", "esp", "calls", "disp"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{ADDR:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
    return None


MUTATIONS = ("missing_pointer_returns_one", "off_by_one_attempts", "walks_upwards",
             "displacement_never_written", "swapped_output_pointers", "first_call_shifted")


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