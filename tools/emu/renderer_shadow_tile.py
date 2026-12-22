# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's renderer shadow-tile thunk FUN_004f6980 against a model
written from its disassembly.

Run: cd tools/emu && ./.venv/bin/python renderer_shadow_tile.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 004f6980

    004f6980  PUSH EBP                       ; stdcall, five stack words (RET 0x14)
    004f6981  MOV EBP,ESP
    004f6983  MOV EAX,dword ptr [EBP + 0x18] ; arg 5
    004f6986  MOV ECX,dword ptr [EBP + 0x14] ; arg 4
    004f6989  MOV EDX,dword ptr [EBP + 0x10] ; arg 3
    004f698c  PUSH EAX                       ; arg 5 goes in first, so arg 3 ends up nearest
    004f698d  MOV EAX,[0x007c8cc0]           ; the driver table
    004f6992  MOV EAX,dword ptr [EAX + 0xa4] ; its shadow-tile entry
    004f6998  PUSH ECX                       ; arg 4
    004f6999  MOV ECX,dword ptr [EBP + 0x8]  ; arg 1
    004f699c  PUSH EDX                       ; arg 3
    004f699d  MOV EDX,dword ptr [EBP + 0xc]  ; arg 2
    004f69a0  CALL EAX
    004f69a2  POP EBP
    004f69a3  RET 0x14

(`Disasm 004F6980..004F6A00`, 35 bytes, read on 2026-12-21.) The entry at `+0xa4` of
the table DAT_007c8cc0 names is the driver's shadow-tile draw: video-drivers.md:209
and names.tsv:1633 give this slot as such, and the game-side function behind it,
FUN_00512f90 (`Disasm 00513060..005130A0`), ends `RET 0xc`, so the driver takes its
three stack words with it and this thunk pops only its own frame. dt1.md:115 records
that these wrappers forward a cell's screen coordinates unchanged; nothing here adds
a tile-block minimum or a Y adjustment, and EAX is whatever the slot answered — the
thunk keeps it.

`XrefsTo 004f6980` lists two sites, both in `FUN_004df510`: 0x4df5bf and 0x4df5e0.

A case lays out five argument words, points DAT_007c8cc0 at a driver table whose four
entries around `+0xa4` each answer for their own slot, and calls with those words. The
observables are what the slot saw (ECX, EDX and its three stack words), which entry
ran, EAX at this thunk's `RET`, ECX/EDX after it, EBP restored to the caller's, ESP
and EIP == emu.RET_MAGIC, plus every byte of the driver table. `--mutation-check`
plants one defect at a time in the model: `slot_offset_up`, `first_arg_dropped`,
`second_arg_is_the_third`, `pushed_args_reversed`, `fifth_arg_is_the_first`,
`answers_one` and `ebp_not_restored`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBP, UC_X86_REG_EBX, UC_X86_REG_ECX,
                               UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESI,
                               UC_X86_REG_EDI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4F6980
DRIVER_TABLE = 0x7C8CC0             # DAT_007c8cc0, the renderer's table of driver entries
SLOT_OFF = 0xA4                     # its shadow-tile entry, [EAX + 0xa4]
NEIGHBOURS = (0x9C, 0xA0, 0xA4, 0xA8)   # the three slots either side, each answers for itself
TABLE_SIZE = 0xB0
ARGS = 5                            # RET 0x14
SLOT_RETURN = 0x1234ABCD            # what a slot answers; the thunk keeps it in EAX

MASK32 = 0xFFFFFFFF
SP_TOP = emu.STACK + emu.STACK_SIZE - 0x1000   # where emu.Emu.call starts


def fill(size, step):
    """The bytes a block holds: enough that any write shows."""
    return bytearray((step + 0x23 * offset) & 0xFF for offset in range(size))


class Case:
    """Five argument words; each is distinct inside a case so a swapped pair shows."""

    def __init__(self, values):
        self.values = tuple(value & MASK32 for value in values)

    def __repr__(self):
        return "(" + ", ".join(f"{value:#x}" for value in self.values) + ")"


def fixed_cases():
    """Five distinct words each time, then the shapes a coordinate can take: zero, one,
    a screen edge, a signed-negative value and every word equal."""
    return (
        Case((0x11111111, 0x22222222, 0x33333333, 0x44444444, 0x55555555)),
        Case((0, 1, 2, 3, 4)),
        Case((0xFFFFFFFF, 0xFFFFFFFE, 0x80000000, 0x7FFFFFFF, 0)),
        Case((640, 480, 0, 0, MASK32)),
        Case((7, 7, 7, 7, 7)),
        Case((0xDEADBEEF, 0xCAFEF00D, 0, 0x1F, 0x20)),
    )


