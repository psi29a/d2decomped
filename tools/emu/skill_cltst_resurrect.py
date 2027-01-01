# SPDX-License-Identifier: GPL-3.0-or-later
r"""skill_cltst_resurrect against game.exe (FUN_004E1740).

    cd tools/emu
    .venv/bin/python -u skill_cltst_resurrect.py \
        --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 004e1740

FUN_004E1740 (0x4e1740..0x4e1766, 39 bytes) is cltst 39 (Resurrect,
Resurrect2; skill-functions.md: "A target needed; +0xc8 bit 0x40000
cleared"). The unit arrives in ECX and one stack word goes unread (`ret 4`):

    ESI = the unit; ECX unchanged
    FUN_004648F0(ECX)             ; unit_target_checked (names.tsv), plain RET
    if it answers zero -> return that answer, nothing else runs
    otherwise with a non-zero unit: [unit+0xc8] &= 0xfffbffff  (bit 18 down)
    EAX = 1

The observables are the target check's argument, the 256-byte block around
the unit afterwards - only the dword at +0xc8 may change, and only its bit
18 - and the returned value with the frame: the run returns to the sentinel
with ESP at its base.

Six mutants - the branch sense swapped, the null-unit test inverted so a
real unit skips the clear, the bits cleared at +0xcc instead of +0xc8, the
mask also clearing bit 0, the unit taken from EDX and the answer set to two
- each diverges on a fixed case (the self-check below proves it) and are
caught at the default count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_ECX,
                               UC_X86_REG_EIP, UC_X86_REG_ESP)

import emu


GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

FUNC = 0x4E1740
NAME = "skill_cltst_resurrect"
TARGET_F = 0x4648F0                # unit_target_checked; ECX the unit, plain RET
UNIT_BYTES = 256                   # the block seeded around the unit
FLAGS_AT = 0xC8                    # the dword whose bit 18 is cleared
MASK = 0xFFFBFFFF                  # ~0x40000 as game.exe ANDs it

BASE = emu.STACK + emu.STACK_SIZE - 0x1000   # machine.call's stack base

# (name, address, original byte, broken byte) — every original is checked
# against game.exe's bytes with pefile before it is applied to a fresh
# emulator; the addresses were read from that file, not from memory.
MUTATIONS = [
    ("branch_sense_swapped", 0x4E174A, 0x75, 0x74),          # je replaces jne
    ("clear_skipped_for_real_unit", 0x4E1752, 0x74, 0x75),   # jne inverts the null test
    ("cleared_at_wrong_offset", 0x4E1756, 0xC8, 0xCC),       # and [esi+0xcc]
    ("mask_also_clears_low_bit", 0x4E175A, 0xFF, 0xFE),      # mask 0xfffbfffe
    ("unit_taken_from_edx", 0x4E1742, 0xF1, 0xD6),           # mov esi, edx
    ("result_is_two", 0x4E175F, 0x01, 0x02),                 # mov eax, 2
]


class CaseFailure(Exception):
    """A run disagrees with the model."""


def plan(case, unit):
    """The target check's argument, the block afterwards and the answer."""
    if not case["target_answer"]:
        return {"log": [("target", unit)], "eax": 0, "cleared": False}
    return {"log": [("target", unit)], "eax": 1, "cleared": unit != 0}


class Rig:
    """One emulator; the target check is a recorder that keeps registers."""

    def __init__(self, exe):
        self.machine = emu.Emu(str(exe))
        machine = self.machine
        self.log = []
        self.target_answer = 0
        machine.hook(TARGET_F, self._target, 0)

    def _target(self, machine):
        unit = machine.mu.reg_read(UC_X86_REG_ECX)   # the unit comes in ECX
        self.log.append(("target", unit))
        return self.target_answer


