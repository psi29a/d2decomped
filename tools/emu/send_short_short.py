# SPDX-License-Identifier: GPL-3.0-or-later
r"""The 5-byte short/short packet builder on game.exe 1.14d, against a model of it.

    cd tools/emu && .venv/bin/python send_short_short.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004785d0

FUN_004785d0 (`0x4785d0..0x4785f8`, 43 bytes, fastcall CL packet id, EDX first
word, one stack word, `RET 4`) builds a five-byte packet in its frame and
hands it to the packet queue `FUN_00478350` (length in EDI, the buffer on
the stack):

- byte 0: CL, the packet id's low byte only (`MOV byte ptr [EBP - 8], CL`);
- bytes 1..2: DX as a word, little-endian (`MOV word ptr [EBP - 7], DX`);
- bytes 3..4: the stack word as a word, little-endian (`MOV AX, word ptr
  [EBP + 8]` then `MOV word ptr [EBP - 5], AX`);
- EDI is 5 and the queue is called with the frame buffer on the stack.

Callers (the only two, `XrefsTo 004785d0`): `FUN_004804e0` and
`FUN_00480b40` (the click dispatch, collision.md).

## The oracle

FUN_004785d0 runs as game.exe wrote it. Only the queue `FUN_00478350` is
hooked at its entry: EDI (the length) and the packet bytes at its stack
argument are recorded, so the model can pin the byte layout, both word
truncations and the length. Fixed cases cover zero, all-ones, a packet id
above 0xff and word values above 0xffff; random cases re-roll all three
arguments as full dwords.
`--mutation-check` plants defects in the model: `length_wrong`,
`id_as_word`, `first_as_dword`, `stack_as_dword`, `words_swapped` and
`id_from_edx`.

No MPQs are read. `unitmode_click_send.py` and `position_correction.py`
only hooked this function; this oracle runs it.
"""
import argparse
import random
import struct
from pathlib import Path

import checked_emu
import emu
from unicorn.x86_const import UC_X86_REG_EDI

FUNC = 0x4785D0                  # the short/short packet builder
QUEUE = 0x478350                 # packet queue: EDI length, stack buffer
PACKET_SIZE = 5


class Rig:
    """Runs FUN_004785d0 on game.exe with only the packet queue hooked."""

    def __init__(self, exe=None):
        self.machine = checked_emu.CheckedEmu(str(exe) if exe else None)
        self.calls = []
        self.machine.hook(QUEUE, self.on_queue, 1)

    def on_queue(self, current):
        """Records the length in EDI and the packet bytes at the stack argument."""
        length = current.mu.reg_read(UC_X86_REG_EDI)
        self.calls.append((length, bytes(current.read(current.arg(0), length))))
        return 0


def expected(packet_id, first, stack, mutation=None):
    """What the queue must receive: (length, packet bytes)."""
    if mutation == "id_as_word":
        packet = struct.pack("<H", packet_id & 0xFFFF)
    else:
        packet = bytes([packet_id & 0xFF])
    if mutation == "first_as_dword":
        packet += struct.pack("<I", first & 0xFFFFFFFF)
    else:
        packet += struct.pack("<H", first & 0xFFFF)
    if mutation == "stack_as_dword":
        packet += struct.pack("<I", stack & 0xFFFFFFFF)
    else:
        packet += struct.pack("<H", stack & 0xFFFF)
    if mutation == "words_swapped":
        packet = packet[:1] + packet[3:5] + packet[1:3]
    if mutation == "id_from_edx":
        packet = bytes([first & 0xFF]) + packet[1:]
    if mutation == "length_wrong":
        return PACKET_SIZE + 1, packet + b"\x00"
    return len(packet), packet


def fixed_cases():
    """Zero, all-ones, an id above 0xff and words above 0xffff."""
    return [
        (0x00, 0x00000000, 0x00000000),             # all zero
        (0x5F, 0x00000001, 0x00000002),             # the C->S 0x5f shape
        (0x15, 0x12345678, 0x9ABCDEF0),             # both words truncated
        (0x01FF, 0x0000FFFF, 0x0000FFFF),           # id above 0xff, words maxed
        (0x0000, 0x00010000, 0x00010000),           # words just above 0xffff
        (0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF),       # all ones
    ]


def random_case(rng):
    return (rng.randrange(0x100000000), rng.randrange(0x100000000), rng.randrange(0x100000000))


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and the random cases; returns the first difference or None."""
    rng = random.Random(seed)
    fixed = fixed_cases()
    for number in range(max(count, len(fixed))):
        packet_id, first, stack = fixed[number] if number < len(fixed) else random_case(rng)
        rig.calls = []
        rig.machine.call(FUNC, stack, ecx=packet_id, edx=first)
        want = expected(packet_id, first, stack, mutation)
        if rig.calls != [want]:
            return f"case {number}: the queue got {rig.calls}, the model says {[want]}"
    return None


MUTATIONS = [
    "length_wrong",              # EDI says six, not five
    "id_as_word",                # the packet id stored as a word
    "first_as_dword",            # EDX stored in full, not as a word
    "stack_as_dword",            # the stack argument stored in full, not as a word
    "words_swapped",             # the two words trade places
    "id_from_edx",               # byte 0 taken from EDX instead of CL
]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d (default: bin/game.exe in the data folder emu.py finds)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=200)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    rig = Rig(exe)
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    total = max(args.count, len(fixed_cases()))
    print(f"ok: {total} FUN_{FUNC:08x} short/short packet cases, 0 differences")
    if args.mutation_check:
        for name in MUTATIONS:
            caught = compare(rig, args.seed, args.count, name)
            if not caught:
                raise SystemExit(f"FAIL mutation {name} was not caught")
            print(f"caught {name}: {caught[:140]}")


if __name__ == "__main__":
    main()
