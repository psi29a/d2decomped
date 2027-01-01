# SPDX-License-Identifier: GPL-3.0-or-later
r"""quest_a1_cain_event6_rewind against game.exe (FUN_00592E60).

    cd tools/emu
    .venv/bin/python -u quest_a1_cain_event6_rewind.py \
        --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 00592e60

FUN_00592E60 (0x592e60..0x592e8c, 45 bytes) is the event 6 callback of
the Search for Cain quest record (slot +0xb8; quests-act1.md's init table,
stubs.md:306 - the slot's wrapper never fires in 1.14d). Fastcall ECX the
quest record, no stack words, plain RET:

    data = [ECX+0x18]
    when byte [data+0x4f] is not 1 and byte [ECX+0xc] <= 5:
        FUN_00544350(ECX record, EDX 3; pushes the a1q4.cpp file name at
            0x6e1c48 and the line 0x501 = 1281)   ; quest state setter: it
            writes [record+0xc] := EDX and logs (RET 8 on this path -> nstack 2)
        FUN_00592BD0(ECX record)                  ; the rewind pass, no words
            pushed at this site -> nstack 0; in the hooked run its EDX is
            what the first stub left (3), the real callee may clobber it
    otherwise it returns having loaded EAX with the data pointer: the
    `mov eax, [esi+0x18]` runs before either branch

The observables are the two call records - registers and pushed words at
each stub, the file name read back as a string - and the frame: the run
returns to the sentinel with ESP at its base.

Seven mutants - the guard byte read at +0x47 instead of +0x4f, compared
against 0, its branch inverted; the state bound one low with its branch
flipped; the state value set to 4 and the assert line to 1280 - each
diverges on a fixed case (the self-check below proves it) and are caught at
the default count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

FUNC = 0x592E60
NAME = "quest_a1_cain_event6_rewind"
SET_STATE = 0x544350                 # quest state setter; writes [record+0xc]
REWIND = 0x592BD0                    # the rewind pass (quests-act1.md:181)
STATE = 3                            # EDX at the call site
FILE_NAME = "d:\\diablo2\\Diablo2\\Source\\D2Game/Quests/a1q4.cpp"   # machine.cstr's answer
LINE = 0x501                         # 1281, pushed as the assert line

BASE = emu.STACK + emu.STACK_SIZE - 0x1000   # machine.call's stack base

# (name, address, original byte, broken byte) — every original is checked
# against game.exe's bytes with pefile before it is applied to a fresh
# emulator; the addresses were read from that file, not from memory.
MUTATIONS = [
    ("guard_byte_from_plus_47", 0x592E68, 0x4F, 0x47),            # data +0x47 read
    ("guard_compared_against_zero", 0x592E69, 0x01, 0x00),        # skips on 0
    ("guard_branch_inverted", 0x592E6A, 0x74, 0x75),              # jne instead of je
    ("state_bound_four", 0x592E6F, 0x05, 0x04),                   # state > 4 skips
    ("state_branch_inverted", 0x592E70, 0x77, 0x76),              # jbe instead of ja
    ("state_value_four", 0x592E7D, 0x03, 0x04),                   # EDX 4 not 3
    ("line_number_1280", 0x592E73, 0x01, 0x00),                   # pushes 0x500
]


class CaseFailure(Exception):
    """A run disagrees with the model."""


def runs(case):
    """The guard: data +0x4f not 1 and the state bound at or below 5."""
    return case["data_4f"] != 1 and case["state"] <= 5


def plan(case, record):
    """The call records when the guard passes; nothing else runs."""
    if not runs(case):
        return {"log": []}
    return {"log": [("set_state", record, STATE, FILE_NAME, LINE),
                    ("rewind", record, STATE)]}


class Rig:
    """One emulator; a made-up record and data block, both callees recording."""

    def __init__(self, exe):
        self.machine = emu.Emu(str(exe))
        machine = self.machine
        self.log = []
        self.record = machine.alloc(0x40)
        self.data = machine.alloc(0x80)
        self.set_answer = 0
        self.rewind_answer = 0
        machine.w32(self.record + 0x18, self.data)
        machine.hook(SET_STATE, self._set_state, 2)
        machine.hook(REWIND, self._rewind, 0)

    def _set_state(self, machine):
        self.log.append(("set_state", machine.mu.reg_read(UC_X86_REG_ECX),
                         machine.mu.reg_read(UC_X86_REG_EDX),
                         machine.cstr(machine.arg(0)), machine.arg(1)))
        return self.set_answer

    def _rewind(self, machine):
        self.log.append(("rewind", machine.mu.reg_read(UC_X86_REG_ECX),
                         machine.mu.reg_read(UC_X86_REG_EDX)))
        return self.rewind_answer


def verify(rig, case):
    """One real call against the model."""
    machine = rig.machine
    machine.mu.mem_write(rig.record + 0xc, bytes([case["state"]]))
    machine.mu.mem_write(rig.data + 0x47, bytes([case["data_47"]]))
    machine.mu.mem_write(rig.data + 0x4f, bytes([case["data_4f"]]))
    want = plan(case, rig.record)
    rig.log.clear()
    rig.set_answer = case["set_answer"]
    rig.rewind_answer = case["rewind_answer"]
    machine.call(FUNC, ecx=rig.record)
    if rig.log != want["log"]:
        raise CaseFailure(f"call log:\n  got  {rig.log}\n  want {want['log']}")
    eax = machine.mu.reg_read(UC_X86_REG_EAX)
    want_eax = case["rewind_answer"] if runs(case) else rig.data
    if eax != want_eax:
        raise CaseFailure(f"EAX came back {eax:#x}, want {want_eax:#x}")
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


# The guard passes with the data byte 0 and a low state, fails on each side of
# both bounds (the data byte at 1, the state at 6), and one case where the two
# data bytes disagree (+0x47 reads as the mutant's +0x47) - together every
# mutant diverges on one of these (fixed cases first so `--count 1` reaches
# each catch).
FIXED = [
    ("guard_passes", {"data_47": 1, "data_4f": 0, "state": 2,
                      "set_answer": 0x11111111, "rewind_answer": 0x22222222}),
    ("state_bound_passes", {"data_47": 0, "data_4f": 0, "state": 5,
                            "set_answer": 7, "rewind_answer": 9}),
    ("flagged_off", {"data_47": 0, "data_4f": 1, "state": 0,
                     "set_answer": 3, "rewind_answer": 5}),
    ("state_six_skips", {"data_47": 0, "data_4f": 0, "state": 6,
                         "set_answer": 1, "rewind_answer": 2}),
]


def random_case(rng):
    """Any data bytes, state around the bound and answers."""
    return {"data_47": rng.choice((0, 1, rng.randrange(256))),
            "data_4f": rng.choice((0, 1, rng.randrange(256))),
            "state": rng.choice((rng.randrange(8), rng.randrange(256))),
            "set_answer": rng.getrandbits(32), "rewind_answer": rng.getrandbits(32)}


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