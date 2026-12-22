# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's renderer wall-tile forwarder FUN_004f6950 against a model
written from its disassembly.

Run: cd tools/emu && ./.venv/bin/python renderer_wall_tile.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 004f6950

    004f6950  PUSH EBP
    004f6951  MOV EBP,ESP
    004f6953  MOV EAX,dword ptr [EBP + 0x1c]      ; its word 6
    004f6956  MOV ECX,dword ptr [EBP + 0x18]      ; its word 5
    004f6959  MOV EDX,dword ptr [EBP + 0x14]      ; its word 4
    004f695c  PUSH EAX                            ; word 6 on the slot's stack
    004f695d  MOV EAX,dword ptr [EBP + 0x10]      ; its word 3
    004f6960  PUSH ECX                            ; word 5
    004f6961  MOV ECX,dword ptr [EBP + 0x8]       ; its word 1 becomes the slot's this
    004f6964  PUSH EDX                            ; word 4
    004f6965  MOV EDX,dword ptr [EBP + 0xc]       ; its word 2 becomes a register argument
    004f6968  PUSH EAX                            ; word 3, so it is the first stack word
    004f6969  MOV EAX,[0x007c8cc0]                ; the renderer table
    004f696e  MOV EAX,dword ptr [EAX + 0xa0]      ; the wall-tile slot
    004f6974  CALL EAX
    004f6976  POP EBP
    004f6977  RET 0x18

(`Disasm 004F6950..004F6A20`, 208 bytes, read on 2026-12-21; the function ends at the
`RET 0x18` and 0x4f6980 starts the shadow-tile forwarder.) Six stdcall words in, a member
call out: word 1 in ECX as the object, word 2 in EDX, then words 3 to 6 pushed in that
order so word 3 is the slot's first stack argument. Nothing else happens and no test is
made: `DAT_007c8cc0` is read, its +0xa0 called, whatever EAX answers comes back through
this function's own `RET`. The wrapper pops only its own six words; what the pushed four
cost is the slot's business.

gdi-driver.md:161 and names.tsv:1632 put this slot at the wall-tile draw (`FUN_005130a0`
in DirectDraw, `FUN_006c93a0` in GDI, which returns 1 when it drew a block). The three
callers are the wall passes: `XrefsTo 004f6950` lists 0x4df3bc in `FUN_004df1c0`,
0x4def33 in `FUN_004dedf0` and 0x4df170 in `FUN_004def80`; the last site of those three
(0x4def21 to 0x4def33, `Disasm 004DEEF0..004DEF50`) pushes screen coordinates and a tile
record pointer, with word 6 taken from [block + 0x18].

