# SPDX-License-Identifier: GPL-3.0-or-later
r"""missile_clt_do11_anim_end against game.exe (FUN_004d3d00).

    cd tools/emu
    .venv/bin/python -u missile_clt_do11_anim_end.py \
        --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 004d3d00

FUN_004D3D00 (0x4d3d00..0x4d3d21, 34 bytes) is slot 11 of the missile
client do table (`0x72a3c4`; collision.md's batch 26, and missiles.md hit 29:
Grim Ward's totem dies early through this). No stack arguments: ESI = ECX, the
unit, kept in a pushed register; the entry registers other than ECX are not
read. Its shape, with every callee hooked as a recorder that leaves every
register as it found it:

    FUN_006217C0(unit)          ; the end-of-frame-cycle test, on the stack (ret 4)
    if its answer is non-zero:
        FUN_00464810            ; unit_set_dead_flag, thiscall ECX reloaded from ESI
        tail jump FUN_00464930  ; unit_free_lightmap; its answer becomes the return
    else:
        tail jump FUN_004D30C0  ; the ordinary flight step (missiles.md)

The observables are the call log (which callees, with the end test's stack
argument and each callee's ECX), the final EAX (the lightmap free's answer on
the done path, the flight step's otherwise) and the frame: the run returns to
the sentinel with ESP at its base. Neither callee's body runs here.

Six mutants - EDI pushed as the end test's argument, the branch testing EAX
against ECX instead of against zero, the branch flipped, either ECX reload
dropped for a stale EDI, and the done path's jump landing past its POP - each
diverge on a fixed case (the self-check below proves it) and are caught at the
default count and at `--count 1`.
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

FUNC = 0x4D3D00
NAME = "missile_clt_do11_anim_end"
ANIM_END_F = 0x6217C0               # the end-of-frame-cycle test; one stack word, RET 4
DEAD_FLAG_F = 0x464810              # unit_set_dead_flag, thiscall, plain RET
FREE_LIGHTMAP_F = 0x464930          # unit_free_lightmap, thiscall, plain RET
FLIGHT_STEP_F = 0x4D30C0            # the ordinary flight step; frame cleans up, plain RET

BASE = emu.STACK + emu.STACK_SIZE - 0x1000   # machine.call's stack base

# (name, address, original byte, broken byte) — every original is checked
# against game.exe's bytes with pefile before it is applied to a fresh
# emulator; the addresses were read from that file, not from memory.
MUTATIONS = [
    ("end_test_gets_edi", 0x4D3D03, 0x56, 0x57),        # EDI pushed instead of the unit
    ("branch_tests_ecx", 0x4D3D0A, 0xC0, 0xC1),         # TEST EAX,ECX in place of TEST EAX,EAX
    ("branch_flipped", 0x4D3D0D, 0x74, 0x75),           # JZ becomes JNE: the paths swap
    ("done_path_ecx_stale", 0x4D3D15, 0xCE, 0xCF),      # the done path's reload keeps a stale EDI
    ("step_path_ecx_stale", 0x4D3D0C, 0xCE, 0xCF),      # the flight step's ECX keeps a stale EDI
    ("done_lands_past_pop", 0x4D3D0E, 0x0D, 0x0E),      # the jump lands past its POP ESI
]


def _u32(value):
    return value & MASK


class CaseFailure(Exception):
    """A run disagrees with the model."""


def plan(cfg):
    """The call log and the final EAX: the end test, then one of the two paths."""
    unit = cfg["unit"]
    log = [("anim_end", unit)]
    if _u32(cfg["anim_answer"]) != 0:
        log += [("dead_flag", unit), ("free_lightmap", unit)]
        eax = cfg["free_answer"]
    else:
        log += [("flight_step", unit)]
        eax = cfg["step_answer"]
    return {"log": log, "eax": _u32(eax)}


class Rig:
    """One emulator; all four callees are recorders that leave registers in place."""

    def __init__(self, exe):
        self.machine = emu.Emu(str(exe))
        machine = self.machine
        self.log = []
        self.cfg = None
        machine.hook(ANIM_END_F, self._anim_end, 1)     # the real callee pops its word
        machine.hook(DEAD_FLAG_F, self._dead_flag, 0)
        machine.hook(FREE_LIGHTMAP_F, self._free_lightmap, 0)
        machine.hook(FLIGHT_STEP_F, self._flight_step, 0)

    def _anim_end(self, machine):
        self.log.append(("anim_end", _u32(machine.arg(0))))
        return self.cfg["anim_answer"]

    def _dead_flag(self, machine):
        self.log.append(("dead_flag", _u32(machine.mu.reg_read(UC_X86_REG_ECX))))
        return 0

    def _free_lightmap(self, machine):
        self.log.append(("free_lightmap", _u32(machine.mu.reg_read(UC_X86_REG_ECX))))
        return self.cfg["free_answer"]

    def _flight_step(self, machine):
        self.log.append(("flight_step", _u32(machine.mu.reg_read(UC_X86_REG_ECX))))
        return self.cfg["step_answer"]


def verify(rig, case):
    """One real call against the model."""
    cfg = {"unit": 0x5150, "anim_answer": 1, "free_answer": 0x2A, "step_answer": 0x77, **case}
    rig.cfg = cfg
    rig.log.clear()
    machine = rig.machine
    eax = machine.call(FUNC, ecx=cfg["unit"])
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


# One run with the end test saying over (the done path), one with it saying
# not yet (the flight step - whose answer must differ, so a swapped pair of
# callees shows in EAX too), and one where the unit is even and the answer is
# 1, so a branch that tests EAX against ECX takes the other path while an
# unbroken one does not - together every mutant diverges on one of these
# (fixed cases first so `--count 1` reaches each catch).
FIXED = [
    ("anim_done", {}),
    ("anim_running", {"anim_answer": 0}),
    ("test_against_ecx_diverges", {"unit": 0x2468, "anim_answer": 1}),
]


def random_case(rng):
    """A unit, an end-test answer and two different callees' answers of any shape."""
    return {"unit": rng.choice([rng.randrange(1, 1 << 32), rng.randrange(1 << 16)]),
            "anim_answer": rng.choice([0, 1, rng.randrange(1 << 32)]),
            "free_answer": rng.randrange(1 << 32),
            "step_answer": rng.randrange(1 << 32)}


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