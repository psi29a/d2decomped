# SPDX-License-Identifier: GPL-3.0-or-later
"""SEVT.CPP trampolines on game.exe 1.14d, against a model.

Run: cd tools/emu && .venv/bin/python sevt_trampolines.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0042e5b0 FUN_0042fef0

Two 4-instruction, 9-byte `SOURCE/SEVT.CPP` trampolines, read from the disassembly
and run on game.exe's own code.  `FUN_0042e5b0` is
`PUSH EBP; MOV EBP,ESP; POP EBP; JMP 0x686900`; `FUN_0042fef0` is the same shape
with target `0x42fde0`.  The PUSH/POP pair restores EBP and leaves ESP unchanged,
so the only observable effect is that EIP becomes the jump target.  They take no
arguments and have no return.

The oracle executes exactly four instructions (a budget that lands EIP on the
jump target) and checks that EIP equals the target, that ESP is unchanged
(base - 4, the return-sentinel slot) and that EBP is restored to 0.  It runs
game.exe's own code; no MPQs or files are used.  d2d has no port of these
SEVT.CPP helpers.
"""
import argparse
import hashlib
import os
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EBP, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

# (name, func, target): the trampoline address and its jump target.
ROWS = [
    ("jmp_686900", 0x42E5B0, 0x686900),
    ("jmp_char_classify", 0x42FEF0, 0x42FDE0),
]


class Rig:
    """An emulator that executes a trampoline and requires it to land on its target."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.base = emu.STACK + emu.STACK_SIZE - 0x1000

    def run(self, address):
        """Execute the four trampoline instructions (a budget of 4 lands EIP on the
        jump target) and return the landing EIP.  Raises if ESP or EBP is left
        dirty (the PUSH/POP must cancel)."""
        machine = self.machine
        machine.call(address, limit=4)
        eip = machine.mu.reg_read(UC_X86_REG_EIP)
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        if esp != self.base - 4:
            raise SystemExit(
                f"FUN_{address:08x} left the stack dirty: {esp:08x} (want {self.base - 4:08x})")
        ebp = machine.mu.reg_read(UC_X86_REG_EBP)
        if ebp != 0:
            raise SystemExit(f"FUN_{address:08x} left EBP dirty: {ebp:08x}")
        return eip


def expected_target(target, mutation, func):
    """Stock model: the trampoline forwards to its target.  A planted mutation
    predicts a different landing address."""
    if mutation == "wrong_target":
        return target + 4
    if mutation == "no_jump":
        return func
    if mutation == "short":
        return func + 4
    return target


def check_row(rig, count, row, mutation=None):
    """Test one row (with an optional planted mutation).  Returns None when every
    case matches, else a message."""
    name, func, target = row
    for number in range(count):
        got = rig.run(func)
        want = expected_target(target, mutation, func)
        if got != want:
            return (f"case {number} FUN_{func:08x} ({name}) "
                    f"got=0x{got:08x} want=0x{want:08x}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = (args.exe or Path(os.environ.get(
        "D2_GAME_EXE", str(Path(emu.data_path()) / "bin" / "game.exe"))))
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    for row in ROWS:
        difference = check_row(rig, args.count, row)
        if difference:
            raise SystemExit(f"FAIL {difference}")
    print(f"ok: {args.count} cases across {len(ROWS)} SEVT.CPP "
          f"trampoline{'s' if len(ROWS) != 1 else ''}")
    if args.mutation_check:
        MUTS = ("wrong_target", "no_jump", "short")
        for row in ROWS:
            name, func, target = row
            for mutation in MUTS:
                caught = check_row(rig, args.count, row, mutation)
                if not caught:
                    raise SystemExit(f"FAIL mutation {mutation} (FUN_{func:08x}) not caught")
                print(f"caught {name}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