A case lays out six words and calls with them. The rig plants a table at DAT_007c8cc0
whose +0xa0 and +0xa4 both point at hookable addresses, pre-filled with a pattern so any
write shows, so a forwarder that reads the wrong slot is visible. The observables are the
words each hook saw with the ECX and EDX it was entered in, EAX at this function's `RET`
(the slot's answer), ESP there (both frames balanced), EBP, EBX/ESI/EDI, EIP ==
emu.RET_MAGIC and every byte of the table. `--mutation-check` plants one defect at a time
in the model: `this_and_second_swapped`, `second_from_third_word`, `pushed_in_reverse`,
`object_pushed_too`, `wrong_slot`, `answer_lost`, `ret_pops_a_word_less` and
`frame_not_popped`.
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
FUNC = 0x4F6950
RENDERER = 0x7C8CC0                 # DAT_007c8cc0, the renderer table pointer
WALL_SLOT_OFF = 0xA0                # the slot this forwarder calls
NEIGHBOUR_SLOT_OFF = 0xA4           # the shadow-tile slot next door
ARG_COUNT = 6                       # six stdcall words in (RET 0x18)
TWO_REGISTER_WORDS = 2       # words 1 and 2 go in ECX and EDX, the other four are pushed
PUSHED = 4                          # of them go on the slot's stack
TABLE_SIZE = 0xC0                   # enough to cover both slots, pattern-filled

MASK32 = 0xFFFFFFFF
INCOMING_EAX = 0x0DD4BEEF           # a caller's EAX
SLOT_ANSWER = 0x5A5A0001            # what the hooked slot answers
SP_TOP = emu.STACK + emu.STACK_SIZE - 0x1000   # where emu.Emu.call starts


def fill(size, step):
    """The bytes a block holds before its own slots: enough that any write shows."""
    return bytearray((step + 0x1F * offset) & 0xFF for offset in range(size))


class Rig:
    """One emulator with both neighbouring slots hooked; the table is planted per case."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        self.table = machine.alloc(TABLE_SIZE + 16)
        self.wall_target = machine.alloc(0x10)
        self.neighbour_target = machine.alloc(0x10)
        self.seen = ()
        # The slot pops the four words it was handed, as gdi-driver.md:161's wall draw does.
        machine.hook(self.wall_target, lambda current: self.on_call(current, "a0"), PUSHED)
        machine.hook(self.neighbour_target, lambda current: self.on_call(current, "a4"), PUSHED)

    def on_call(self, machine, name):
        """Record which slot ran, with the object it was entered in, that register and
        the words behind the return address."""
        words = tuple(machine.arg(word) for word in range(PUSHED))
        self.seen += ((name, machine.mu.reg_read(UC_X86_REG_ECX),
                       machine.mu.reg_read(UC_X86_REG_EDX), words),)
        return SLOT_ANSWER

    def plant(self):
        """A fresh table holding both slots' targets, pattern-filled around them."""
        table = bytearray(fill(TABLE_SIZE, 0x2A))
        table[WALL_SLOT_OFF:WALL_SLOT_OFF + 4] = self.wall_target.to_bytes(4, "little")
        table[NEIGHBOUR_SLOT_OFF:NEIGHBOUR_SLOT_OFF + 4] = (
            self.neighbour_target.to_bytes(4, "little"))
        self.machine.mu.mem_write(self.table, bytes(table))
        self.machine.w32(RENDERER, self.table)
        return bytes(table)

    def run(self, case):
        """Plant the table and call FUN_004f6950 with the case's six words."""
        machine = self.machine
        planted = self.plant()
        self.seen = ()
        returned = machine.call(FUNC, *case, regs={"eax": INCOMING_EAX}, limit=1000)
        read = machine.mu.reg_read
        return {
            "table": self.table,
            "planted": planted,
            "wall_target": self.wall_target,
            "neighbour_target": self.neighbour_target,
            "seen": self.seen,
            "eax": returned,
            "ecx": read(UC_X86_REG_ECX),
            "edx": read(UC_X86_REG_EDX),
            "ebx": read(UC_X86_REG_EBX),
            "esi": read(UC_X86_REG_ESI),
            "edi": read(UC_X86_REG_EDI),
            "ebp": read(UC_X86_REG_EBP),
            "esp": read(UC_X86_REG_ESP),
            "eip": read(UC_X86_REG_EIP),
            "block": bytes(machine.read(self.table, TABLE_SIZE)),
        }


def model(case, got, mutation=None):
    """What the forwarder does: the slot at +0xa0 of DAT_007c8cc0 runs with word 1 as its
    object and word 2 in EDX, words 3 to 6 behind it on the stack; its answer comes back."""
    object_word, second = case[0], case[1]
    pushed = list(case[TWO_REGISTER_WORDS:])          # words 3 to 6, in that order

    if mutation == "this_and_second_swapped":           # the two registers crossed
        object_word, second = second, object_word
    elif mutation == "second_from_third_word":          # a port that skips word 2
        second = case[2]
    if mutation == "pushed_in_reverse":                 # the four behind it in order reversed
        pushed.reverse()
    elif mutation == "object_pushed_too":               # its own object also pushed
        pushed.insert(0, case[0])

    slot = "a4" if mutation == "wrong_slot" else "a0"   # the shadow-tile slot next door

    return {
        "table": got["table"],
        "planted": got["planted"],
        "seen": ((slot, object_word, second, tuple(pushed)),),
        # Whatever the slot answers is this function's answer.
        "eax": INCOMING_EAX if mutation == "answer_lost" else SLOT_ANSWER,
        "ecx": object_word,
        "edx": second,
        "ebx": 0,
        "esi": 0,
        "edi": 0,
        # POP EBP puts the frame back and RET 0x18 cleans the six words. A port that
        # dropped the pop would leave EBP on the frame it built.
        "ebp": (SP_TOP - 4 * (ARG_COUNT + 2) if mutation == "frame_not_popped" else 0),
        "esp": SP_TOP + (4 if mutation == "ret_pops_a_word_less" else 0),
        "eip": emu.RET_MAGIC,
        "block": got["planted"],
    }


MUTATIONS = (
    "this_and_second_swapped", "second_from_third_word", "pushed_in_reverse",
    "object_pushed_too", "wrong_slot", "answer_lost", "ret_pops_a_word_less",
    "frame_not_popped",
)

KEYS = ("seen", "eax", "ecx", "edx", "ebx", "esi", "edi", "ebp", "esp", "eip", "block")


def fixed_cases():
    """Six words in every order that can tell a swap, then the values a wall pass carries:
    screen coordinates, negative ones and nulls."""
    distinct = (0x11, 0xEEEF, 0xC0FFEE, 0xBEEFCAFE, 0x0DEAD, 0x5A5A0001)
    cases = [tuple(distinct), tuple(reversed(distinct))]
    cases += [tuple(distinct[index] for index in order) for order in ((1, 0, 2, 3, 4, 5),
                                                                     (0, 1, 3, 2, 5, 4),
                                                                     (2, 3, 4, 5, 0, 1))]
    cases += [
        (0, 0, 0, 0, 0, 0),                             # a null pass of all six
        (MASK32, MASK32, MASK32, MASK32, MASK32, MASK32),
        (MASK32 - 1, 1, MASK32 - 4095, 4095, 0x80000000, 0x7FFFFFFF),   # negative coords
    ]
    return tuple(cases)


def random_case(rng):
    """Six words that differ from each other by construction: a swap has to show."""
    return tuple((rng.getrandbits(28) | (index << 28)) for index in range(ARG_COUNT))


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
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} renderer_wall_tile")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()