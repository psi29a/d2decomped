# SPDX-License-Identifier: GPL-3.0-or-later
r"""baal_corpse_explode_unit against game.exe (FUN_005D2E50).

    cd tools/emu
    .venv/bin/python -u baal_corpse_explode_unit.py \
        --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 005d2e50

FUN_005D2E50 (0x5d2e50..0x5d2e7a, 43 bytes) is the per-corpse callback of
srvdo 141, Baal Corpse Explode (skill 285; quests-act5.md "Baal Corpse
Explode", bugs.md #27). The area search FUN_0056DCC0 is handed it by its
caller FUN_005D2E80, which stores the pointer at [EBP-4] (0x5d2f1f) before
the search call; the search invokes it per corpse with ECX and EDX plus
three stack words:

    EAX = the word at +8; the caller's EDX saved in ESI, its ECX in EDI
    FUN_00620C10(ECX, EDX; pushes the +8 word, then EDX)  ; target/owner set
    FUN_005C50B0(EDI, ESI; pushes the +0xc word, then 0x11d = 285)
        a tail jump to FUN_005C4DF0 (Corpse Explosion's do, which returns
        by RET 8 here; necro-amazon-verified.md)
    the second callee's answer passes back untouched

The observables are the two call records - the registers and the two pushed
stack words at each stub - and the returned value with the frame: the run
returns to the sentinel with ESP at its base.

Six mutants - either argument word read from the wrong frame slot, the line
number one low, each second-call register source taken from the other saved
register, and the epilogue cleaning two words instead of three - each
diverges on a fixed case (the self-check below proves it) and are caught at
the default count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EIP, UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

FUNC = 0x5D2E50
NAME = "baal_corpse_explode_unit"
SET_TARGET_OWNER = 0x620C10          # the target/owner setter; both args in
CORPSE_EXPLOSION = 0x5C50B0          # Corpse Explosion's entry (tail jump)
SKILL_LINE = 0x11D                   # skill 285 passed as the do's line

BASE = emu.STACK + emu.STACK_SIZE - 0x1000   # machine.call's stack base

# (name, address, original byte, broken byte) — every original is checked
# against game.exe's bytes with pefile before it is applied to a fresh
# emulator; the addresses were read from that file, not from memory.
MUTATIONS = [
    ("first_word_from_plus_twelve", 0x5D2E55, 0x08, 0x0C),        # +8 read at +0xc
    ("second_call_word_from_plus_eight", 0x5D2E65, 0x0C, 0x08),   # +0xc read at +8
    ("line_number_284", 0x5D2E68, 0x1D, 0x1C),                    # pushes 284
    ("second_call_edx_from_saved_ecx", 0x5D2E6D, 0xD6, 0xD7),     # EDX from EDI
    ("second_call_ecx_from_saved_edx", 0x5D2E6F, 0xCF, 0xC6),     # ECX from ESI
    ("ret_cleans_two_words", 0x5D2E79, 0x0C, 0x08),               # ESP ends low
]


class CaseFailure(Exception):
    """A run disagrees with the model."""


def plan(case):
    """The two call records: each callee gets its registers and pushed words."""
    ecx, edx = case["ecx"], case["edx"]
    first, second, _third = case["words"]
    return {"log": [("set_target_owner", ecx, edx, edx, first),
                    ("corpse_explode", ecx, edx, SKILL_LINE, second)]}


class Rig:
    """One emulator; both callees are recorders that answer with set values."""

    def __init__(self, exe):
        self.machine = emu.Emu(str(exe))
        machine = self.machine
        self.log = []
        self.set_answer = 0
        self.explode_answer = 0
        machine.hook(SET_TARGET_OWNER, self._set, 2)
        machine.hook(CORPSE_EXPLOSION, self._explode, 2)

    def _set(self, machine):
        self.log.append(("set_target_owner", machine.mu.reg_read(UC_X86_REG_ECX),
                         machine.mu.reg_read(UC_X86_REG_EDX), machine.arg(0), machine.arg(1)))
        return self.set_answer

    def _explode(self, machine):
        self.log.append(("corpse_explode", machine.mu.reg_read(UC_X86_REG_ECX),
                         machine.mu.reg_read(UC_X86_REG_EDX), machine.arg(0), machine.arg(1)))
        return self.explode_answer


def verify(rig, case):
    """One real call against the model."""
    machine = rig.machine
    first, second, third = case["words"]
    want = plan(case)
    rig.log.clear()
    rig.set_answer = case["set_answer"]
    rig.explode_answer = case["explode_answer"]
    machine.call(FUNC, first, second, third, ecx=case["ecx"], edx=case["edx"])
    if rig.log != want["log"]:
        raise CaseFailure(f"call log:\n  got  {rig.log}\n  want {want['log']}")
    eax = machine.mu.reg_read(UC_X86_REG_EAX)
    if eax != case["explode_answer"]:
        raise CaseFailure(f"EAX came back {eax:#x}, want the second callee's answer "
                          f"{case['explode_answer']:#x}")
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


# Every register and word distinct (any wrong-slot read shows), one with small
# values, and one high-valued case - together every mutant diverges on one of
# these (fixed cases first so `--count 1` reaches each catch).
FIXED = [
    ("all_distinct", {"ecx": 0x11111111, "edx": 0x22222222,
                      "words": (0x33333333, 0x44444444, 0x55555555),
                      "set_answer": 0xAAAAAAAA, "explode_answer": 0x77777777}),
    ("small_values", {"ecx": 2, "edx": 1, "words": (3, 4, 5),
                      "set_answer": 9, "explode_answer": 8}),
    ("high_words", {"ecx": 0xDEADBEEF, "edx": 0xCAFEBABE,
                    "words": (0xFEEDFACE, 0x12345678, 0x9ABCDEF0),
                    "set_answer": 0x5A5A5A5A, "explode_answer": 0xA5A5A5A5}),
]


def random_case(rng):
    """Any registers, words and answers."""
    return {"ecx": rng.getrandbits(32), "edx": rng.getrandbits(32),
            "words": tuple(rng.getrandbits(32) for _ in range(3)),
            "set_answer": rng.getrandbits(32), "explode_answer": rng.getrandbits(32)}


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