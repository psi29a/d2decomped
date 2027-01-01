# SPDX-License-Identifier: GPL-3.0-or-later
r"""sgamedata_reuse_dtor_b against game.exe (FUN_004511A0).

    cd tools/emu
    .venv/bin/python -u sgamedata_reuse_dtor_b.py \
        --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 004511a0

FUN_004511A0 (0x4511a0..0x4511ca, 43 bytes) is the second compiled copy of
the deleting destructor at FUN_004510D0 (sgamedata_reuse_dtor.py): byte for
byte the same except the two call displacements, which still reach
FUN_00450760 and FUN_00412650. net-join.md: "the same code as storm-file.md's
FUN_00418b20 family ... then freed (tag `delete`) with bit 0". The object
arrives in ECX and a flags word on the stack (`ret 4`):

    ESI = the object
    FUN_00450760(ESI)               ; hash_table_reuse_destroy; this call site
                                    ; passes no words, so the stub pops none
    if flags bit 0 is set and ESI is not null:
        SMemFree(ESI, "delete" (0x6cc824), -1, 0)   ; FUN_00412650, ret 0x10:
                                    ; four words the callee pops itself
    EAX = the object

The observables are the call log - the destroy's argument and, when it runs,
the free's four arguments - and the returned value with the frame: the run
returns to the sentinel with ESP at its base.

Six mutants - the guard testing bit 1, the branch sense swapped, the null
guard turned into a jump so a null object reaches the free, the tag pointer
shifted one byte, the line argument zeroed and the object taken from EDX -
each diverges on a fixed case (the self-check below proves it) and are
caught at the default count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu


GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

FUNC = 0x4511A0
NAME = "sgamedata_reuse_dtor_b"
DESTROY_F = 0x450760                # hash_table_reuse_destroy; ECX the object
FREE_F = 0x412650                   # SMemFree(ptr, tag, line, flags); ret 0x10
TAG_ADDR = 0x6CC824                 # the "delete" string (read from game.exe)

BASE = emu.STACK + emu.STACK_SIZE - 0x1000   # machine.call's stack base

# (name, address, original byte, broken byte) — every original is checked
# against game.exe's bytes with pefile before it is applied to a fresh
# emulator; the addresses were read from that file, not from memory.
MUTATIONS = [
    ("free_tests_bit_1", 0x4511AE, 0x01, 0x02),            # test byte [ebp+8], 2
    ("branch_inverted", 0x4511AF, 0x74, 0x75),             # jne replaces je
    ("null_guard_removed", 0x4511B3, 0x74, 0xEB),          # jmp: null reaches the free
    ("tag_pointer_shifted", 0x4511BA, 0x24, 0x25),         # pushes 0x6cc825
    ("line_is_zero", 0x4511B8, 0xFF, 0x00),                # push 0 instead of -1
    ("object_from_edx", 0x4511A5, 0xF1, 0xD6),             # mov esi, edx
]


class CaseFailure(Exception):
    """A run disagrees with the model."""


def plan(case):
    """The destroy always; the free only with bit 0 and a real object."""
    log = [("destroy", case["obj"])]
    if (case["flags"] & 1) and case["obj"] != 0:
        log.append(("free", case["obj"], TAG_ADDR, 0xFFFFFFFF, 0))
    return {"log": log, "eax": case["obj"]}


class Rig:
    """One emulator; the destroy and the free are recorders."""

    def __init__(self, exe):
        self.machine = emu.Emu(str(exe))
        machine = self.machine
        self.log = []
        machine.hook(DESTROY_F, self._destroy, 0)
        machine.hook(FREE_F, self._free, 4)

    def _destroy(self, machine):
        self.log.append(("destroy", machine.mu.reg_read(UC_X86_REG_ECX)))
        return 0

    def _free(self, machine):
        self.log.append(tuple(["free"] + [machine.arg(i) for i in range(4)]))
        return 0


def verify(rig, case):
    """One real call against the model."""
    machine = rig.machine
    block = machine.alloc(0x40)
    obj = 0 if case["obj"] is None else block
    want = plan({"flags": case["flags"], "obj": obj})
    rig.log.clear()
    machine.call(FUNC, case["flags"], ecx=obj)
    if rig.log != want["log"]:
        raise CaseFailure(f"call log:\n  got  {rig.log}\n  want {want['log']}")
    eax = machine.mu.reg_read(UC_X86_REG_EAX)
    if eax != obj:
        raise CaseFailure(f"EAX came back {eax:#x}, want the object {obj:#x}")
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


# The bit set with a real object (the free runs), the bit clear (no free),
# and the bit set with a null object (the guard holds) - together every
# mutant diverges on one of these (fixed cases first so `--count 1`
# reaches each catch).
FIXED = [
    ("bit_set", {"flags": 1, "obj": True}),
    ("bit_clear", {"flags": 0, "obj": True}),
    ("null_object", {"flags": 1, "obj": None}),
]


def random_case(rng):
    """Any flags word; a real or null object."""
    return {"flags": rng.getrandbits(32), "obj": rng.choice((True, None))}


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