def verify(rig, case):
    """One real call against the model."""
    machine = rig.machine
    seed = case["flags"]
    block = machine.alloc(UNIT_BYTES)
    machine.mu.mem_write(block, b"\xA5" * UNIT_BYTES)
    machine.mu.mem_write(block + FLAGS_AT, seed.to_bytes(4, "little"))
    rig.log.clear()
    rig.target_answer = case["target_answer"]
    unit = 0 if case["unit"] is None else block
    want = plan(case, unit)
    machine.call(FUNC, 0x5A5A0000 + (case["unit_idx"] & 0xffff), ecx=unit)
    if rig.log != want["log"]:
        raise CaseFailure(f"call log:\n  got  {rig.log}\n  want {want['log']}")
    eax = machine.mu.reg_read(UC_X86_REG_EAX)
    if eax != want["eax"]:
        raise CaseFailure(f"EAX came back {eax:#x}, want {want['eax']:#x}")
    got = bytes(machine.read(block, UNIT_BYTES))
    after = seed & MASK if want["cleared"] else seed
    expect = (b"\xA5" * FLAGS_AT + after.to_bytes(4, "little")
              + b"\xA5" * (UNIT_BYTES - FLAGS_AT - 4))
    if got != expect:
        raise CaseFailure(f"the block changed beyond the cleared bit 18 of +{FLAGS_AT:#x}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"the run stopped at "
                          f"{machine.mu.reg_read(UC_X86_REG_EIP):#x}")
    if machine.mu.reg_read(UC_X86_REG_ESP) != BASE:
        raise CaseFailure(f"ESP came back {machine.mu.reg_read(UC_X86_REG_ESP):#x}, "
                          f"want {BASE:#x}")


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


# A target check that passes with bit 18 set (the clear runs), one that
# fails (its answer returned as-is, block untouched), a passing check on a
# null unit (no clear possible, still 1), and flags whose low bit exposes
# an over-wide mask - together every mutant diverges on one of these
# (fixed cases first so `--count 1` reaches each catch).
FIXED = [
    ("target_checked", {"unit_idx": 1, "unit": True, "target_answer": 1,
                        "flags": 0x0007FFFF}),
    ("no_target", {"unit_idx": 2, "unit": True, "target_answer": 0,
                   "flags": 0x00040000}),
    ("null_unit_passes", {"unit_idx": 3, "unit": None, "target_answer": 9,
                          "flags": 0x00040000}),
]


def random_case(rng):
    """Any flags; a unit or none, any target answer."""
    return {"unit_idx": rng.getrandbits(32),
            "unit": rng.choice((True, None)),
            "target_answer": rng.choice((0, 0, rng.getrandbits(32))),
            "flags": rng.getrandbits(32)}


def probe(exe, address, broken, case):
    """One fresh emulator bent at a mutation's byte, run one case against the
    stock model. A mutant that faults has diverged too."""
    mrig = Rig(exe)
    mrig.machine.mu.mem_write(address, bytes([broken]))
    try:
        verify(mrig, case)
        return False
    except (CaseFailure, RuntimeError):
        return True


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--seed", type=int, default=20261229)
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

    for name, case in FIXED:
        try:
            verify(rig, case)
        except CaseFailure as err:
            raise SystemExit(f"fixed case {name} failed: {err}") from None
    made = len(FIXED)
    rng = random.Random(args.seed)
    while made < args.count:
        case = random_case(rng)
        try:
            verify(rig, case)
        except CaseFailure as err:
            raise SystemExit(f"random case failed (seed {args.seed}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} {NAME}")

    if args.mutation_check:
        for name, address, original, broken in MUTATIONS:
            pe_check.check(address, original)      # the table matches game.exe
            caught = False
            for entry in FIXED:                    # fixed cases first, so --count 1
                if probe(exe, address, broken, entry[1]):   # reaches it
                    caught = True
                    break
            if not caught:       # no fixed case sees it; random probes must
                index = 0
                while not caught and index < 60:
                    if probe(exe, address, broken,
                             random_case(random.Random(args.seed + index))):
                        caught = True
                    index += 1
            if not caught:
                raise SystemExit(f"mutant {name} at {address:08x} survived every case")
            print(f"caught FUN_{FUNC:08x}.{name}")
        print("mutants ok")


if __name__ == "__main__":
    main()