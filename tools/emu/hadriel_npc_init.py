# SPDX-License-Identifier: GPL-3.0-or-later
r"""hadriel_npc_init against game.exe (FUN_005B6A70).

    cd tools/emu
    .venv/bin/python -u hadriel_npc_init.py \
        --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 005b6a70

FUN_005B6A70 (0x5b6a70..0x5b6aca, 91 bytes) sets up Hadriel's NPC record
(record 0x1d, word 0x21; quests-act4.md's "Hadriel" section, d2d
rules::Hadriel). Fastcall: ECX is the record; a plain RET and no stack
words. It is straight-line code:

    CRT memset(&record+0xa0, 0, 0x3c)   ; FUN_00681EF0, pushes 0x3c, 0 and
                                        ; the address, plain RET, and the
                                        ; caller pops the three words
    record+0xa0 := 0x5b6940             ; the talk fn (sends 668/669)
    record+0xdc := 0x73e5c0             ; Terror's End's data block
    record+0xa := 1, +0xb := 0, +0xc := 0
    record+0x18 := 0
    record+0xe0 := 0x21                 ; the record's word (id)
    record+0xe8 := 0x5b69e0             ; the hearing fn (does nothing)
    record+0xec := 0x5b69f0             ; the "!" fn

The observables are the one call record - memset's three words, the
address at +0xa0, the fill value and the size - and the record's eight
stored fields; EAX carries memset's answer to the end. The run returns to
the sentinel with ESP at its base.

Eight mutants - the zeroed block one word up, its size four bytes larger,
each of the talk pointer, the block slot, the block constant and the
record id off by one, and the ready flag landing a byte up or set to 2 -
each diverge on the fixed case (the self-check below proves it) and are
caught at the default count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

FUNC = 0x5B6A70
NAME = "hadriel_npc_init"
MEMSET = 0x681EF0                     # the CRT memset; plain RET, caller pops 3
CALL_LIMIT = 4_000_000

BASE = emu.STACK + emu.STACK_SIZE - 0x1000   # machine.call's stack base

# (name, address, original byte, broken byte) — every original is checked
# against game.exe's bytes with pefile before it is applied to a fresh
# emulator; the addresses were read from that file, not from memory.
MUTATIONS = [
    ("zeroed_block_one_word_up", 0x5B6A78, 0xA0, 0xA4),      # memset(&record+0xa4)
    ("zeroed_size_grown", 0x5B6A75, 0x3C, 0x40),             # a 0x40-byte fill
    ("talk_fn_off_by_one", 0x5B6A89, 0x40, 0x41),            # stores 0x5b6941
    ("block_slot_shifted", 0x5B6A90, 0xDC, 0xD8),            # +0xd8 gets the block
    ("block_constant_high_byte", 0x5B6A94, 0xC0, 0xC1),      # stores 0x73e5c1
    ("flag_byte_goes_up_one", 0x5B6A9A, 0x0A, 0x0B),         # +0xb := 1, later 0
    ("ready_flag_set_to_two", 0x5B6A9B, 0x01, 0x02),         # +0xa := 2
    ("record_id_off_by_one", 0x5B6AB1, 0x21, 0x20),          # the word is 0x20
]


class CaseFailure(Exception):
    """A run disagrees with the model."""


M32 = 0xFFFFFFFF

TALK_FN = 0x5B6940
BLOCK = 0x73E5C0
HEAR_FN = 0x5B69E0
MARK_FN = 0x5B69F0
RECORD_ID = 0x21


def plan(record, fill_answer):
    """The one call record and the eight stored fields."""
    return {
        "log": [("memset", record + 0xA0, 0, 0x3C)],
        "fields": [(record + 0xA0, TALK_FN), (record + 0xDC, BLOCK),
                   (record + 0xE0, RECORD_ID), (record + 0xE8, HEAR_FN),
                   (record + 0xEC, MARK_FN)],
        "bytes": [(record + 0xA, 1), (record + 0xB, 0), (record + 0xC, 0)],
        "answer": fill_answer,
    }


class Rig:
    """One emulator; the CRT memset is a recorder that answers with a planted word."""

    def __init__(self, exe):
        self.machine = emu.Emu(str(exe))
        machine = self.machine
        self.log = []
        self.fill_answer = 0
        machine.hook(MEMSET, self._memset, 0)

    def _memset(self, machine):
        self.log.append(("memset", machine.arg(0), machine.arg(1), machine.arg(2)))
        return self.fill_answer


def verify(rig, record, case):
    """One real call against the model. The record was seeded with plants by
    seed_record; nothing here writes to it before the call."""
    machine = rig.machine
    want = plan(record, case["fill_answer"] & M32)
    rig.log.clear()
    rig.fill_answer = case["fill_answer"] & M32
    machine.call(FUNC, ecx=record, limit=CALL_LIMIT)
    if rig.log != want["log"]:
        raise CaseFailure(f"call log:\n  got  {rig.log}\n  want {want['log']}")
    for address, value in want["fields"]:
        got = machine.r32(address)
        if got != value:
            raise CaseFailure(f"the dword at {address - record:#x} came back "
                              f"{got:#x}, want {value:#x}")
    if machine.r32(record + 0x18) != 0:
        raise CaseFailure(f"the dword at +0x18 came back {machine.r32(record + 0x18):#x}, "
                          f"want 0")
    for address, value in want["bytes"]:
        got = machine.mu.mem_read(address, 1)[0]
        if got != value:
            raise CaseFailure(f"the byte at {address - record:#x} came back "
                              f"{got:#x}, want {value:#x}")
    eax = machine.mu.reg_read(UC_X86_REG_EAX) & M32
    if eax != want["answer"] & M32:
        raise CaseFailure(f"EAX came back {eax:#x}, want memset's answer "
                          f"{want['answer']:#x}")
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


def make_case(machine, rng):
    """One case: plants that differ from every stored value and a fill answer."""
    return {"plants": [rng.getrandbits(32) for _ in range(63)],
            "fill_answer": rng.choice((-1, 0, rng.getrandbits(32)))}


# A record whose every plant differs from what the stores write and a fill
# answer apart from all of them - straight-line code, so this one case sees
# each mutant (fixed cases first so `--count 1` reaches each catch).
FIXED = [
    {"plants": [0x77 + i for i in range(63)], "fill_answer": 0x1A2B_3C4D},
]


def seed_record(machine, case):
    """One fresh record inside the machine, every word a plant."""
    record = machine.alloc(0x100)
    for offset in range(0, 0xFC, 4):
        machine.w32(record + offset, case["plants"][offset // 4] & M32)
    return record


def probe(exe, address, broken, case):
    """One fresh emulator bent at a mutation's byte, run one case against the
    stock model. A mutant that faults has diverged too."""
    mrig = Rig(exe)
    mrig.machine.mu.mem_write(address, bytes([broken]))
    try:
        verify(mrig, seed_record(mrig.machine, case), case)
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
            verify(rig, seed_record(rig.machine, case), case)
        except CaseFailure as err:
            raise SystemExit(f"fixed case failed: {err}") from None
        made += 1
    rng = random.Random(args.seed)
    while made < args.count:
        case = make_case(rig.machine, rng)
        try:
            verify(rig, seed_record(rig.machine, case), case)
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
                             make_case(rig.machine, random.Random(args.seed + index))):
                        caught = True
                    index += 1
            if not caught:
                raise SystemExit(f"mutant {name} at {address:08x} survived every case")
            print(f"caught FUN_{FUNC:08x}.{name}")
        print("mutants ok")


if __name__ == "__main__":
    main()