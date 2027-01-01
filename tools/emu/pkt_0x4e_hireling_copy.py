# SPDX-License-Identifier: GPL-3.0-or-later
r"""pkt_0x4e_hireling_copy against game.exe (FUN_0045e3d0).

    cd tools/emu
    .venv/bin/python -u pkt_0x4e_hireling_copy.py \
        --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 0045e3d0

FUN_0045E3D0 (0x45e3d0..0x45e3f4, 37 bytes) is the S->C 0x4e handler
(net-packets.md's thin-handlers table: "copy -> FUN_004b3240"; the packet's
fields are a hireling offer's, net-packets.md "0x4e / 0x4f / 0x50
hirelings"). It takes the packet in ECX and copies its bytes to its own
frame - one dword, one word and one byte - then calls the routine with ECX =
the copy:

    EAX = the dword at +0; DX = the word at +4; AL = the byte at +6
    the frame holds {dword, word, byte}; ECX = its address
    FUN_004B3240(ECX)             ; plain RET; its answer is dropped
    returns

The observables are the call log (the stack copy's address and the seven
bytes read there) and the frame: the run returns to the sentinel with ESP at
its base. Neither the packet's meaning nor the callee's body is checked here
- only that those exact bytes are handed over at the stack copy, not at the
packet.

Seven mutants - the dword written below its slot, the word read one byte
early, the byte read one early, the pointer handed one byte up, the pointer
handed the packet itself, the word written one byte late and the byte
written one past its slot - each diverges on a fixed case (the self-check
below proves it) and are caught at the default count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu


GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

FUNC = 0x45E3D0
NAME = "pkt_0x4e_hireling_copy"
COPY_F = 0x4B3240                  # the routine; ECX the copy, plain RET
PACKET_LEN = 7                     # net-packets.md's table size for id 0x4e

BASE = emu.STACK + emu.STACK_SIZE - 0x1000   # machine.call's stack base
BUFFER = BASE - 0x10               # push ebp (EBP = BASE-8), then the copy at EBP-8

# (name, address, original bytes, broken bytes) — every original is checked
# against game.exe's bytes with pefile before it is applied to a fresh
# emulator; the addresses were read from that file, not from memory.
MUTATIONS = [
    ("dword_written_below_slot", 0x45E3DE, b"\xF8", b"\xF7"),  # the frame's copy misses its start
    ("word_read_one_early", 0x45E3DB, b"\x04", b"\x03"),      # DX comes from +3
    ("byte_read_one_early", 0x45E3E1, b"\x06", b"\x05"),      # AL comes from +5
    ("copy_ptr_shifted_up", 0x45E3E4, b"\xF8", b"\xF9"),      # the callee is handed one byte up
    ("copy_ptr_is_the_packet", 0x45E3E3, b"\x4D", b"\x09"),   # lea ecx,[ecx] keeps the packet
    ("word_written_one_late", 0x45E3E8, b"\xFC", b"\xFB"),    # DX lands over the byte's slot
    ("byte_written_past_slot", 0x45E3EB, b"\xFE", b"\xFD"),   # AL lands in the padding
]


class CaseFailure(Exception):
    """A run disagrees with the model."""


def plan(cfg):
    """The call log: the routine is handed the packet's bytes at the stack copy."""
    return {"log": [("copy", BUFFER, cfg["packet"])]}


class Rig:
    """One emulator; the routine is a recorder that leaves registers in place."""

    def __init__(self, exe):
        self.machine = emu.Emu(str(exe))
        machine = self.machine
        self.log = []
        machine.hook(COPY_F, self._copy, 0)

    def _copy(self, machine):
        pointer = machine.mu.reg_read(UC_X86_REG_ECX)   # the copy comes in ECX
        self.log.append(("copy", pointer,
                         bytes(machine.read(pointer, PACKET_LEN))))
        return 0


def verify(rig, case):
    """One real call against the model."""
    cfg = {"packet": bytes(range(0x4E, 0x4E + PACKET_LEN)), **case}
    machine = rig.machine
    pointer = machine.alloc(PACKET_LEN + 64)
    machine.mu.mem_write(pointer, cfg["packet"])
    rig.log.clear()
    machine.call(FUNC, ecx=pointer)
    want = plan(cfg)
    if rig.log != want["log"]:
        raise CaseFailure(f"call log:\n  got  {rig.log}\n  want {want['log']}")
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
        got = bytes(self.pe.get_data(address - self.base, len(original)))
        if got != original:
            raise SystemExit(f"game.exe has {got.hex()} at {address:08x}, want "
                             f"{original.hex()} — the mutation table is stale")


# One run with a recognisable packet (the id byte and six distinct field
# bytes, so any shift or overlap shows), one whose fields are all distinct
# from its header, and one ending in a zero byte - together every mutant
# diverges on one of these (fixed cases first so `--count 1` reaches each
# catch).
FIXED = [
    ("offer_packet", {}),
    ("distinct_fields", {"packet": bytes([0x4E, 1, 2, 3, 4, 5, 6])}),
    ("zero_last_byte", {"packet": bytes([0x4E, 0xAA, 0xBB, 0xCC, 0xDD, 0xEE, 0])}),
]


def random_case(rng):
    """A packet of any bytes."""
    return {"packet": bytes(rng.randrange(256) for _ in range(PACKET_LEN))}


def probe(exe, address, broken, case):
    """One fresh emulator bent at a mutation's bytes, run one case against the
    stock model. A mutant that faults has diverged too."""
    mrig = Rig(exe)
    mrig.machine.mu.mem_write(address, broken)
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