# SPDX-License-Identifier: GPL-3.0-or-later
r"""sgamedata_record_delete_b against game.exe (FUN_00450d60).

    cd tools/emu
    .venv/bin/python -u sgamedata_record_delete_b.py \
        --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 00450d60

FUN_00450D60 (0x450d60..0x450d81, 34 bytes) is the second compiled
instantiation of the SGAMEDATA record delete (its twin FUN_004503f0 is
sgamedata_record_delete_a): net-join.md lists it with its twin as
"vtable slot 0: FUN_0044f820 on the record, then freed (tag .?AUSGAMEDATA@@)",
and d2d replaces the tables with a World value (replaced.tsv). One stack word
(`RET 4`), the record; the entry registers are not read:

    ESI = the record; ECX reloaded from it
    FUN_0044F820(record)     ; record_links_unlink: the two embedded Storm links
    SMemFree(record, ".?AUSGAMEDATA@@" 0x70f56c, -2, 0)   ; FUN_00412650, RET 0x10
    returns what the free answered

The oracle hooks both callees as recorders that leave every register as they
found it: SMemFree's four words (the pointer, the tag string, the line and
the flag) and the unlink's ECX are pinned by the log. The observables are the
call log, the final EAX (the free's scripted answer) and the frame: the run
returns to the sentinel with ESP at its base. Checks game.exe only; neither
callee's body runs here.

Six mutants - the record read from the word above its stack slot, ECX left as
it came in instead of reloaded, the free's flag becoming 1, its line becoming
-3, its tag string shifted one byte and the RET popping eight - each diverge
on a fixed case (the self-check below proves it) and are caught at the default
count and at `--count 1`.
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

FUNC = 0x450D60
NAME = "sgamedata_record_delete_b"
LINKS_UNLINK_F = 0x44F820            # record_links_unlink (thiscall, plain RET)
SMEM_FREE_F = 0x412650               # SMemFree(ptr, tag, line, flag), RET 0x10
TAG_STRING = 0x70F56C                # ".?AUSGAMEDATA@@"
FREE_LINE = -2
FREE_FLAG = 0

BASE = emu.STACK + emu.STACK_SIZE - 0x1000   # machine.call's stack base

# (name, address, original byte, broken byte) — every original is checked
# against game.exe's bytes with pefile before it is applied to a fresh
# emulator; the addresses were read from that file, not from memory.
MUTATIONS = [
    ("record_from_second_slot", 0x450D66, 0x08, 0x0C),   # reads above the stack word
    ("ecx_not_reloaded", 0x450D68, 0xCE, 0xF9),          # ECX keeps its incoming value
    ("free_flag_one", 0x450D6F, 0x00, 0x01),             # the flag becomes 1
    ("free_line_minus_three", 0x450D71, 0xFE, 0xFD),     # the line becomes -3
    ("free_tag_string_shifted", 0x450D73, 0x6C, 0x70),   # a different tag string
    ("ret_pops_eight", 0x450D80, 0x04, 0x08),            # the frame leaves a word behind
]


def _u32(value):
    return value & MASK


class CaseFailure(Exception):
    """A run disagrees with the model."""


def plan(cfg):
    """The call log and the final EAX: the unlink, then the tagged free."""
    log = [("links_unlink", cfg["record"]),
           ("smem_free", cfg["record"], TAG_STRING, _u32(FREE_LINE), FREE_FLAG)]
    return {"log": log, "eax": _u32(cfg["free_answer"])}


class Rig:
    """One emulator; both callees are recorders that leave registers in place."""

    def __init__(self, exe):
        self.machine = emu.Emu(str(exe))
        machine = self.machine
        self.log = []
        self.cfg = None
        machine.hook(LINKS_UNLINK_F, self._links_unlink, 0)
        machine.hook(SMEM_FREE_F, self._smem_free, 4)   # the real callee pops its words

    def _links_unlink(self, machine):
        self.log.append(("links_unlink", _u32(machine.mu.reg_read(UC_X86_REG_ECX))))
        return 0

    def _smem_free(self, machine):
        self.log.append(("smem_free", *(_u32(machine.arg(i)) for i in range(4))))
        return self.cfg["free_answer"]


def verify(rig, case):
    """One real call against the model."""
    cfg = {"record": 0x5150, "free_answer": 0x77, **case}
    rig.cfg = cfg
    rig.log.clear()
    machine = rig.machine
    eax = machine.call(FUNC, cfg["record"], ecx=cfg.get("ecx_in", 0x9A9A))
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


# One run through both callees with a recognisable record and free answer, a
# second with different values (nothing branches, so one shape covers the
# body - the values keep a wrong slot or register visible), and a run whose
# incoming ECX differs from every logged word - together every mutant diverges
# on one of these (fixed cases first so `--count 1` reaches each catch).
FIXED = [
    ("plain_release", {}),
    ("other_values", {"record": 0x626364, "free_answer": 0}),
    ("incoming_ecx_differs", {"ecx_in": 0xE51E51E5}),
]


def random_case(rng):
    """A record and a free answer of any shape, and an unrelated incoming ECX."""
    return {"record": rng.choice([rng.randrange(1, 1 << 32), rng.randrange(1 << 16)]),
            "free_answer": rng.choice([0, 1, rng.randrange(1 << 32)]),
            "ecx_in": rng.randrange(1 << 32)}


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