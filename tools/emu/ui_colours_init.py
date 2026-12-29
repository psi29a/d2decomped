# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's UI colour chain FUN_00452130 (ui_colours_init) against a
model written from its disassembly.

Run: cd tools/emu && ./.venv/bin/python ui_colours_init.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 00452130

    00452130  CALL 0x00483960                ; eight names, in this order
    00452135  CALL 0x00499e10
    0045213a  CALL 0x00499e30
    0045213f  CALL 0x004ab2f0
    00452144  CALL 0x00497250
    00452149  CALL 0x00497270
    0045214e  CALL 0x004972b0
    00452153  JMP 0x00497290                 ; the last one by a tail jump

(`Disasm 00452130..00452170`, 35 bytes, read on 2026-12-21.) The whole function: it
takes nothing, keeps no frame, touches no register of its own and answers whatever
FUN_00497290 answers, because the last call is a jump. Each name sets a colour global
from the palette — names.tsv gives FUN_00499e30 as DAT_007bf034 = (0,0,0) and
FUN_004972b0 as 0x7bef6c..0x7bef6f = the four primary pairs — and unnamed-frontier.md:73
and names.tsv:581 list them without an order. The one caller is `FUN_0044e100` at
0x44e1bb, which passes nothing either.

All eight are hooked here, each leaving the stack as it found it, so this function's
own behaviour is what shows: which name ran, in what order, with which registers, and
the return site each saw — the seven called ones see their own caller's next
instruction, while the tail-jumped one sees its caller's return address. EAX at the
end is that last name's answer. `--mutation-check` plants one defect at a time in the
model: `order_swapped`, `call_missing`, `first_call_skipped`, `duplicates_a_call`,
`registers_cleared_first`, `tail_call_became_a_call`, `answers_the_first` and
`ebp_clobbered`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBP, UC_X86_REG_EBX, UC_X86_REG_ECX,
                               UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESI,
                               UC_X86_REG_EDI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x452130
CHAIN = (0x483960, 0x499E10, 0x499E30, 0x4AB2F0, 0x497250, 0x497270, 0x4972B0, 0x497290)
RET_SITES = (0x452135, 0x45213A, 0x45213F, 0x452144, 0x452149, 0x45214E, 0x452153)
TAIL_RETURN_SITE = 0x452158          # what a CALL instead of the JMP would leave there

MASK32 = 0xFFFFFFFF
SP_TOP = emu.STACK + emu.STACK_SIZE - 0x1000   # where emu.Emu.call starts


class Case:
    """The registers a chain call arrives with; the function forwards them untouched."""

    def __init__(self, ecx=0, edx=0, ebx=0, esi=0, edi=0):
        self.values = {"ecx": ecx & MASK32, "edx": edx & MASK32, "ebx": ebx & MASK32,
                       "esi": esi & MASK32, "edi": edi & MASK32}

    def __repr__(self):
        return "(" + ", ".join(f"{name}={value:#x}" for name, value in sorted(self.values.items())) + ")"


def fixed_cases():
    """Zeros, then every register distinct and at its interesting values."""
    return (
        Case(),
        Case(0xFFFFFFFF, 1),
        Case(1, 0xFFFFFFFF),
        Case(0x80000000, 0x7FFFFFFF, 0xDEADBEEF, 0xCAFEF00D, 0x25),
    )


def random_case(rng):
    return Case(*(rng.choice((0, 1, 0xFFFFFFFF, 0x80000000, rng.getrandbits(32)))
                   for _ in range(5)))


class Rig:
    """One emulator; the eight names are hooked and answer with values of their own."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.seen = []                     # one record per name that ran, this case only
        for index, address in enumerate(CHAIN):
            self.machine.hook(address, lambda e, at=index: self.hit(at, e), 0)

    def hit(self, index, machine):
        """A name ran: record which, the registers it saw and its return site."""
        self.seen.append((CHAIN[index], machine.r32(machine.mu.reg_read(UC_X86_REG_ESP)),
                          machine.mu.reg_read(UC_X86_REG_ECX),
                          machine.mu.reg_read(UC_X86_REG_EDX)))
        return 0x100 + index               # each answers with a value of its own

    def run(self, case):
        """Call the chain and report what ran and what was left behind."""
        machine = self.machine
        self.seen.clear()
        returned = machine.call(FUNC, regs={"ecx": case.values["ecx"], "edx": case.values["edx"],
                                            "ebx": case.values["ebx"], "esi": case.values["esi"],
                                            "edi": case.values["edi"]}, limit=1000)
        read = machine.mu.reg_read
        return {
            "calls": tuple(self.seen),
            "eax": returned,
            "ecx": read(UC_X86_REG_ECX),
            "edx": read(UC_X86_REG_EDX),
            "ebx": read(UC_X86_REG_EBX),
            "esi": read(UC_X86_REG_ESI),
            "edi": read(UC_X86_REG_EDI),
            "ebp": read(UC_X86_REG_EBP),
            "esp": read(UC_X86_REG_ESP),
            "eip": read(UC_X86_REG_EIP),
        }


def model(case, got, mutation=None):
    """What the chain does: the eight names in order, each with the registers it was
    given, the last of them by a tail jump so it sees this function's own caller."""
    running = list(CHAIN)
    if mutation == "call_missing":                      # one name never runs
        del running[4]
    elif mutation == "first_call_skipped":
        running = running[1:]
    elif mutation == "order_swapped":                   # two neighbours exchanged
        running[2], running[3] = running[3], running[2]
    elif mutation == "duplicates_a_call":               # one runs twice, the other once
        running[5] = running[4]

    calls = []
    for position, address in enumerate(running):
        site = TAIL_RETURN_SITE if (position == len(running) - 1
                                    and mutation == "tail_call_became_a_call") else None
        if site is None:
            site = RET_SITES[position] if position < len(RET_SITES) else emu.RET_MAGIC
        calls.append((address, site, case.values["ecx"], case.values["edx"]))
    if mutation == "registers_cleared_first":           # a port that zeroes them first
        calls = tuple((address, site, 0, 0) for address, site, _, _ in calls)

    answer = 0x100 + CHAIN.index(running[-1]) if running else 0
    if mutation == "answers_the_first":                 # a port that keeps the first answer
        answer = 0x100
    return {
        "calls": tuple(calls),
        "eax": answer & MASK32,
        "ecx": case.values["ecx"],
        "edx": case.values["edx"],
        "ebx": case.values["ebx"],
        "esi": case.values["esi"],
        "edi": case.values["edi"],
        "ebp": SP_TOP - 8 if mutation == "ebp_clobbered" else 0,
        "esp": SP_TOP,
        "eip": emu.RET_MAGIC,
    }


MUTATIONS = (
    "order_swapped", "call_missing", "first_call_skipped", "duplicates_a_call",
    "registers_cleared_first", "tail_call_became_a_call", "answers_the_first",
    "ebp_clobbered",
)

KEYS = ("calls", "eax", "ecx", "edx", "ebx", "esi", "edi", "ebp", "esp", "eip")


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, got, mutation)
        for key in KEYS:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
    return None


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
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} ui_colours_init")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()