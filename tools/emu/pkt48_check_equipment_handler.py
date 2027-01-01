# SPDX-License-Identifier: GPL-3.0-or-later
r"""pkt48_check_equipment_handler against game.exe (FUN_0045E2D0).

    cd tools/emu
    .venv/bin/python -u pkt48_check_equipment_handler.py \
        --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 0045e2d0

FUN_0045E2D0 (0x45e2d0..0x45e2fb, 43 bytes) is the S->C 0x48 check-equipment
handler (net-packets.md: "0x47 / 0x48 check equipment (11; 0x45e2a0 /
0x45e2d0 -> FUN_004c1bc0 / FUN_004c1bf0)"). The packet arrives in ECX; the
handler copies its eleven bytes to its own frame - two dwords, a word and a
byte - then calls the requirement pass with ECX = the copy:

    EAX = the dword at +0; EDX = the dword at +4; AX = the word at +8;
    CL  = the byte at +0xa; the frame holds them contiguously
    FUN_004C1BF0(ECX)              ; equipment_check's inner pass
    returns the callee's answer    (nothing touches EAX after the call)

The observables are the call log - the pointer to the copy in the frame and
the eleven bytes read there - and the returned value with the frame: the run returns to the
sentinel with ESP at its base.

Six mutants - either dword or the frame pointer landing one byte off its
slot, the second dword read from +5, the word read from +2 and the byte
read past the packet's end - each diverges on a fixed case (the self-check
below proves it) and are caught at the default count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu


GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

FUNC = 0x45E2D0
NAME = "pkt48_check_equipment_handler"
CHECK_F = 0x4C1BF0                  # the requirement pass; ECX the copy
PACKET_LEN = 11                     # net-packets.md's size for ids 0x47/0x48

BASE = emu.STACK + emu.STACK_SIZE - 0x1000   # machine.call's stack base
COPY = BASE - 8 - 0xC               # [EBP-0xc]: RET_MAGIC and the pushed EBP sit above it

# (name, address, original byte, broken byte) — every original is checked
# against game.exe's bytes with pefile before it is applied to a fresh
# emulator; the addresses were read from that file, not from memory.
MUTATIONS = [
    ("first_dword_below_slot", 0x45E2DD, 0xF4, 0xF3),      # EAX lands at -0xd
    ("second_dword_from_plus_five", 0x45E2DA, 0x04, 0x05), # EDX read from +5
    ("word_source_from_two", 0x45E2E1, 0x08, 0x02),        # AX read from +2
    ("byte_read_past_end", 0x45E2E4, 0x0A, 0x0B),          # CL read from +0xb
    ("frame_ptr_one_high", 0x45E2EA, 0xF4, 0xF5),          # the pass is handed -0xb
    ("second_dword_one_high", 0x45E2ED, 0xF8, 0xF9),       # EDX lands over its slot's tail
]


class CaseFailure(Exception):
    """A run disagrees with the model."""


def plan(case):
    """The call log: the pass is handed the frame's copy of the packet's bytes."""
    return {"log": [("check", COPY, case["packet"])]}


class Rig:
    """One emulator; the requirement pass is a recorder that keeps registers."""

    def __init__(self, exe):
        self.machine = emu.Emu(str(exe))
        machine = self.machine
        self.log = []
        self.check_answer = 0
        machine.hook(CHECK_F, self._check, 0)

    def _check(self, machine):
        pointer = machine.mu.reg_read(UC_X86_REG_ECX)   # the copy comes in ECX
        self.log.append(("check", pointer, bytes(machine.read(pointer, PACKET_LEN))))
        return self.check_answer


def verify(rig, case):
    """One real call against the model."""
    machine = rig.machine
    pointer = machine.alloc(PACKET_LEN + 16)
    machine.mu.mem_write(pointer, case["packet"] + b"\0" * 16)
    want = plan(case)
    rig.log.clear()
    rig.check_answer = case["check_answer"]
    machine.call(FUNC, ecx=pointer)
    if rig.log != want["log"]:
        raise CaseFailure(f"call log:\n  got  {rig.log}\n  want {want['log']}")
    eax = machine.mu.reg_read(UC_X86_REG_EAX)
    if eax != case["check_answer"]:
        raise CaseFailure(f"EAX came back {eax:#x}, want the callee's answer "
                          f"{case['check_answer']:#x}")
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


# Packets whose eleven bytes are all distinct (any shift or overlap shows),
# one with its id byte and unit-type field varied, and one ending in a zero
# byte - together every mutant diverges on one of these (fixed cases first
# so `--count 1` reaches each catch).
FIXED = [
    ("distinct_fields", {"packet": bytes(range(1, PACKET_LEN + 1)),
                         "check_answer": 0}),
    ("varied_header", {"packet": bytes([0x48, 0xFF, 7, 6, 5, 4, 3, 2, 1, 9, 8]),
                       "check_answer": 1}),
    ("zero_last_byte", {"packet": bytes([0x48, 2, 3, 4, 5, 6, 7, 8, 9, 0xA1, 0]),
                        "check_answer": 0x12345678}),
]


def random_case(rng):
    """A packet of any eleven bytes."""
    return {"packet": bytes(rng.randrange(256) for _ in range(PACKET_LEN)),
            "check_answer": rng.getrandbits(32)}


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