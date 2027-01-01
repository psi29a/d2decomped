# SPDX-License-Identifier: GPL-3.0-or-later
r"""clt_active_88_follow_owner against game.exe (FUN_004f0ef0).

    cd tools/emu
    .venv/bin/python -u clt_active_88_follow_owner.py \
        --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 004f0ef0

FUN_004f0ef0 (0x4f0ef0..0x4f0f10, 32 bytes) is States.txt's cltactivefunc 88
(skill-functions.md lists it among the cltactivefuncs; frontier-ring.md names
it as one of path_follow_unit's callers). Thiscall with ECX a unit and one
stack word the function never reads (`RET 4`):

    owner = FUN_004639d0(unit)     ; the unit's owner accessor
    null  : returns the owner's answer (0), the unit untouched
    found : FUN_006505e0(unit, owner) — path_follow_unit, RET 8 — and then
            answers 1 whatever it replied

The oracle hooks both callees as recorders that leave every register as they
found it, so the two stack words path_follow_unit receives are pinned by the
log. The observables are the call log (with the unit ECX the owner accessor
takes), the final EAX and the frame: the run must return to the sentinel with
ESP back at its base. Checks game.exe only; neither callee's body runs here.

Six mutants - the null check inverted, the unit saved to EDI so the wrong
register is pushed, the first stack word taken from EDX instead of ESI, the
post-follow answer becoming 0 and each of the two `RET 4`s popping eight -
each diverge on a fixed case (the self-check below proves it) and are caught
at the default count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu


MASK = 0xFFFFFFFF
GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

FUNC = 0x4F0EF0
NAME = "clt_active_88_follow_owner"
OWNER_OF_F = 0x4639D0               # unit's owner accessor (thiscall, plain RET)
PATH_FOLLOW_F = 0x6505E0            # path_follow_unit(unit, owner), RET 8

BASE = emu.STACK + emu.STACK_SIZE - 0x1000   # machine.call's stack base

# (name, address, original byte, broken byte) — every original is checked
# against game.exe's bytes with pefile before it is applied to a fresh
# emulator; the addresses were read from that file, not from memory.
MUTATIONS = [
    ("owner_null_check_inverted", 0x4F0EFA, 0x75, 0x74),   # a null owner still follows
    ("esi_save_to_edi", 0x4F0EF2, 0xF1, 0xF9),             # MOV ESI,ECX becomes MOV EDI,ECX
    ("unit_arg_from_edx", 0x4F0F01, 0x56, 0x52),           # the unit word pushed is EDX
    ("follow_returns_zero", 0x4F0F08, 0x01, 0x00),         # the post-follow answer becomes 0
    ("early_ret_pops_eight", 0x4F0EFE, 0x04, 0x08),        # the null exit pops one word too many
    ("late_ret_pops_eight", 0x4F0F0E, 0x04, 0x08),         # the follow exit pops one word too many
]


def _u32(value):
    return value & MASK


class CaseFailure(Exception):
    """A run disagrees with the model."""


def plan(cfg):
    """The call log and the final EAX: the null gate and the follow branch."""
    log = [("owner_of", cfg["unit"])]
    if cfg["owner"] == 0:
        return {"log": log, "eax": 0}
    log.append(("path_follow", cfg["unit"], cfg["owner"]))
    return {"log": log, "eax": 1}


class Rig:
    """One emulator; both callees are recorders that leave registers in place."""

    def __init__(self, exe):
        self.machine = emu.Emu(str(exe))
        machine = self.machine
        self.log = []
        self.cfg = None
        machine.hook(OWNER_OF_F, self._owner_of, 0)
        machine.hook(PATH_FOLLOW_F, self._path_follow, 2)

    def _owner_of(self, machine):
        self.log.append(("owner_of", _u32(machine.mu.reg_read(UC_X86_REG_ECX))))
        return self.cfg["owner"]

    def _path_follow(self, machine):
        self.log.append(("path_follow", _u32(machine.arg(0)), _u32(machine.arg(1))))
        return 0x77


def verify(rig, case):
    """One real call against the model."""
    cfg = {"unit": 0x123400, "word": 0, **case}
    rig.cfg = cfg
    rig.log.clear()
    machine = rig.machine
    eax = machine.call(FUNC, cfg["word"], ecx=cfg["unit"])
    want = plan(cfg)
    if rig.log != want["log"]:
        raise CaseFailure(f"call log:\n  got  {rig.log}\n  want {want['log']}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"the run stopped at "
                          f"{machine.mu.reg_read(UC_X86_REG_EIP):#x}")
    if machine.mu.reg_read(UC_X86_REG_ESP) != BASE:
        raise CaseFailure(f"ESP came back {machine.mu.reg_read(UC_X86_REG_ESP):#x}, "
                          f"want {BASE:#x}")
    if _u32(eax) != want["eax"]:
        raise CaseFailure(f"eax: got {_u32(eax):#x} want {want['eax']:#x}")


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


# The null owner's early exit and the follow branch, plus a run whose stack
# word differs (the function never reads it) - together every mutant diverges
# on one of these (fixed cases first so `--count 1` reaches each catch).
FIXED = [
    ("owner_null", {"owner": 0}),
    ("follows_owner", {"owner": 0x515051}),
    ("stack_word_ignored", {"owner": 0x626364, "word": 0xDEADBEEF}),
]


def random_case(rng):
    """The owner present or not at any value, and a stack word of any shape."""
    return {"owner": rng.choice([0, 0, rng.randrange(1, 1 << 32)]),
            "word": rng.choice([0, rng.randrange(1 << 32)])}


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