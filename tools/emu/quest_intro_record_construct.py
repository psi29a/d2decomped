# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_0058fa20 (quest_intro_record_construct) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python quest_intro_record_construct.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0058fa20

FUN_0058fa20 builds the act-5 quest-0x24 record whose +0xa0 sub-object carries
`quest_npc_intro_block_send` (0x58f8f0, names.tsv). It is a thiscall on the
record in ECX with a plain `ret` and no frame of its own: it clears the 0x3c
bytes at record +0xa0 through `memset` (0x681ef0), stores
`quest_npc_intro_block_send` at the sub-object's offset 0, then fills the
record's own slots: the mode handler 0x58f870 at +0xcc, the record-id pair table
at 0x7361f8 at +0xdc, the bytes 1, 0 and 0 at +0xa, +0xb and +0xc, a zero dword
at +0x18, the kind 0x2a at +0xe0 and the two stubs 0x58f9b0
(`quest_record_byte_clear`) and 0x58f9c0 (`quest_intro_bit_gate`) at +0xe8 and
+0xec. EAX leaves as the clear callee leaves it, and the hook hands back the
destination the way memset does. `XrefsTo 0x58fa20` on 2026-12-13 lists one DATA
reference, `0073188c -> 0058fa20` outside any function, and no call.

The oracle pre-fills the record with a known image, runs the constructor and
compares the clear's three arguments, the answer and the whole record image
against the model's, so a write the disassembly does not show shows up as a
difference in a byte the constructor never touches.
"""
import argparse
import hashlib
import os
import random
from collections import namedtuple
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x58FA20
CLEAR = 0x681EF0              # memset(destination, value, count); the caller pops
SIZE = 0x100                  # the record bytes the oracle watches
SUB = 0xA0                    # the sub-object's offset in the record
SUB_BYTES = 0x3C              # the bytes cleared
SEND = 0x58F8F0               # quest_npc_intro_block_send, at [sub+0]
HANDLER = 0x58F870             # the +0xcc slot
TABLE = 0x7361F8              # the record-id pairs at the +0xdc slot
KIND = 0x2A                   # the +0xe0 slot
CLEARER = 0x58F9B0            # the +0xe8 stub
NULLER = 0x58F9C0             # the +0xec stub
LIMIT = 200_000

MUTATIONS = (
    "sub_object_offset_wrong",  # the clear starts four bytes below +0xa0
    "sub_object_size_wrong",    # the clear covers 0x38 bytes
    "clear_value_wrong",        # the clear fills with 1
    "clear_missed",             # the sub-object is not cleared
    "send_pointer_wrong",       # +0xa0 gets an address past quest_npc_line_mode_send
    "handler_slot_wrong",       # +0xcc gets an address past the handler
    "data_table_wrong",         # +0xdc gets an address below the pair table
    "flag_a_wrong",             # the byte at +0xa goes out as 0
    "flag_b_wrong",             # the byte at +0xb goes out as 1
    "flag_c_wrong",             # the byte at +0xc goes out as 1
    "counter_wrong",            # the dword at +0x18 goes out as 1
    "kind_wrong",               # +0xe0 gets 0x2b
    "slot_e8_wrong",            # +0xe8 gets the +0xec stub
    "slot_ec_missed",           # +0xec is left as it came
    "extra_write",              # a dword at +0x20 the disassembly does not show
)

Case = namedtuple("Case", "image")


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.record = machine.alloc(SIZE)
        machine.hook(CLEAR, self.on_clear, 0)

    def on_clear(self, current):
        destination, value, count = current.arg(0), current.arg(1), current.arg(2)
        self.events.append(("clear", destination, value, count))
        current.mu.mem_write(destination, bytes([value & 0xFF]) * count)
        return destination

    def run(self, case):
        machine = self.machine
        machine.mu.mem_write(self.record, case.image)
        self.events = []
        answer = machine.call(ADDR, ecx=self.record, limit=LIMIT)
        return answer, list(self.events), machine.read(self.record, SIZE)


def put(image, offset, value, width):
    image[offset:offset + width] = (value & ((1 << (8 * width)) - 1)).to_bytes(width, "little")


def model(case, mutation):
    """What the call leaves, from the case's image alone. Returns (answer, events, image)."""
    image = bytearray(case.image)
    events = []
    sub = SUB + 4 if mutation == "sub_object_offset_wrong" else SUB
    base = model.record
    if mutation != "clear_missed":
        count = 0x38 if mutation == "sub_object_size_wrong" else SUB_BYTES
        value = 1 if mutation == "clear_value_wrong" else 0
        events.append(("clear", base + sub, value, count))
        image[sub:sub + count] = bytes([value]) * count

    put(image, sub, SEND + 0x10 if mutation == "send_pointer_wrong" else SEND, 4)
    put(image, 0xCC, HANDLER + 4 if mutation == "handler_slot_wrong" else HANDLER, 4)
    put(image, 0xDC, TABLE - 4 if mutation == "data_table_wrong" else TABLE, 4)
    put(image, 0xA, 0 if mutation == "flag_a_wrong" else 1, 1)
    put(image, 0xB, 1 if mutation == "flag_b_wrong" else 0, 1)
    put(image, 0xC, 1 if mutation == "flag_c_wrong" else 0, 1)
    put(image, 0x18, 1 if mutation == "counter_wrong" else 0, 4)
    put(image, 0xE0, KIND + 1 if mutation == "kind_wrong" else KIND, 4)
    put(image, 0xE8, NULLER if mutation == "slot_e8_wrong" else CLEARER, 4)
    if mutation != "slot_ec_missed":
        put(image, 0xEC, NULLER, 4)
    if mutation == "extra_write":
        put(image, 0x20, CLEARER, 4)
    return base + sub, events, bytes(image)


