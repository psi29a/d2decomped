# SPDX-License-Identifier: GPL-3.0-or-later
r"""npc_returns_list_copy against game.exe (FUN_0045e580).

    cd tools/emu
    .venv/bin/python -u npc_returns_list_copy.py \
        --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 0045e580

FUN_0045E580 (0x45e580..0x45e5a3, 36 bytes) is the handler of the S->C
0x91 packet (unit-sounds.md: "+0x12 comes from S->C 0x91 (26 bytes, handler
FUN_0045e580 -> FUN_004b3510)"). It takes the packet in ECX and copies it to
its own frame - six dwords with REP MOVSD, then the trailing word with one
MOVSW off the advanced source - and hands the buffer to the record marker:

    ESI = ECX (the packet); EDI = a 28-byte stack buffer
    copy 6 dwords + 1 word (26 bytes) from the packet to the buffer
    FUN_004B3510(buffer)          ; the marker; no stack words, plain RET
    returns; ESI and EDI come back as they were found

The observables are the call log (the stack copy's address and its 26 bytes
read at the call), ESI and EDI after the return, and the frame: the run
returns to the sentinel with ESP at its base. Neither the packet's meaning
nor the marker's body is checked here - only that those exact 26 bytes are
handed over at the stack copy, not at the packet.

Seven mutants - five dwords copied, REP dropped so one dword travels, the call
handed a buffer four bytes below the copy, the pointer handed the packet
itself, the word copy down to one byte, the call one byte past its target and
the pops swapped - each diverge on a fixed case (the self-check below proves
it) and are caught at the default count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (
    UC_X86_REG_ECX,
    UC_X86_REG_EDI,
    UC_X86_REG_EIP,
    UC_X86_REG_ESI,
    UC_X86_REG_ESP,
)

import emu


GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

FUNC = 0x45E580
NAME = "npc_returns_list_copy"
MARKER_F = 0x4B3510                # the record marker; no stack words, plain RET
PACKET_LEN = 26                    # six dwords and a word
LIMIT = 200000                     # a mutant's misdirected call may run on

BASE = emu.STACK + emu.STACK_SIZE - 0x1000   # machine.call's stack base
BUFFER = BASE - 0x24               # push ebp (EBP = BASE-8), then the copy at EBP-0x1c

# (name, address, original bytes, broken bytes) — every original is checked
# against game.exe's bytes with pefile before it is applied to a fresh
# emulator; the addresses were read from that file, not from memory.
MUTATIONS = [
    ("copy_five_dwords", 0x45E58B, b"\x06", b"\x05"),        # one dword less by REP
    ("rep_dropped", 0x45E592, b"\xF3", b"\x90"),             # one MOVSD: a single dword travels
    ("arg_ptr_shifted", 0x45E596, b"\xE4", b"\xE8"),         # the call's pointer moves four up
    ("arg_ptr_is_the_packet", 0x45E595, b"\x4D\xE4", b"\x4E\xE8"),  # lea ecx,[esi-0x18]: the packet, not the copy
    ("word_copy_becomes_byte", 0x45E598, b"\xA5", b"\xA4"),  # one byte instead of the word
    ("call_target_plus_one", 0x45E59A, b"\x72", b"\x73"),    # the call lands inside the marker
    ("pop_order_swapped", 0x45E59E, b"\x5F", b"\x57"),       # EDI and ESI come back swapped
]


class CaseFailure(Exception):
    """A run disagrees with the model."""


def plan(cfg):
    """The call log: the marker is handed the packet's 26 bytes at the stack copy."""
    return {"log": [("marker", BUFFER, cfg["packet"])]}


class Rig:
    """One emulator; the marker is a recorder that leaves registers in place."""

    def __init__(self, exe):
        self.machine = emu.Emu(str(exe))
        machine = self.machine
        self.log = []
        machine.hook(MARKER_F, self._marker, 0)

    def _marker(self, machine):
        pointer = machine.mu.reg_read(UC_X86_REG_ECX)   # the buffer comes in ECX
        self.log.append(("marker", pointer,
                         bytes(machine.read(pointer, PACKET_LEN))))
        return 0


def verify(rig, case):
    """One real call against the model."""
    cfg = {"packet": bytes(range(0x30, 0x30 + PACKET_LEN)), **case}
    machine = rig.machine
    packet_ptr = machine.alloc(PACKET_LEN + 64)
    machine.mu.mem_write(packet_ptr, cfg["packet"])
    rig.log.clear()
    esi_in, edi_in = case.get("esi", 0xE51E51E5), case.get("edi", 0xC0FFEE00)
    machine.call(FUNC, ecx=packet_ptr, limit=LIMIT,
                 regs={"esi": esi_in, "edi": edi_in})
    want = plan(cfg)
    if rig.log != want["log"]:
        raise CaseFailure(f"call log:\n  got  {rig.log}\n  want {want['log']}")
    for register, name in ((UC_X86_REG_ESI, "esi"), (UC_X86_REG_EDI, "edi")):
        got = machine.mu.reg_read(register)
        if got != {"esi": esi_in, "edi": edi_in}[name]:
            raise CaseFailure(f"{name} came back {got:#x}, want it as found")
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


# One run with a recognisable packet and live ESI/EDI (so the swapped pops
# show), one with other bytes of any shape, and one whose trailing word is
# zero while its dwords are not - together every mutant diverges on one of
# these (fixed cases first so `--count 1` reaches each catch).
FIXED = [
    ("recognisable_packet", {}),
    ("other_bytes", {"packet": bytes([0xE5, 0x1E, 0x51, 0xE5] * 6 + [0x39, 0x05])}),
    ("zero_tail", {"packet": bytes(range(1, 23)) + b"\0\0\0\0"}),
]


def random_case(rng):
    """A packet of any bytes and unrelated live ESI/EDI."""
    return {"packet": bytes(rng.randrange(256) for _ in range(PACKET_LEN)),
            "esi": rng.randrange(1 << 32), "edi": rng.randrange(1 << 32)}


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