def random_case(rng):
    """Words drawn from the values a screen coordinate or a size takes, so a pair of
    arguments that differ by one byte still separates."""
    pool = (0, 1, 2, 0x7FFFFFFF, MASK32, 0x80000000, 640, 480, 0xDEADBEEF)
    values = tuple(rng.choice(pool + (rng.getrandbits(32),)) for _ in range(ARGS))
    if len(set(values)) < ARGS:                  # keep the words distinct inside a case
        seen = set()
        for index, value in enumerate(values):
            while value in seen:
                value = (value + 1) & MASK32
            values = values[:index] + (value,) + values[index + 1:]
            seen.add(value)
    return Case(values)


class Rig:
    """One emulator; the driver table points at slots that answer for their own offset."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.seen = []                     # what the slot ran saw, this case only
        self.entries = {}                  # table offset -> the stub address standing there
        self.table = self.machine.alloc(TABLE_SIZE + 16)
        self.machine.mu.mem_write(self.table, bytes(fill(TABLE_SIZE, 0x5B)))
        for offset in NEIGHBOURS:
            self.install(offset)
        self.machine.w32(DRIVER_TABLE, self.table)

    def install(self, offset):
        """Put a slot at one entry of the table; it answers for its own offset and pops
        the three words the driver's own RET 0xc would have taken."""
        machine = self.machine
        address = emu.STUB + 16 * (len(machine.slots) + 1)
        machine.slots[address] = (f"slot_{offset:x}", lambda e: (self.hit(offset, e), ARGS - 2))
        self.entries[offset] = address
        machine.w32(self.table + offset, address)

    def hit(self, offset, machine):
        """A driver entry ran: record which one and what it was handed."""
        base = machine.mu.reg_read(UC_X86_REG_ESP) + 4
        words = tuple(machine.r32(base + 4 * index) for index in range(ARGS - 2))
        self.seen.append((offset, machine.mu.reg_read(UC_X86_REG_ECX),
                          machine.mu.reg_read(UC_X86_REG_EDX), words))
        return SLOT_RETURN

    def run(self, case):
        """Call the thunk on five argument words and report what the run left behind."""
        machine = self.machine
        self.seen.clear()
        returned = machine.call(FUNC, *case.values, limit=1000)
        read = machine.mu.reg_read
        return {
            "table": self.table,
            "entries": dict(self.entries),
            "calls": tuple(self.seen),
            "eax": returned,
            "ecx": read(UC_X86_REG_ECX),
            "edx": read(UC_X86_REG_EDX),
            "ebx": read(UC_X86_REG_EBX),
            "esi": read(UC_X86_REG_ESI),
            "edi": read(UC_X86_REG_EDI),
            "ebp": read(UC_X86_REG_EBP),
            "esp": read(UC_X86_REG_ESP),
            "eip": read(UC_X86_REG_EIP),
            "bytes": bytes(machine.read(self.table, TABLE_SIZE)),
        }


def model(case, got, mutation=None):
    """What the thunk forwards to its slot and what it leaves behind: ECX and EDX carry
    args 1 and 2, the three pushed words are args 3, 4 and 5 in that order."""
    first, second, third, fourth, fifth = case.values
    if mutation == "first_arg_dropped":
        first = 0
    elif mutation == "second_arg_is_the_third":         # EDX from [EBP + 0x10]
        second = third
    pushed = (third, fourth, fifth)
    if mutation == "pushed_args_reversed":              # arg 5 pushed first
        pushed = (fifth, fourth, third)
    elif mutation == "fifth_arg_is_the_first":          # [EBP + 0x8] instead of [EBP + 0x18]
        pushed = (third, fourth, first)

    block = bytearray(fill(TABLE_SIZE, 0x5B))
    answer = SLOT_RETURN if mutation != "answers_one" else 1
    for offset in NEIGHBOURS:
        block[offset:offset + 4] = (got["entries"][offset] & MASK32).to_bytes(4, "little")
    entry = SLOT_OFF
    if mutation == "slot_offset_up":                   # +0xa8, the next entry along
        entry = SLOT_OFF + 4
    elif mutation == "slot_offset_down":               # +0xa0, the one before it
        entry = SLOT_OFF - 4
    return {
        "table": got["table"],
        "calls": ((entry, first, second, pushed),),
        "eax": answer & MASK32,
        "ecx": first,                                   # the thunk leaves args 1 and 2 there
        "edx": second,
        "ebx": 0,
        "esi": 0,
        "edi": 0,
        "ebp": SP_TOP - 8 if mutation == "ebp_not_restored" else 0,
        "esp": SP_TOP,
        "eip": emu.RET_MAGIC,
        "bytes": bytes(block),
    }


MUTATIONS = (
    "slot_offset_down", "slot_offset_up", "first_arg_dropped", "second_arg_is_the_third",
    "pushed_args_reversed", "fifth_arg_is_the_first", "answers_one", "ebp_not_restored",
)

KEYS = ("calls", "eax", "ecx", "edx", "ebx", "esi", "edi", "ebp", "esp", "eip", "bytes")


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, got, mutation)
        for key in KEYS:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} renderer_shadow_tile")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()