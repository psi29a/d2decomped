# SPDX-License-Identifier: GPL-3.0-or-later
r"""cursor_release against game.exe (FUN_00467EF0).

    cd tools/emu
    .venv/bin/python -u cursor_release.py \
        --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 00467ef0

FUN_00467EF0 (0x467ef0..0x467f18, 40 bytes) is referenced by the cursor
handler table at 0x712000, beside the click handlers of names.tsv
(`cursor_click_left` at 0x71200c's neighbour group). The record arrives on
the stack (`ret 4`):

    ESI = the record; EDI = 0
    DAT_007a6b08 = 0                       ; the cursor-up flag (unnamed-frontier.md)
    if [record+8] == 2: os_cursor_hide(0)  ; FUN_004F59F0, ret 4: zero shows
                                            ; the Windows cursor again
    [record+0x1c] = 0 and [record+0x18] = 0   ; the click's words cursor_click_left marks

The observables are the call log - os_cursor_hide(0) only for the state 2 -
the global afterwards, the record block (only +0x18 and +0x1c may change)
and the returned value with the frame: the run returns to the sentinel
with ESP at its base.

Seven mutants - the compared state set to one, the branch always taken so no
state calls it, the branch's distance zeroed so every state does, the global written at 0x7a6b0c, the state read
from +4 instead of +8 and the record's two words zeroed one byte off -
each diverges on a fixed case (the self-check below proves it) and are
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

FUNC = 0x467EF0
NAME = "cursor_release"
HIDE_F = 0x4F59F0                   # os_cursor_hide; one stack word, ret 4
CURSOR_UP = 0x7A6B08                # the cursor-up flag global
RECORD_BYTES = 0x40                 # the block seeded as the record

BASE = emu.STACK + emu.STACK_SIZE - 0x1000   # machine.call's stack base

# (name, address, original byte, broken byte) — every original is checked
# against game.exe's bytes with pefile before it is applied to a fresh
# emulator; the addresses were read from that file, not from memory.
MUTATIONS = [
    ("state_value_is_one", 0x467EFD, 0x02, 0x01),          # cmp [esi+8], 1
    ("hide_never_called", 0x467F04, 0x75, 0xEB),           # jmp replaces jne
    ("hide_called_unconditionally", 0x467F05, 0x06, 0x00), # jne to the next instruction
    ("global_offset_shifted", 0x467F00, 0x08, 0x0C),       # writes DAT_007a6b0c
    ("state_read_from_plus4", 0x467EFC, 0x08, 0x04),       # cmp [esi+4]
    ("word_one_offset_shifted", 0x467F0E, 0x1C, 0x1D),     # zeroes +0x1d
    ("word_two_offset_shifted", 0x467F11, 0x18, 0x19),     # zeroes +0x19
]


class CaseFailure(Exception):
    """A run disagrees with the model."""


class Rig:
    """One emulator; os_cursor_hide is a recorder that keeps registers."""

    def __init__(self, exe):
        self.machine = emu.Emu(str(exe))
        machine = self.machine
        self.log = []
        machine.hook(HIDE_F, self._hide, 1)

    def _hide(self, machine):
        self.log.append(("hide", machine.arg(0)))
        return 0                                          # discarded by the caller


def verify(rig, case):
    """One real call against the model."""
    machine = rig.machine
    block = machine.alloc(RECORD_BYTES)
    filled = bytearray((case["seed"] + i * 13) & 0xFF for i in range(RECORD_BYTES))
    filled[8:12] = case["state"].to_bytes(4, "little")   # the state word is input
    pattern = bytes(filled)
    machine.mu.mem_write(block, pattern)
    machine.w32(CURSOR_UP, 0x5A5A0000 + (case["seed"] & 0xFFFF))
    want = [("hide", 0)] if case["state"] == 2 else []
    rig.log.clear()
    machine.call(FUNC, block)
    if rig.log != want:
        raise CaseFailure(f"call log:\n  got  {rig.log}\n  want {want}")
    eax = machine.mu.reg_read(UC_X86_REG_EAX)
    if eax != 0:
        raise CaseFailure(f"EAX came back {eax:#x}, want 0")
    up = int.from_bytes(bytes(machine.read(CURSOR_UP, 4)), "little")
    if up != 0:
        raise CaseFailure(f"DAT_007a6b08 holds {up:#x} after the run, want 0")
    expect = bytearray(pattern)
    for at in (0x18, 0x1c):
        expect[at:at + 4] = (0).to_bytes(4, "little")
    got = bytes(machine.read(block, RECORD_BYTES))
    if got != bytes(expect):
        raise CaseFailure("the record changed beyond the zeroed words +0x18 and +0x1c")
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


# The state that calls os_cursor_hide, two states that do not - one of them
# equal to the value a wrong immediate would compare against (fixed cases
# first so `--count 1` reaches each catch).
FIXED = [
    ("hand_state", {"state": 2, "seed": 0x11}),
    ("other_state", {"state": 5, "seed": 0x9E}),
    ("low_state", {"state": 1, "seed": 0x3C}),
]


def random_case(rng):
    """Any state word and seed byte."""
    return {"state": rng.getrandbits(32), "seed": rng.randrange(256)}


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