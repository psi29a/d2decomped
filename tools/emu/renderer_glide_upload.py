# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's renderer slot +0xcc forwarder, FUN_004F68B0
(renderer_glide_upload), against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python renderer_glide_upload.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004F68B0

    004f68b0  PUSH EBP
    004f68b3  MOV EAX,[EBP + 0x14]       ; argument 4
    004f68b6  MOV ECX,[EBP + 0x10]       ; argument 3
    004f68b9  MOV EDX,[EBP + 0xc]        ; argument 2
    004f68bc  PUSH EAX
    004f68bd  MOV EAX,[0x007c8cc0]       ; the renderer table (video-drivers.md)
    004f68c2  MOV EAX,[EAX + 0xcc]       ; slot +0xcc
    004f68c8  PUSH ECX
    004f68c9  MOV ECX,[EBP + 0x8]        ; argument 1
    004f68cc  CALL EAX
    004f68ce  POP EBP
    004f68cf  RET 0x10                   ; its own four arguments

(`Disasm 004F68B0..004F68E0`: 31 bytes, `video-drivers.md`:218's row for slot
`+0xcc`, "Not followed".) So the driver entry gets ECX argument 1, EDX argument
2 and two stack words — argument 3 first, then argument 4 — and cleans them
itself: `RET 0x10` here is its own four arguments, and `video-drivers.md`:423
records Glide's entry keeping exactly those two stack words. Its one call site is
`FUN_00475b20` at 0x475b37 (`XrefsTo 004f68b0`, 2026-12-21), which pushes
`0x7a8a50`, `0x7b0e68` and two words of the list at `DAT_007b5668`
(`Disasm 00475B20..00475B60`).

A case picks one of two fake driver tables — each with a distinguishable
entry at `+0xcc`, neighbours `+0xc8` and `+0xd0` included, so a slot read from
the wrong offset shows — gives four arguments and calls the function. The
observables are what every entry that ran saw (its own address, ECX, EDX and
both stack words), the dwords around `DAT_007c8cc0`, the entries' neighbourhood
in the table, EAX (the pointer this function loads), EBX, ECX, EDX and EBP at
the `RET`, ESP and EIP == emu.RET_MAGIC. A null renderer table faults: the
emulator has no page at address 0, so `[0 + 0xcc]` cannot be read.

`--mutation-check` plants one defect at a time in the model and requires each of
them to be caught.  d2d has no counterpart; the GDI and DirectDraw tables' own
`+0xcc` entries are `ret 8` stubs (`video-drivers.md`).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EBX, UC_X86_REG_EBP, UC_X86_REG_ECX
from unicorn.x86_const import UC_X86_REG_EDX, UC_X86_REG_ESP, UC_X86_REG_EIP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4F68B0
RENDERER = 0x7C8CC0                     # DAT_007c8cc0, the renderer table pointer
SLOT = 0xCC                             # the slot this thunk calls
TABLE_SLOTS = (0xC4, 0xC8, SLOT, 0xD0)  # every slot the window covers, each with its own entry
ENTRY_CLEANUP = 8                       # "ret 8": a driver entry pops its own two words
TABLE_SIZE = 0xE0
GLOBALS_BASE, GLOBALS_WORDS = 0x7C8CB8, 6       # three dwords either side of the pointer
CALL_LIMIT = 1000
SP_TOP = emu.STACK + emu.STACK_SIZE - 0x1000    # where emu.Emu.call starts


