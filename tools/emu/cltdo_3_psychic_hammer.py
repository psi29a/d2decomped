# SPDX-License-Identifier: GPL-3.0-or-later
r"""cltdo_3_psychic_hammer against game.exe (FUN_004F2060).

    cd tools/emu
    .venv/bin/python -u cltdo_3_psychic_hammer.py \
        --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 004f2060

FUN_004F2060 (0x4f2060..0x4f20be, 95 bytes; skill-functions.md's cltdo 3,
Psychic Hammer). Fastcall: ECX is a unit; one stack word it never reads and
RET 4. It:

    t := FUN_004648F0(ECX the unit)                 ; the target; null -> 0
    if FUN_0061AB00(FUN_00620BB0(the unit)): 0      ; both ret 4, the room in town
    if FUN_0061AB00(FUN_00620BB0(t)): 0             ; -> 0
    if [t] > 1 (unsigned): 0                        ; the target's type word
    if !FUN_00465C60(ECX the unit, EDX t): 0        ; plain RET, the range test
    if the unit is non-null: [unit+0xc4] |= 0x40
    return 1

The observables are the ordered call log - what each hooked callee is handed
- the word at unit+0xc4 after the call and EAX. The run returns to the
sentinel with ESP at its base.

Eight mutants - the null test of the target inverted, the two town tests
inverted, the type bound raised to 2, the range result inverted, the guard on
the unit inverted, the bit set widened to 0x41 and the answer zeroed - each
diverge on one of the seven fixed cases (the self-check below proves it) and
are caught at the default count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

FUNC = 0x4F2060
NAME = "cltdo_3_psychic_hammer"
TARGET_CHECK = 0x4648F0                # (ECX the unit); plain RET
ROOM_OF = 0x620BB0                     # (the subject on the stack); ret 4
IS_TOWN = 0x61AB00                     # (the room on the stack); ret 4
IN_RANGE = 0x465C60                    # (ECX the unit, EDX the target); plain RET
MODE_BIT = 0x40                        # the bit set at unit+0xc4
CALL_LIMIT = 4_000_000

BASE = emu.STACK + emu.STACK_SIZE - 0x1000   # machine.call's stack base

# (name, address, original byte, broken byte) — every original is checked
# against game.exe's bytes with pefile before it is applied to a fresh
# emulator; the addresses were read from that file, not from memory.
MUTATIONS = [
    ("target_null_test_inverted", 0x4F206D, 0x74, 0x75),     # jne instead of je
    ("unit_town_test_inverted", 0x4F207D, 0x75, 0x74),       # je skips the failure
    ("target_town_test_inverted", 0x4F208D, 0x75, 0x74),     # je skips the failure
    ("type_bound_raised", 0x4F2093, 0x01, 0x02),             # a type of 2 passes
    ("range_result_inverted", 0x4F20A1, 0x75, 0x74),         # je skips the failure
    ("unit_guard_inverted", 0x4F20AC, 0x74, 0x75),           # the or runs for a real unit
    ("bit_or_widened", 0x4F20B4, 0x40, 0x41),                # sets 0xc4 |= 0x41
    ("answer_zeroed", 0x4F20B7, 0x01, 0x00),                 # returns 0 at the end
]


class CaseFailure(Exception):
    """A run disagrees with the model."""


M32 = 0xFFFFFFFF

# A case is (unit record contents handled outside, target_type, town_of_unit,
# town_of_target, in_range). The unit and target records are allocated per
# run; the mode word starts at a plant apart from 0x40.
MODE_PLANT = 0x1234_5600


def plan(case):
    """The ordered call log and EAX. (target_type, town_u, town_t, in_range);
    a null target is case[1] == -1."""
    _type, town_u, town_t, in_range = case
    log = [("target_check",)]
    if case[0] == -1:
        return log, 0
    log += [("room_of", "unit"), ("is_town", town_u)]
    if town_u:
        return log, 0
    log += [("room_of", "target"), ("is_town", town_t)]
    if town_t:
        return log, 0
    if _type > 1:
        return log, 0
    log.append(("in_range",))
    if not in_range:
        return log, 0
    return log, 1


class Rig:
    """One emulator; the four callees are recorders that answer with plants."""

    def __init__(self, exe):
        self.machine = emu.Emu(str(exe))
        machine = self.machine
        self.log = []
        self.answers = {"target": 0, "town_u": 0, "town_t": 0, "range": 0}
        self.town_calls = 0
        self.target = 0
        self.unit_record = 0
        self.room_plants = {"unit": 0xBEEF_0001, "target": 0xCAFE_0002}
        machine.hook(TARGET_CHECK, self._target_check, 0)
        machine.hook(ROOM_OF, self._room_of, 1)
        machine.hook(IS_TOWN, self._is_town, 1)
        machine.hook(IN_RANGE, self._in_range, 0)

    def _ecx(self, machine):
        return machine.mu.reg_read(UC_X86_REG_ECX) & M32

    def _edx(self, machine):
        return machine.mu.reg_read(UC_X86_REG_EDX) & M32

    def _target_check(self, machine):
        self.log.append(("target_check",))
        return self.answers["target"]

    def _room_of(self, machine):
        who = "unit" if machine.arg(0) != self.target else "target"
        self.log.append(("room_of", who))
        return self.room_plants[who]

    def _is_town(self, machine):
        answer = self.answers["town_u"] if self.town_calls == 0 else self.answers["town_t"]
        self.town_calls += 1
        self.log.append(("is_town", answer))
        return answer

    def _in_range(self, machine):
        if self._ecx(machine) != self.unit_record or self._edx(machine) != self.target:
            self.log.append(("in_range", self._ecx(machine), self._edx(machine)))
        else:
            self.log.append(("in_range",))
        return self.answers["range"]


def verify(rig, case, unit, target):
    """One real call against the model. The unit's mode word and the target's
    type word are planted by run_case; nothing else is written here."""
    machine = rig.machine
    want_log, want_eax = plan(case)
    rig.log.clear()
    rig.town_calls = 0
    rig.answers = {"target": target if case[0] != -1 else 0,
                   "town_u": case[1], "town_t": case[2], "range": case[3]}
    rig.target = target
    rig.unit_record = unit
    machine.call(FUNC, 0x5A5A, ecx=unit, limit=CALL_LIMIT)
    if rig.log != want_log:
        raise CaseFailure(f"call log:\n  got  {rig.log}\n  want {want_log}")
    eax = machine.mu.reg_read(UC_X86_REG_EAX) & M32
    if eax != want_eax:
        raise CaseFailure(f"EAX came back {eax:#x}, want {want_eax}")
    if unit:
        want_mode = (MODE_PLANT | MODE_BIT) if want_eax else MODE_PLANT
        got_mode = machine.r32(unit + 0xC4)
        if got_mode != want_mode & M32:
            raise CaseFailure(f"the word at +0xc4 came back {got_mode:#x}, "
                              f"want {want_mode:#x}")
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
    """Plant the records for one case, call once, and check against the model.
    A case is (target_type or -1 for null, town_u, town_t, in_range, zero_unit)."""
    if rig is None:
        rig = Rig(exe)
    machine = rig.machine
    unit = 0 if case[4] else machine.alloc(0x200)
    target = 0 if case[0] == -1 else machine.alloc(0x100)
    if unit:
        machine.w32(unit + 0xC4, MODE_PLANT)
    if target:
        machine.w32(target, case[0])
    verify(rig, case[:4], unit, target)


def make_case(rng):
    return (rng.choice((-1, 0, 1, 2, 3)),          # the type word (-1: null target)
            rng.choice((0, 1)),                    # the unit's room in town
            rng.choice((0, 1)),                    # the target's room in town
            rng.choice((0, 1)),                    # the range test's answer
            rng.choice((0, 0, 1)))                 # a null unit


# The success path plus each failure and the null unit: each mutant diverges
# on one of them (fixed cases first so `--count 1` reaches each catch).
FIXED = [
    (0, 0, 0, 1, 0),        # the whole test passes, the bit is set
    (-1, 0, 0, 1, 0),       # no target
    (1, 1, 0, 1, 0),        # the unit's room is in town
    (1, 0, 1, 1, 0),        # the target's room is in town
    (2, 0, 0, 1, 0),        # a type of 2 fails the bound
    (1, 0, 0, 0, 0),        # out of range
    (0, 0, 0, 1, 1),        # a null unit: the success skips the or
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