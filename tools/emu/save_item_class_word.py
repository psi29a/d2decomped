# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's item slot store FUN_004C1C20 (save_item_class_word),
against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python save_item_class_word.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004C1C20

    004c1c20  PUSH EAX                   ; the item unit, as FUN_00629fe0's argument
    004c1c21  CALL 0x00629fe0            ; the item row's +0xc0 short mapping (items-common-trace.md)
    004c1c26  CMP BL,0x4
    004c1c29  MOVZX EAX,AX               ; the answer's low word only
    004c1c2c  JNZ 0x004c1c35
    004c1c2e  MOV [0x007c78a8],AX
    004c1c34  RET
    004c1c35  CMP BL,0x5
    004c1c38  JNZ 0x004c1c40
    004c1c3a  MOV [0x007c78ac],AX
    004c1c40  RET

(`Disasm 004C1C20..004C1C50`, 33 bytes, no argument of its own.) Slot 4 stores
the truncated answer to the word at `DAT_007c78a8` and slot 5 to the one at
`DAT_007c78ac`; a third slot reaches neither store and returns with EAX holding
the truncated answer. The pushed item unit is `FUN_00629fe0`'s own argument: that
callee ends in `RET 4` (`Disasm 00629fe0..0062a120`), so the `RET` here sees a
clean stack.

Five call sites (`XrefsTo 004c1c20`, 2026-12-21): 0x4c2ff6, 0x4c3321, 0x4c373d,
0x4c3ad6 and 0x4c4f73. Two take the slot byte out of a structure first —
`MOV BL,[EDX+0x11]` before 0x4c373d and `MOV BL,[EBP-0x13]` before 0x4c2ff6 — so
the slot is data, not a constant. What reads the two words back is not in the
image: `XrefsTo 007c78a8` and `XrefsTo 007c78ac` each list six writes
(`0x4c1c2e`, `0x4c1e32`, `0x4c31ad`, `0x4c34bd`, `0x4c48f5`, `0x4c4ec9`) and no
read. collision.md's batch-25 entry names this function and leaves its readers
untraced.

A case picks one of four item blocks, a slot byte for BL, an answer for the
hooked class-id callee and four dwords to seed the window around `DAT_007c78a8`
with. The observables are the arguments of every call that reached the hooked
callee, those four words after the run, EAX, EBX, ECX and EDX at the `RET`, ESP
and EIP == emu.RET_MAGIC.

`--mutation-check` plants one defect at a time in the model and requires each of
them to be caught.  d2d has no counterpart yet; `FUN_004c1e30` clears the same
two words (`source-leaf-routines.md`:116).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX
from unicorn.x86_const import UC_X86_REG_ESP, UC_X86_REG_EIP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4C1C20
CLASS_ID = 0x629FE0                     # the item row's +0xc0 short mapping, RET 4
WORD_LOW, WORD_HIGH = 0x7C78A8, 0x7C78AC        # slot 4's and slot 5's words
WINDOW_BASE, WINDOW_SIZE = 0x7C78A4, 16         # a guard word on each side of them
CALL_LIMIT = 1000
SP_TOP = emu.STACK + emu.STACK_SIZE - 0x1000    # where emu.Emu.call starts