def compare(number, case, got, want):
    """got is (answer, events, image) from the real code, want the model's."""
    if got[1] != want[1]:
        raise SystemExit(f"case {number}: clear log {got[1]}, want {want[1]}")
    if got[0] != want[0]:
        raise SystemExit(f"case {number}: answer {got[0]:#x}, want {want[0]:#x}")
    for offset, (a, b) in enumerate(zip(got[2], want[2])):
        if a != b:
            raise SystemExit(f"case {number}: record +{offset:#x} reads {a:#x}, want {b:#x}")


def fixed_cases():
    """The shapes that pin each claim, so `--count 1` proves the same ground."""
    return [
        Case(bytes(SIZE)),
        Case(b"\xFF" * SIZE),
        Case(bytes((i * 7 + 3) & 0xFF for i in range(SIZE))),
        Case(bytes(range(0x40)) * 4),
        Case(bytes([0xA0, 0xB0]) * (SIZE // 2)),
    ]


def random_cases(rng, n):
    """Records that start out as noise, so any byte the constructor leaves alone
    or touches by accident reads differently from the model."""
    return [Case(bytes(rng.getrandbits(8) for _ in range(SIZE))) for _ in range(n)]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261213)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0 (the fixed cases always run)")

    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    rig = Rig(emu.Emu(str(exe)))
    model.record = rig.record
    rng = random.Random(args.seed)
    cases = list(fixed_cases()) + random_cases(rng, args.count - len(fixed_cases()))

    def check(number, case, mutation):
        want = model(case, mutation)
        got = rig.run(case)
        compare(number, case, got, want)

    for number, case in enumerate(cases):
        check(number, case, None)
    print(f"ok: {len(cases)} cases for FUN_{ADDR:08x} (quest_intro_record_construct)")

    if args.mutation_check:
        caught = 0
        for mutation in MUTATIONS:
            bad = None
            for number, case in enumerate(cases):
                try:
                    check(number, case, mutation)
                except SystemExit as err:
                    bad = str(err)
                    break
            if bad is None:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            caught += 1
            print(f"caught FUN_{ADDR:08x}.{mutation}: {bad}")
        print(f"ok: {caught} mutations caught for FUN_{ADDR:08x}")


if __name__ == "__main__":
    main()