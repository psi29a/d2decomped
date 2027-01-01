# SPDX-License-Identifier: GPL-3.0-or-later
r"""skill_cltst51_fenris_rage against game.exe (FUN_004F0DD0).

    cd tools/emu
    .venv/bin/python -u skill_cltst51_fenris_rage.py \
        --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 004f0dd0

FUN_004F0DD0 (0x4f0dd0..0x4f0e2d, 94 bytes; skill-functions.md's cltst 51,
fenris rage - the corpse-picking target test). Fastcall: ECX is a unit; one
stack word it never reads and RET 4. It:

    info := FUN_00620250(ECX the unit, pushed again)   ; ret 4; null -> 0
    t    := FUN_004648F0(ECX the unit)                 ; the target; null -> 0
    if !FUN_00645590(t): 0                             ; ret 4; the revivable test
    FUN_00644560(info, FUN_0045ADF0(t))                ; skill_set_18's x
    FUN_006445A0(info, FUN_0045AE20(t))                ; skill_set_1c's y
    FUN_006445E0(info, [t+4])                          ; skill_set_20, ret 8
    return 1

The observables are the ordered call log - what each hooked callee is handed
- and EAX: 0 on any of the three early exits, 1 after the three stores. The
run returns to the sentinel with ESP at its base.

Eight mutants - the null test of the skill info, of the target or of the
revivable answer each turned into its opposite, the first two stores taking
the target check taking the info instead of the unit, the first two stores
taking the target instead of the info, skill_set_20 reading [t+8] instead of
[t+4], and the success answer zeroed - each diverge on
one of the four fixed cases (the self-check below proves it) and are caught
at the default count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

FUNC = 0x4F0DD0
NAME = "skill_cltst51_fenris_rage"
GET_SKILL_INFO = 0x620250              # (ECX the unit, its copy on the stack); ret 4
TARGET_CHECK = 0x4648F0                # (ECX the unit)
REVIVABLE = 0x645590                   # (the target); ret 4
POS_X = 0x45ADF0                       # (ECX the target)
POS_Y = 0x45AE20                       # (ECX the target)
SET_18 = 0x644560                      # (info, x)
SET_1C = 0x6445A0                      # (info, y)
SET_20 = 0x6445E0                      # (info, [t+4]); ret 8
CALL_LIMIT = 4_000_000

BASE = emu.STACK + emu.STACK_SIZE - 0x1000   # machine.call's stack base

# (name, address, original byte, broken byte) — every original is checked
# against game.exe's bytes with pefile before it is applied to a fresh
# emulator; the addresses were read from that file, not from memory.
MUTATIONS = [
    ("info_null_test_inverted", 0x4F0DDE, 0x74, 0x75),     # jne instead of je
    ("target_null_test_inverted", 0x4F0DEB, 0x74, 0x75),   # jne instead of je
    ("revivable_test_inverted", 0x4F0DF5, 0x74, 0x75),     # falls through when it fails
    ("set_18_takes_target", 0x4F0DFF, 0x57, 0x56),         # pushes ESI (the target)
    ("set_1c_takes_target", 0x4F0E0D, 0x57, 0x56),         # pushes ESI (the target)
    ("set_20_slot_up_one", 0x4F0E15, 0x04, 0x08),          # reads [t+8]
    ("target_check_takes_info", 0x4F0DE1, 0xCE, 0xCF),     # ECX the info, not the unit
    ("success_answer_zeroed", 0x4F0E1F, 0x01, 0x00),       # returns 0 at the end
]


class CaseFailure(Exception):
    """A run disagrees with the model."""


M32 = 0xFFFFFFFF


def plan(case):
    """The ordered call log and EAX. A case is (unit, info, target, revivable,
    x, y, word_at_plus_4)."""
    unit = case[0]
    log = [("skill_info", unit, unit)]
    if case[1] == 0:
        return log, 0
    log.append(("target_check", unit))
    if case[2] == 0:
        return log, 0
    log.append(("revivable", case[2]))
    if case[3] == 0:
        return log, 0
    log += [("pos_x", case[2]), ("set_18", case[1], case[4]),
            ("pos_y", case[2]), ("set_1c", case[1], case[5]),
            ("set_20", case[1], case[6])]
    return log, 1


class Rig:
    """One emulator; the seven callees are recorders that answer with plants."""

    def __init__(self, exe):
        self.machine = emu.Emu(str(exe))
        machine = self.machine
        self.log = []
        self.plants = {}          # fn address -> planted answer
        machine.hook(GET_SKILL_INFO, self._skill_info, 1)
        machine.hook(TARGET_CHECK, self._target_check, 0)
        machine.hook(REVIVABLE, self._revivable, 1)
        machine.hook(POS_X, self._pos_x, 0)
        machine.hook(POS_Y, self._pos_y, 0)
        machine.hook(SET_18, self._set_18, 2)
        machine.hook(SET_1C, self._set_1c, 2)
        machine.hook(SET_20, self._set_20, 2)

    def _ecx(self, machine):
        return machine.mu.reg_read(UC_X86_REG_ECX) & M32

    def _skill_info(self, machine):
        self.log.append(("skill_info", self._ecx(machine), machine.arg(0)))
        return self.plants[GET_SKILL_INFO]

    def _target_check(self, machine):
        self.log.append(("target_check", self._ecx(machine)))
        return self.plants[TARGET_CHECK]

    def _revivable(self, machine):
        self.log.append(("revivable", machine.arg(0)))
        return self.plants[REVIVABLE]

    def _pos_x(self, machine):
        self.log.append(("pos_x", self._ecx(machine)))
        return self.plants[POS_X]

    def _pos_y(self, machine):
        self.log.append(("pos_y", self._ecx(machine)))
        return self.plants[POS_Y]

    def _set_18(self, machine):
        self.log.append(("set_18", machine.arg(0), machine.arg(1)))
        return 0

    def _set_1c(self, machine):
        self.log.append(("set_1c", machine.arg(0), machine.arg(1)))
        return 0

    def _set_20(self, machine):
        self.log.append(("set_20", machine.arg(0), machine.arg(1)))
        return 0


def verify(rig, case):
    """One real call against the model. The target's words (+4 and +8) are
    planted from the case; nothing else is written before the call."""
    machine = rig.machine
    want_log, want_eax = plan(case)
    rig.log.clear()
    rig.plants = {GET_SKILL_INFO: case[1], TARGET_CHECK: case[2], REVIVABLE: case[3],
                  POS_X: case[4], POS_Y: case[5]}
    target = machine.alloc(0x20)
    machine.w32(target + 4, case[6])
    machine.w32(target + 8, (case[6] ^ 0x5A5A_5A5A) & M32)
    if case[2]:
        rig.plants[TARGET_CHECK] = target      # the real code reads [t+4]
    want_log, want_eax = plan((case[0], case[1], target if case[2] else 0,
                               case[3], case[4], case[5], case[6]))
    machine.call(FUNC, 0x5A5A, ecx=case[0], limit=CALL_LIMIT)
    if rig.log != want_log:
        raise CaseFailure(f"call log:\n  got  {rig.log}\n  want {want_log}")
    eax = machine.mu.reg_read(UC_X86_REG_EAX) & M32
    if eax != want_eax:
        raise CaseFailure(f"EAX came back {eax:#x}, want {want_eax}")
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


def make_case(rng):
    """One case whose values differ from each other; any of the three tests
    may fail."""
    return (rng.getrandbits(32) | 1,                            # the unit
            rng.choice((0, rng.getrandbits(32) | 1)),           # the skill info
            rng.choice((0, rng.getrandbits(32) | 1)),           # the target
            rng.choice((0, 1)),                                 # revivable
            rng.getrandbits(32), rng.getrandbits(32),           # x and y
            rng.getrandbits(32))                                # the word at +4


# One success and the three early exits: each mutant diverges on one of them
# (fixed cases first so `--count 1` reaches each catch).
FIXED = [
    (0x1111_1111, 0x2222_2222, 0x3333_3333, 1, 0x4444_4444, 0x5555_5555, 0x6666_6666),
    (0x7777_7777, 0, 0x8888_8888, 1, 0x9999_9999, 0xAAAA_AAAA, 0xBBBB_BBBB),
    (0xCCCC_CCCC, 0xDDDD_DDDD, 0, 1, 0xEEEE_EEEE, 0xFFFF_FFFF, 0x1234_5678),
    (0x2468_ACE0, 0x1357_BDF1, 0x0BADC0DE, 0, 0x0F0F_0F0F, 0xF0F0_F0F0, 0xDEAD_BEEF),
]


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

    made = 0
    for case in FIXED:
        try:
            verify(rig, case)
        except CaseFailure as err:
            raise SystemExit(f"fixed case failed: {err}") from None
        made += 1
    rng = random.Random(args.seed)
    while made < args.count:
        case = make_case(rng)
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