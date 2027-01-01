# SPDX-License-Identifier: GPL-3.0-or-later
r"""client_hit_slot42_missile against game.exe (FUN_004d1820).

    cd tools/emu
    .venv/bin/python -u client_hit_slot42_missile.py \
        --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 004d1820

FUN_004d1820 (0x4d1820..0x4d1889, 0x6a bytes). collision.md's batch-26 client
hit callback, slot 42 of the hit table (0x72a5b0): ECX a unit. It:

    owner = FUN_004639d0(ECX)                      ; the unit's owner; a null unit is fatal there
    if !owner: return 1                            ; nothing is made
    block[0x5c] = {0}                              ; memset through FUN_00681ef0
    block+4  = owner
    block+8  = ECX                                 ; the hit missile itself
    block+0x10 = 0x177                             ; the id, an immediate
    block+0x2c = FUN_0064a280(ECX)                 ; the skill, ret 4
    block+0x30 = FUN_0064a210(ECX)                 ; the level, ret 4
    made = FUN_004cd540(block)                     ; thiscall on the block, plain ret
    if made:
        x = FUN_0064a730(ECX)                      ; the hit missile's TargetX, ret 4
        FUN_0064a710(made, x)                      ; ret 8
    return 1                                       ; on both paths

The observables are the ordered call log — the fill's (destination, value,
size), the block words at the maker, the getter and setter arguments — and EAX,
which is 1 on every path. A case varies the owner answer (null or not) and the
maker's answer; each of the eight mutants diverges on one of the fixed cases
(the self-check below proves it) and is caught at the default count and at
`--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

FUNC = 0x4D1820
NAME = "client_hit_slot42_missile"
OWNER = 0x4639D0                         # (ECX the unit; a null one is fatal there); plain ret
FILL = 0x681EF0                          # (destination, value, size); nstack 0, caller cleans
MAKE_MISSILE = 0x4CD540                  # thiscall ECX the block; plain ret
SKILL = 0x64A280                         # (ECX); ret 4
LEVEL = 0x64A210                         # (ECX); ret 4
TARGET_X = 0x64A730                      # (the hit missile); ret 4
SET_TARGET = 0x64A710                    # (made, x); ret 8
CALL_LIMIT = 200_000

BASE = emu.STACK + emu.STACK_SIZE - 0x1000   # machine.call's stack base
M32 = 0xFFFF_FFFF
BLOCK_SIZE = 0x5C
# The frame is deterministic: the entry ESP is BASE-4, EBP lands at BASE-8 and
# the block is [ebp-0x5c].
BLOCK = BASE - 0x64
MAKER_PLANT = 0xBEEF_0001                # what the maker answers besides the block snapshot

# (name, address, original byte, broken byte) — every original is checked
# against game.exe's bytes with pefile before it is applied to a fresh
# emulator; the addresses were read from that file, not from memory.
MUTATIONS = [
    ("owner_null_check_inverted", 0x4D1833, 0x74, 0x75),   # jne instead of je on the owner
    ("fill_size_wrong", 0x4D1836, 0x5C, 0x58),             # fills 0x58 bytes
    ("fill_value_wrong", 0x4D183B, 0x00, 0x01),            # fills with 1
    ("block_owner_from_missile", 0x4D1847, 0x7D, 0x75),    # block+4 takes the unit, not the owner
    ("block_missile_from_owner", 0x4D184A, 0x75, 0x7D),    # block+8 takes the owner, not the unit
    ("id_high_byte", 0x4D1850, 0x01, 0x02),                # the id becomes 0x277
    ("skill_arg_is_owner", 0x4D1845, 0x56, 0x57),          # pushes EDI to the skill getter
    ("setter_gets_hit_missile", 0x4D1879, 0x57, 0x56),     # the setter is handed the hit missile, not the made one
]


class CaseFailure(Exception):
    """A run disagrees with the model."""


# A case is (owner, made, skill, level, x): what the owner getter and the maker
# answer, the skill, level and TargetX plants handed back by their getters.

def plan(case, unit):
    """(call log, EAX) for a case; every path ends at 1."""
    owner, made, skill, level, x = case
    log = [("owner",)]
    if not owner:
        return log, 1
    log.append(("fill", BLOCK, 0, BLOCK_SIZE))
    log.append(("skill", unit))
    log.append(("level", unit))
    log.append(("make", {"+4": owner & M32, "+8": unit & M32, "+0x10": 0x177,
                         "+0x2c": skill & M32, "+0x30": level & M32}))
    if made:
        log.append(("target_x", unit))
        log.append(("set", made & M32, x & M32))
    return log, 1


class Rig:
    """One emulator; the owner getter, the fill, the maker and the three
    missile-data helpers are recorders that answer with plants."""

    def __init__(self, exe):
        self.machine = emu.Emu(str(exe))
        machine = self.machine
        self.log = []
        self.case = None
        machine.hook(OWNER, self.on_owner, 0)
        machine.hook(FILL, self.on_fill, 0)
        machine.hook(SKILL, self.on_skill, 1)
        machine.hook(LEVEL, self.on_level, 1)
        machine.hook(MAKE_MISSILE, self.on_make, 0)
        machine.hook(TARGET_X, self.on_target_x, 1)
        machine.hook(SET_TARGET, self.on_set, 2)

    def on_owner(self, machine):
        self.log.append(("owner",))
        return self.case[0]

    def on_fill(self, machine):
        self.log.append(("fill", machine.arg(0) & M32,
                         machine.arg(1) & M32, machine.arg(2) & M32))
        return 0

    def on_skill(self, machine):
        self.log.append(("skill", machine.arg(0) & M32))
        return self.case[2] & M32

    def on_level(self, machine):
        self.log.append(("level", machine.arg(0) & M32))
        return self.case[3] & M32

    def on_make(self, machine):
        block = machine.mu.reg_read(UC_X86_REG_ECX) & M32
        snapshot = {"+4": machine.r32(block + 4), "+8": machine.r32(block + 8),
                    "+0x10": machine.r32(block + 0x10),
                    "+0x2c": machine.r32(block + 0x2C),
                    "+0x30": machine.r32(block + 0x30)}
        self.log.append(("make", snapshot))
        return self.case[1]

    def on_target_x(self, machine):
        self.log.append(("target_x", machine.arg(0) & M32))
        return self.case[4] & M32

    def on_set(self, machine):
        self.log.append(("set", machine.arg(0) & M32, machine.arg(1) & M32))
        return 0


def verify(rig, case):
    """One real call against the model. The unit is planted per run; nothing
    else is written here."""
    machine = rig.machine
    unit = machine.alloc(0x40)
    want_log, want_eax = plan(case, unit)
    rig.log = []
    rig.case = case
    answer = machine.call(FUNC, ecx=unit, limit=CALL_LIMIT)

    if rig.log != want_log:
        raise CaseFailure(f"call log:\n  got  {rig.log}\n  want {want_log}")
    if answer & M32 != want_eax & M32:
        raise CaseFailure(f"EAX came back {answer & M32:#x}, want {want_eax & M32:#x}")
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


def run_case(exe, case, rig=None):
    """Call once and check against the model."""
    if rig is None:
        rig = Rig(exe)
    verify(rig, case)


OWNER_PLANTS = (0x0068_0010, 0x007A_4321, 0x1234_5678)
MAKER_PLANTS = (MAKER_PLANT, 0)
SKILL_PLANTS = (0x0000_00B8, 0x0000_012C, 0xDEAD_BEEF)
LEVEL_PLANTS = (1, 4, 30)
X_PLANTS = (0x0000_0190, 0xFFFF_FF80, 0x0000_2710)


def make_case(rng):
    return (rng.choice(OWNER_PLANTS + (0,)),      # the owner getter's answer
            rng.choice(MAKER_PLANTS),             # the maker's answer
            rng.choice(SKILL_PLANTS),             # the skill plant
            rng.choice(LEVEL_PLANTS),             # the level plant
            rng.choice(X_PLANTS))                 # the TargetX plant


# The null owner and a null maker both stop early; the full path with every
# plant: each mutant diverges on one of these (fixed cases first so
# `--count 1` reaches each catch).
FIXED = [
    (0, MAKER_PLANT, SKILL_PLANTS[0], LEVEL_PLANTS[0], X_PLANTS[0]),   # no owner: nothing
    (OWNER_PLANTS[0], 0, SKILL_PLANTS[1], LEVEL_PLANTS[1], X_PLANTS[1]),   # the maker answers null
    (OWNER_PLANTS[1], MAKER_PLANT, SKILL_PLANTS[2], LEVEL_PLANTS[2], X_PLANTS[2]),   # the full path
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