class Rig:
    """One emulator; the class-id answer, the slot and the window vary per case."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.items = [self.machine.alloc(0x40) for _ in range(4)]
        self.events = []
        self.answer = 0
        self.machine.hook(CLASS_ID, self.class_id, 1)

    def class_id(self, machine):
        self.events.append(machine.arg(0))
        return self.answer

    def run(self, item, slot, answer, window_words):
        """Seed the four words, call FUN_004C1C20 with the item in EAX and `slot`
        in BL, and report everything the run can be seen to have changed."""
        machine = self.machine
        self.events.clear()
        self.answer = answer
        for index, word in enumerate(window_words):
            machine.w32(WINDOW_BASE + 4 * index, word)
        returned = machine.call(FUNC, regs={"eax": item, "ebx": slot}, limit=CALL_LIMIT)
        return {
            "calls": tuple(self.events),
            "memory": bytes(machine.read(WINDOW_BASE, WINDOW_SIZE)),
            "eax": returned,
            "ebx": machine.mu.reg_read(UC_X86_REG_EBX),
            "ecx": machine.mu.reg_read(UC_X86_REG_ECX),
            "edx": machine.mu.reg_read(UC_X86_REG_EDX),
            "esp": machine.mu.reg_read(UC_X86_REG_ESP),
            "eip": machine.mu.reg_read(UC_X86_REG_EIP),
        }


def fixed_cases():
    """Slot 4 and slot 5 with answers whose halves disagree, so a truncated store
    and a wide one differ; a third slot that stores nothing; and an answer only
    its low byte or only its second byte would show."""
    return [
        (0, 4, 0x00001234, (0xDEAD0000, 0xBEEF0000, 0xCAFE0000, 0xFACE0000)),
        (1, 5, 0xABCD0000, (0x11111111, 0x22222222, 0x33333333, 0x44444444)),
        (2, 4, 0xFFFF00FF, (0x55555555, 0xAAAAAAAA, 0x5A5A5A5A, 0xC9C9C9C9)),
        (3, 5, 0x00005A00, (0x0F0F0F0F, 0xF0F0F0F0, 0x01234567, 0x76543210)),
        (0, 0, 0x0000DEAD, (0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF)),
        (1, 6, 0x12345678, (0x00000000, 0x00000000, 0x00000000, 0x00000000)),
        (2, 0xFF, 0x00000001, (0x80000000, 0x00000001, 0x00008000, 0x01000000)),
        (3, 3, 0xFEEDFACE, (0x01020304, 0x05060708, 0x090A0B0C, 0x0D0E0F10)),
    ]


def random_case(rng):
    window = tuple(rng.getrandbits(32) for _ in range(4))
    return rng.randrange(4), rng.getrandbits(8), rng.getrandbits(32), window


def model(items, case, mutation=None):
    """What FUN_004C1C20 should do, from the disassembly only."""
    item, slot, answer, window_words = case
    calls = 1
    if slot not in (4, 5):
        calls = 0 if mutation == "no_call_for_other_slots" else 1
    elif mutation == "called_twice":
        calls = 2

    # a store of AX writes two bytes and leaves the word's other half as it was
    target = {4: WORD_LOW, 5: WORD_HIGH}.get(slot)
    if target is None and mutation == "other_slot_clears_low":
        target, value = WORD_LOW, 0
    elif target is not None:
        value = answer & 0xFFFF
    if target is not None:
        if mutation == "stores_swapped":            # the two compares' stores exchanged
            target = WORD_HIGH if target == WORD_LOW else WORD_LOW
        elif mutation == "high_byte_only":
            value = (value >> 8) & 0xFF
        elif mutation == "low_byte_only":
            value &= 0xFF

    window = bytearray()
    for index in range(4):
        window += window_words[index].to_bytes(4, "little")
    if target is not None:
        at = target - WINDOW_BASE
        width = 4 if mutation == "store_wide_dword" else 2      # EAX as MOVZX left it above AX
        written = value.to_bytes(2, "little") + (b"\0\0" if width == 4 else b"")
        window[at:at + width] = written

    result = answer & 0xFFFF if mutation != "answer_not_truncated" else answer
    return {
        "calls": (items[item],) * calls,
        "memory": bytes(window),
        "eax": result,
        "ebx": slot,
        "ecx": 0,
        "edx": 0,
        "esp": SP_TOP + 4 if mutation == "esp_off_by_four" else SP_TOP,
    }


MUTATIONS = (
    "stores_swapped", "store_wide_dword", "other_slot_clears_low", "high_byte_only",
    "low_byte_only", "no_call_for_other_slots", "called_twice", "answer_not_truncated",
    "esp_off_by_four",
)

KEYS = ("calls", "memory", "eax", "ebx", "ecx", "edx", "esp")


def check(rig, items, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(items[case[0]], case[1], case[2], case[3])
        want = model(items, case, mutation)
        for key in KEYS:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case[:3]!r} {key}: "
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
    difference = check(rig, rig.items, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, rig.items, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()