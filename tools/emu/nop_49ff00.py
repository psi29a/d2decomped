# SPDX-License-Identifier: GPL-3.0-or-later
r"""nop_49ff00 against game.exe (FUN_0049ff00).

    cd tools/emu
    .venv/bin/python -u nop_49ff00.py --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 0049ff00

FUN_0049ff00 is one byte, the plain `RET` at 0x49ff00 (stubs.md's group of
seven "one ret each" stubs; frontier-ring.md's `nop_` family). Its only call
site is FUN_00455ae0's screen-0x10 arm at 0x455d0c, after the pair of calls to
FUN_004f59a0 and FUN_00451e10 (ui_dispatch.py's TABLE row for screen 0x10);
a byte scan of the image found no other call, jump or pointer. The stub reads
no global and writes
nothing: it hands EAX, EBX, ECX, EDX, ESI and EDI back as they came in, pops
no stack word, and returns to its caller.

The observables are the answer register and each carried register, the ESP the
bare `RET` leaves (the base machine.call starts from), and a snapshot of the
0x700000..0x800000 data window the stub must leave untouched. A case varies
the four carried registers; each of the three mutants diverges on any fixed
case (the self-check below proves it) and is caught at the default count and
at `--count 1`.

Re-check: Ghidra headless `Disasm 0x49ff00 0x49ff01`, `XrefsTo 0x49ff00`;
the byte scan above reproduces the single call site on 2026-12-30.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EDI, UC_X86_REG_EIP, UC_X86_REG_ESI,
                               UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

FUNC = 0x49FF00
NAME = "nop_49ff00"
WINDOW_BASE = 0x700000               # the data window the stub must not write
WINDOW_SIZE = 0x100000
CALL_LIMIT = 200_000

BASE = emu.STACK + emu.STACK_SIZE - 0x1000   # machine.call's stack base
M32 = 0xFFFF_FFFF

# (name, address, original byte, broken byte) — every original is checked
# against game.exe's bytes with pefile before it is applied to a fresh
# emulator; the addresses were read from that file, not from memory.
MUTATIONS = [
    ("int3_instead_of_ret", 0x49FF00, 0xC3, 0xCC),     # traps instead of returning
    ("ret_pops_two_bytes", 0x49FF00, 0xC3, 0xC2),      # ret imm16 eats the int3 padding
    ("leave_instead_of_ret", 0x49FF00, 0xC3, 0xC9),    # leave with the frame pointer gone
]


class CaseFailure(Exception):
    """A run disagrees with the model."""


# A case is (eax, ecx, edx, ebx): the four registers the stub must hand back
# untouched. machine.call clears EAX/EBX/ESI/EDI and takes ECX/EDX as
# arguments; regs supplies EAX and EBX, so every carried register is checked.

def make_case(rng):
    return (rng.randrange(1 << 32), rng.randrange(1 << 32),
            rng.randrange(1 << 32), rng.randrange(1 << 32))


class Rig:
    """One emulator. The stub calls nothing, so there is nothing to hook."""

    def __init__(self, exe):
        self.machine = emu.Emu(str(exe))


def verify(rig, case):
    """One real call against the model: every register stands, ESP lands on
    the base and the data window is untouched."""
    machine = rig.machine
    eax_in, ecx_in, edx_in, ebx_in = case
    before = machine.read(WINDOW_BASE, WINDOW_SIZE)
    answer = machine.call(FUNC, ecx=ecx_in, edx=edx_in,
                          regs={"eax": eax_in, "ebx": ebx_in}, limit=CALL_LIMIT)

    if answer & M32 != eax_in & M32:
        raise CaseFailure(f"EAX came back {answer & M32:#x}, want it to stand at "
                          f"{eax_in & M32:#x}")
    for register, carried in ((UC_X86_REG_ECX, ecx_in), (UC_X86_REG_EDX, edx_in),
                              (UC_X86_REG_EBX, ebx_in)):
        got = machine.mu.reg_read(register) & M32
        if got != carried & M32:
            raise CaseFailure(f"a register came back {got:#x}, want it to stand at "
                              f"{carried & M32:#x}")
    for register in (UC_X86_REG_ESI, UC_X86_REG_EDI):
        if machine.mu.reg_read(register) != 0:
            raise CaseFailure(f"the cleared {register:#x} came back "
                              f"{machine.mu.reg_read(register):#x}")
    if machine.mu.reg_read(UC_X86_REG_ESP) != BASE:
        raise CaseFailure(f"ESP came back {machine.mu.reg_read(UC_X86_REG_ESP):#x}, "
                          f"want {BASE:#x}")
    if machine.read(WINDOW_BASE, WINDOW_SIZE) != before:
        raise CaseFailure("the data window changed under the call")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"the run stopped at "
                          f"{machine.mu.reg_read(UC_X86_REG_EIP):#x}")


class PeCheck:
    """The pristine bytes of game.exe, so a mutation's original is re-checked
    against the file and never against a machine another mutant touched."""

    def __init__(self, exe):
        import pefile
        pe = pefile.PE(str(exe), fast_load=True)
        self.base = pe.OPTIONAL_HEADER.ImageBase
        self.pe = pe

    def check(self, address, original):
        got = self.pe.get_data(address - self.base, 1)
        if bytes(got) != bytes([original]):
            raise SystemExit(f"game.exe has {got.hex()} at {address:08x}, want "
                             f"{original:02x} — the mutation table is stale")


def run_case(exe, case, rig=None):
    """Call once and check against the model."""
    if rig is None:
        rig = Rig(exe)
    verify(rig, case)


# Register shapes a bare `RET` must carry through: a full one, zeros and an
# all-ones set. Each mutant diverges on any of these (fixed cases first so
# `--count 1` reaches each catch).
FIXED = [
    (0x1234_5678, 0x9ABC_DEF0, 0x0F0F_0F0F, 0xDEAD_BEEF),
    (0, 0, 0, 0),
    (M32, 1, 2, 3),
]


def probe(exe, address, broken, case):
    """One fresh emulator bent at a mutation's byte, run one case against the
    stock model. A mutant that faults has diverged too."""
    mrig = Rig(exe)
    mrig.machine.mu.mem_write(address, bytes([broken]))
    try:
        run_case(exe, case, rig=mrig)
        return False
    except (CaseFailure, RuntimeError):
        return True


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--seed", type=int, default=20261230)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if not exe.is_file():
        raise SystemExit(f"no {exe}")
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    pe_check = PeCheck(exe)
    rig = Rig(exe)

    made = 0
    for case in FIXED:
        try:
            run_case(exe, case, rig=rig)
        except CaseFailure as err:
            raise SystemExit(f"fixed case failed: {err}") from None
        made += 1
    rng = random.Random(args.seed)
    while made < args.count:
        case = make_case(rng)
        try:
            run_case(exe, case, rig=rig)
        except CaseFailure as err:
            raise SystemExit(f"random case failed (seed {args.seed}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} {NAME}")

    if args.mutation_check:
        for name, address, original, broken in MUTATIONS:
            pe_check.check(address, original)      # the table matches game.exe
            caught = False
            for case in FIXED:                     # fixed cases first, so --count 1
                if probe(exe, address, broken, case):   # reaches it
                    caught = True
                    break
            if not caught:       # no fixed case sees it; random probes must
                index = 0
                while not caught and index < 60:
                    if probe(exe, address, broken,
                             make_case(random.Random(args.seed + index))):
                        caught = True
                    index += 1
            if not caught:
                raise SystemExit(f"mutant {name} at {address:08x} survived every case")
            print(f"caught FUN_{FUNC:08x}.{name}")
        print("mutants ok")


if __name__ == "__main__":
    main()