class Rig:
    """One emulator; two fake driver tables, each with its own entries."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.tables = []
        for _ in range(2):
            table = self.machine.alloc(TABLE_SIZE + 64)
            slots = {}
            for offset in TABLE_SLOTS:
                entry = self.machine.alloc(16)
                self.machine.mu.mem_write(entry, b"\xc2" + ENTRY_CLEANUP.to_bytes(2, "little"))
                self.machine.mu.mem_write(table + offset, entry.to_bytes(4, "little"))
                slots[offset] = entry
                self.machine.mu.hook_add(emu.UC_HOOK_CODE, self.recorder(entry),
                                         begin=entry, end=entry)
            self.tables.append((table, slots))
        self.events = []
        self.globals = tuple(self.machine.r32(GLOBALS_BASE + 4 * index) for index in range(GLOBALS_WORDS))

    def recorder(self, entry):
        """Unicorn calls this with the emulator itself, before the entry's RET."""
        def record(machine, _address, _size, _user):
            read = machine.reg_read
            stack = read(UC_X86_REG_ESP) + 4
            words = tuple(self.machine.r32(stack + 4 * index) for index in range(2))
            self.events.append((entry, read(UC_X86_REG_ECX), read(UC_X86_REG_EDX)) + words)
        return record

    def run(self, table_index, arguments):
        """Point DAT_007c8cc0 at the chosen fake table, call FUN_004F68B0 with
        `arguments` on the stack, and report what the run changed."""
        machine = self.machine
        self.events.clear()
        table = self.tables[table_index][0]
        machine.w32(RENDERER, table)
        returned = machine.call(FUNC, *arguments, limit=CALL_LIMIT)
        return {
            "calls": tuple(self.events),
            "globals": tuple(machine.r32(GLOBALS_BASE + 4 * index) for index in range(GLOBALS_WORDS)),
            "table": bytes(machine.read(table + TABLE_SLOTS[0], len(TABLE_SLOTS) * 4)),
            "eax": returned,
            "ebx": machine.mu.reg_read(UC_X86_REG_EBX),
            "ecx": machine.mu.reg_read(UC_X86_REG_ECX),
            "edx": machine.mu.reg_read(UC_X86_REG_EDX),
            "ebp": machine.mu.reg_read(UC_X86_REG_EBP),
            "esp": machine.mu.reg_read(UC_X86_REG_ESP),
            "eip": machine.mu.reg_read(UC_X86_REG_EIP),
        }


def fixed_cases():
    """Four arguments whose values differ, one case per table, and the ones the
    real caller passes' shapes: zeroed words and pointers in both registers."""
    return [
        (0, 4, 5, 6, 7),
        (1, 8, 9, 10, 11),
        (0, 0, 0, 0, 0),
        (1, 0x007A8A50, 0x007B0E68, 0x007C8CB8, 0xDEADBEEF),
        (0, 0xFFFFFFFF, 0x1, 0xFF, 0x10000),
        (1, 0x12345, 0x6789ABC, 0xABCDEF0, 0x1),
    ]


def random_case(rng):
    return (rng.randrange(2),) + tuple(rng.getrandbits(32) for _ in range(4))


def model(rig, case, mutation=None):
    """What FUN_004F68B0 should do, from the disassembly only."""
    table_index, first, second, third, fourth = case
    slots = rig.tables[table_index][1]
    claimed_slot = {"wrong_slot_low": 0xC8, "wrong_slot_high": 0xD0}.get(mutation, SLOT)
    entry = slots[claimed_slot]

    registers = (first, second)
    stack_words = (third, fourth)
    if mutation == "register_args_swapped":
        registers = registers[::-1]
    elif mutation == "ecx_from_the_third_argument":
        registers = (third, second)
    elif mutation == "stack_words_swapped":
        stack_words = stack_words[::-1]

    table = bytearray()
    for offset in TABLE_SLOTS:
        value = 0 if mutation == "table_slot_zeroed" and offset == SLOT else slots[offset]
        table += value.to_bytes(4, "little")

    # the harness points DAT_007c8cc0 at this case's table; the thunk writes no global
    globals_words = list(rig.globals)
    globals_words[(RENDERER - GLOBALS_BASE) // 4] = rig.tables[table_index][0]
    if mutation == "renderer_pointer_cleared":
        globals_words[(RENDERER - GLOBALS_BASE) // 4] = 0

    return {
        "calls": ((entry,) + registers + stack_words,),
        "globals": tuple(globals_words),
        "table": bytes(table),
        "eax": 0 if mutation == "eax_zero_at_return" else entry,
        "ebx": 0,
        "ecx": registers[0],
        "edx": registers[1],
        "ebp": 0,
        # emu.Emu.call leaves the return word and every argument below SP_TOP
        "esp": SP_TOP - 4 * len(case) + 4 + (0x10 if mutation != "ret_cleans_eight" else 8),
    }


MUTATIONS = (
    "wrong_slot_low", "wrong_slot_high", "register_args_swapped", "ecx_from_the_third_argument",
    "stack_words_swapped", "table_slot_zeroed", "renderer_pointer_cleared",
    "eax_zero_at_return", "ret_cleans_eight",
)

KEYS = ("calls", "globals", "table", "eax", "ebx", "ecx", "edx", "ebp", "esp")


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case[0], case[1:])
        want = model(rig, case, mutation)
        for key in KEYS:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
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
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()