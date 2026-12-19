#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0052a270 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python sbig_from_bytes_forward.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0052a270

`FUN_0052a270` (0x52a270..0x52a299, 39 bytes, plain `RET`, three saved
registers), the SRP.cpp wrapper srp-sha.md:51 names "a new number from n
bytes":

    0052a270  PUSH EBP
    0052a271  MOV EBP,ESP
    0052a273  PUSH ECX
    0052a274  PUSH ESI
    0052a275  PUSH EDI
    0052a276  LEA EAX,[EBP - 0x4]        ; the handle's output slot
    0052a279  PUSH EAX
    0052a27a  MOV ESI,EDX                ; the byte count
    0052a27c  MOV EDI,ECX                ; the bytes
    0052a27e  CALL 0x00423950            ; SBigNew(&slot)
    0052a283  MOV ECX,dword ptr [EBP - 0x4]
    0052a286  PUSH ESI                   ; the count
    0052a287  PUSH EDI                   ; the bytes
    0052a288  PUSH ECX                   ; the fresh handle
    0052a289  CALL 0x00423850            ; SBigFromBinary(handle, bytes, count), ret 0xc
    0052a28e  MOV EAX,dword ptr [EBP - 0x4]
    0052a291  POP EDI
    0052a292  POP ESI
    0052a293  MOV ESP,EBP
    0052a295  POP EBP
    0052a296  RET

So the argument in ECX is the byte buffer, the one in EDX its length, and the
answer is the fresh SBig handle `SBigNew` (`FUN_00423950`, source-sbig-api.md)
wrote into the frame slot. `SBigFromBinary` (`FUN_00423850`, the cited
`SBigFromBinary` of source-frontier.md, `ret 0xc`) parses those bytes into it;
its own answer is dropped and the handle comes back.

The two callees are hooked, so what this claims is the order of the two calls,
the three words each receives and the handle the function answers with. The
thirteen call sites `XrefsTo 0x52a270` lists on 2026-12-19 (in `FUN_00527f40`,
`FUN_005285a0` twice, `FUN_005286d0`, `FUN_00528760` twice, `FUN_00528970`,
`FUN_005289f0` twice and `FUN_00528ac0` four times) are the SRP and SHA paths
of srp-sha.md. Observables: EAX, the slot `SBigNew` wrote, the words
`SBigFromBinary` received and the ordered callee log. `--mutation-check` plants
one defect at a time in the model.
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EIP, UC_X86_REG_ESP)

import emu

FUNC = 0x52A270
NAME = "sbig_from_bytes_forward"
MASK = 0xFFFFFFFF
CALL_LIMIT = 20_000
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

SNEW = 0x423950                                # SBigNew(out_slot): writes its handle into *slot
SBF = 0x423850                                 # SBigFromBinary(handle, bytes, count), ret 0xc
PRESET = 0xDEADBEEF


def model(bytes_pointer, count, handle, parse_answer, mutation=None):
    """What the disassembly says the case answers, with one defect planted."""
    bytes_pointer &= MASK
    count &= MASK
    log = []
    if mutation != "snew_skipped":
        log.append(("snew",))
    if mutation != "parse_skipped":
        log.append(("parse", handle, bytes_pointer, count))
    kept = handle
    if mutation == "kept_is_the_count":
        kept = count
    elif mutation == "kept_is_the_bytes":
        kept = bytes_pointer
    elif mutation == "kept_off":
        kept = (kept + 1) & MASK
    eax = kept
    if mutation == "eax_zero":
        eax = 0
    elif mutation == "eax_is_the_parse_answer":
        eax = parse_answer
    return {"eax": eax & MASK, "slot": kept & MASK, "log": log}


class Rig:
    """One emulator; the hooks stay planted and each case primes the two callee
    answers and calls FUN_0052a270 with its two registers."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.log = []
        self.handle = 0
        self.parse_answer = 0
        self.slot = 0
        machine = self.machine
        machine.hook(SNEW, self._snew, 1)
        machine.hook(SBF, self._sbf, 3)

    def _snew(self, machine):
        # the entry pushes the slot's address: the callee's argument sits at [ESP+4]
        slot = machine.arg(0)
        self.slot = slot
        self.log.append(("snew",))
        machine.w32(slot, self.handle)
        return 0

    def _sbf(self, machine):
        self.log.append(("parse", machine.arg(0), machine.arg(1), machine.arg(2)))
        return self.parse_answer

    def run(self, case):
        """(bytes, count, handle, parse_answer): call and return EAX, the slot
        word and the ordered callee log."""
        bytes_pointer, count, handle, parse_answer = case
        machine = self.machine
        self.log = []
        self.handle = handle & MASK
        self.parse_answer = parse_answer & MASK
        answer = machine.call(FUNC, ecx=bytes_pointer & MASK, edx=count & MASK,
                              limit=CALL_LIMIT)
        eip = machine.mu.reg_read(UC_X86_REG_EIP)
        if eip != emu.RET_MAGIC:
            raise RuntimeError(f"FUN_{FUNC:08x} did not return cleanly: eip=0x{eip:08x}")
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
            raise RuntimeError(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")
        return {"eax": answer & MASK, "slot": machine.r32(self.slot),
                "log": list(self.log)}


def describe(key, got, want):
    return f"got={got!r} want={want!r}"


CHECK_MUTATIONS = ("eax_zero", "log_truncated", "log_reversed")

MUTATIONS = (
    "snew_skipped",
    "parse_skipped",
    "kept_is_the_count",
    "kept_is_the_bytes",
    "kept_off",
    "eax_zero",
    "eax_is_the_parse_answer",
    "log_truncated",
    "log_reversed",
)


def fixed_cases():
    """The hand-picked cases: the ordinary call, a null buffer, a zero count, a
    null handle and the word shapes the two registers take."""
    return [
        (0x20010000, 32, 0x20020000, 1),          # the ordinary call
        (0, 32, 0x20020000, 1),                   # a null buffer
        (0x20010000, 0, 0x20020000, 1),           # a zero count
        (0x20010000, 32, 0, 1),                   # SBigNew answers nothing
        (0x20010000, 32, 0x20020000, 0),          # the parse refuses
        (MASK, MASK, MASK, MASK),                 # each word at its top
        (1, 2, 3, 4),                             # small words
    ]


def random_case(rng):
    bytes_pointer = rng.choice([0, 1, rng.randrange(0, 0x100000000)])
    count = rng.choice([0, 1, rng.randrange(0, 0x100000000)])
    handle = rng.choice([0, rng.randrange(0, 0x100000000)])
    parse_answer = rng.choice([0, 1, rng.randrange(0, 0x100000000)])
    return (bytes_pointer, count, handle, parse_answer)


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    rig.cases_run = len(cases)                    # what the ok line reports
    for number, case in enumerate(cases):
        got = rig.run(case)
        bent = None if mutation in CHECK_MUTATIONS else mutation
        want = model(*case, bent)
        if mutation == "eax_zero":
            want["eax"] = 0
        elif mutation == "log_truncated":
            want["log"] = want["log"][:-1]
        elif mutation == "log_reversed":
            want["log"] = want["log"][::-1]
        for key in ("eax", "slot", "log"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261219)
    parser.add_argument("--count", type=int, default=60)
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
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} {NAME}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":

    main()