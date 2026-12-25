# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's item message handler FUN_004c1b80 against a model written from its
disassembly.

Run: cd tools/emu && ./.venv/bin/python item_message.py --exe /path/to/game.exe
--mutation-check (no shebang; the sha256 of the exe is checked)

# gaps-runs: 004c1b80

    004c1b80  PUSH EBP
    004c1b81  MOV EBP,ESP
    004c1b83  SUB ECX,0x2                    ; the whole body hangs off ECX reading 2 here
    004c1b86  PUSH ESI
    004c1b87  MOV ESI,EDX                    ; and EDX is a unit pointer
    004c1b89  JNZ 0x004c1bb2                 ; anything else leaves without touching anything
    004c1b8b  MOV EAX,dword ptr [EBP + 0xc]  ; its second stack word
    004c1b8e  PUSH EAX
    004c1b8f  PUSH ESI                       ; and the unit, as that helper's first word
    004c1b90  CALL 0x00624690                ; ECX is 0 by now, EDX still the unit
    004c1b95  TEST ESI,ESI
    004c1b97  JZ 0x004c1bb2                  ; a null unit stops before the flags
    004c1b99  CMP dword ptr [EBP + 0x8],0x0  ; its first stack word is a flag word
    004c1b9d  JZ 0x004c1bab
    004c1b9f  OR dword ptr [ESI + 0xc4],0x2
    004c1ba6  POP ESI
    004c1ba7  POP EBP
    004c1ba8  RET 0x8
    004c1bab  AND dword ptr [ESI + 0xc4],0xfffffffd
    004c1bb2  POP ESI
    004c1bb3  POP EBP
    004c1bb4  RET 0x8

(`Disasm 004C1B80..004C1BC0`, 64 bytes, read on 2026-12-21; the entry ends at the second `RET 0x8` of
0x4c1bb4.) Two stack words behind its own `RET 0x8`, EDX a unit pointer and ECX compared against 2: with
ECX at 2 the helper `FUN_00624690` runs on the unit and the second word (its own listing reads `[ESI]` and
`[ESI + 0x10]` of that first word and ends `RET 0x8`, so it is hooked here), then bit 1 of the unit's
`+0xc4` takes the first word — set for anything nonzero, clear for nothing. A null unit skips the flags but
still reaches the helper. ECX ends as the `SUB` left it and ESI as this function found it; EAX is the
helper's answer when it ran and what came in when it did not.

`XrefsTo 004c1b80` lists one site, the item branch of the unit command dispatch `FUN_00480c10` at
0x480c56 (net-packets.md:71): it reads `[EBP + 8]` as an array and pushes its `+0` and `+4` words, so
this handler's flag word is that array's first word and the helper's second word its second. That path
sets neither ECX nor EDX, so both arrive as the dispatch's caller left them — which of the two reads 2 is
not traced here. names.tsv gains its row with this oracle as `item_message`.

The oracle fills a unit block between two guard bands with that flags word planted at `+0xc4`, then calls
with the block in EDX. Observables: what the hooked helper was given (ECX, EDX and both of its words),
every byte of the unit block before and after the call, EAX, and EBX/ECX/EDX/ESI/EDI/EBP/ESP/EIP.
`--mutation-check` plants one defect at a time in the model: `guard_dropped`, `helper_not_called`,
`helper_arguments_swapped`, `helper_flag_word_in_the_unit_slot`, `helper_second_word_dropped`,
`helper_answer_lost`, `null_unit_writing_flags`, `flags_test_inverted`, `flag_word_tested_is_the_second`,
`bit_offset_wrong`, `write_one_word_higher`, `ecx_left_as_it_came`, `unit_left_in_esi`, `edx_clobbered`,
`ebx_clobbered`, `edi_clobbered`, `ebp_not_restored` and `stack_imbalanced`.

d2d has no counterpart of this handler (not compared).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBP, UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4C1B80                     # item_message: two stack words behind its own RET 0x8
GUARD_ECX = 2                       # the value ECX has to read for the body to run
UNIT_SIZE = 0xD0                    # covers +0xc4 with slack past it
FLAGS_OFF = 0xC4                    # the flags word, bit 1 of which this function writes
FLAG_BIT = 0x2
GUARD = 96                          # a band either side, to catch writes outside the block
HELPER = 0x624690                   # the unit and a word, behind a RET 0x8 of its own
# The registers a caller leaves behind. ESI and EBP are saved and put back by this function.
INCOMING_EAX = 0xD1CE00D1
INCOMING_ESI = 0x5A5A00
INCOMING_EBX = 0x0B1EBAAD
INCOMING_EDI = 0x17EB00D1
INCOMING_EBP = 0x7FFE0000
HELPER_ANSWER = 0xABCD1234          # what a hooked helper leaves in EAX

MASK32 = 0xFFFFFFFF
CALL_LIMIT = 1000
CLOBBERED = 0xC1ABE7                # what a defect claims these registers hold at the end


def mask(value):
    return value & MASK32


class Case:
    """ECX, whether EDX points at a unit, its flags word before the call and the two stack words."""

    def __init__(self, ecx=GUARD_ECX, flags=0x7F, flag_word=1, second_word=0x99, null_unit=False,
                 helper_answer=HELPER_ANSWER):
        self.ecx = mask(ecx)
        self.flags = mask(flags)
        self.flag_word = mask(flag_word)
        self.second_word = mask(second_word)
        self.null_unit = null_unit
        self.helper_answer = mask(helper_answer)

    def __repr__(self):
        unit = "null" if self.null_unit else "a unit"
        return (f"ecx={self.ecx:#x} {unit} flags={self.flags:#x} flag_word={self.flag_word:#x} "
                f"second={self.second_word:#x}")


class Rig:
    """One emulator; the helper is hooked so its two words and its answer can be read off."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.calls = ()
        self.answer = HELPER_ANSWER
        # Two stack words, which its own RET 0x8 pops.
        self.machine.hook(HELPER, lambda current: self.on_helper(current), 2)

    def on_helper(self, machine):
        read = machine.mu.reg_read
        self.calls += (("helper", read(UC_X86_REG_ECX), read(UC_X86_REG_EDX), machine.arg(0),
                        machine.arg(1)),)
        return self.answer

    def run(self, case):
        """Fill a unit block and call with it in EDX; return what was asked, written and left."""
        machine = self.machine
        self.calls = ()
        self.answer = case.helper_answer
        region_size = GUARD * 2 + UNIT_SIZE
        region = machine.alloc(region_size)
        before = block_bytes(case, region_size)
        machine.mu.mem_write(region, before)

        unit = 0 if case.null_unit else region + GUARD
        eax = machine.call(FUNC, case.flag_word, case.second_word, ecx=case.ecx, edx=unit,
                           limit=CALL_LIMIT,
                           regs={"eax": INCOMING_EAX, "ebx": INCOMING_EBX, "esi": INCOMING_ESI,
                                 "edi": INCOMING_EDI, "ebp": INCOMING_EBP})
        read = machine.mu.reg_read
        return {
            "unit": unit,
            "calls": self.calls,
            "before": before,
            "after": bytes(machine.read(region, region_size)),
            "eax": eax,
            "ecx": read(UC_X86_REG_ECX),
            "edx": read(UC_X86_REG_EDX),
            "ebx": read(UC_X86_REG_EBX),
            "esi": read(UC_X86_REG_ESI),
            "edi": read(UC_X86_REG_EDI),
            "ebp": read(UC_X86_REG_EBP),
            "esp": read(UC_X86_REG_ESP),
            "eip": read(UC_X86_REG_EIP),
        }


# Two stack words taken by its own RET 0x8, and none it adds beyond the frame.
ENTRY_SP = emu.STACK + emu.STACK_SIZE - 0x1000
RET_MAGIC_EIP = emu.RET_MAGIC


def block_bytes(case, region_size=GUARD * 2 + UNIT_SIZE):
    """The sentinel-filled region with that case's flags word planted at +0xc4."""
    data = bytearray((0x5B + 0x1F * offset) & 0xFF for offset in range(region_size))
    position = GUARD + FLAGS_OFF
    data[position: position + 4] = case.flags.to_bytes(4, "little")
    return bytes(data)


def runs_body(case, mutation=None):
    """Whether any of it runs at all: only when ECX reads 2."""
    if mutation == "guard_dropped":
        return True
    return case.ecx == GUARD_ECX


def flags_written(case, got, mutation=None):
    """The word bit 1 of which this function writes, or None when it writes nothing."""
    if not runs_body(case, mutation):
        return None
    if case.null_unit and mutation != "null_unit_writing_flags":
        return None
    # The flag word it tests is the first one; a defect can test the second instead.
    nonzero = (case.second_word if mutation == "flag_word_tested_is_the_second" else case.flag_word) != 0
    if mutation == "flags_test_inverted":
        nonzero = not nonzero
    flags = case.flags
    if mutation == "bit_offset_wrong":                     # bit 2 rather than bit 1
        return mask(flags | 4) if nonzero else mask(flags & ~4)
    return mask(flags | FLAG_BIT) if nonzero else mask(flags & ~FLAG_BIT)


def block_after(case, written, mutation=None):
    """That unit block with the flags word as this function leaves it."""
    data = bytearray(block_bytes(case))
    if written is None:
        return bytes(data)
    position = GUARD + FLAGS_OFF                         # the flags word inside the block
    if mutation == "write_one_word_higher":               # and one that writes the next word
        position += 4
    data[position: position + 4] = written.to_bytes(4, "little")
    return bytes(data)


def helper_call(case, got, mutation=None):
    """The record of a call to FUN_00624690: its ECX (the SUB's result), EDX and both its words."""
    first, second = got["unit"], case.second_word
    if mutation == "helper_arguments_swapped":            # the second word first
        first, second = case.second_word, got["unit"]
    elif mutation == "helper_flag_word_in_the_unit_slot":
        first = case.flag_word
    elif mutation == "helper_second_word_dropped":
        second = 0
    ecx = case.ecx if mutation == "ecx_left_as_it_came" else mask(case.ecx - GUARD_ECX)
    return ("helper", ecx, got["unit"], first, second)


def outcome(case, got, mutation=None):
    """What it does: the helper's record with the unit and the second word, that flags word, and the
    registers a caller left behind with ECX holding the SUB's result."""
    body = runs_body(case, mutation)
    written = flags_written(case, got, mutation)

    calls = ()
    if body and mutation != "helper_not_called":
        calls += (helper_call(case, got, mutation),)

    return {
        "calls": calls,
        "before": block_bytes(case),
        "after": block_after(case, written, mutation),
        "eax": case.helper_answer if body and mutation != "helper_answer_lost" else INCOMING_EAX,
        "ecx": mask(case.ecx - GUARD_ECX) if not mutation == "ecx_left_as_it_came" else case.ecx,
        "edx": CLOBBERED if mutation == "edx_clobbered" else got["unit"],
        "ebx": CLOBBERED if mutation == "ebx_clobbered" else INCOMING_EBX,
        "esi": got["unit"] if mutation == "unit_left_in_esi" else INCOMING_ESI,
        "edi": CLOBBERED if mutation == "edi_clobbered" else INCOMING_EDI,
        "ebp": 0 if mutation == "ebp_not_restored" else INCOMING_EBP,
        "esp": ENTRY_SP + (4 if mutation == "stack_imbalanced" else 0),
        "eip": RET_MAGIC_EIP,
    }


MUTATIONS = (
    "guard_dropped", "helper_not_called", "helper_arguments_swapped", "helper_flag_word_in_the_unit_slot",
    "helper_second_word_dropped", "helper_answer_lost", "null_unit_writing_flags", "flags_test_inverted",
    "flag_word_tested_is_the_second", "bit_offset_wrong", "write_one_word_higher", "ecx_left_as_it_came",
    "unit_left_in_esi", "edx_clobbered", "ebx_clobbered", "edi_clobbered", "ebp_not_restored",
    "stack_imbalanced",
)

KEYS = ("calls", "before", "after", "eax", "ecx", "edx", "ebx", "esi", "edi", "ebp", "esp", "eip")


def model(case, got, mutation=None):
    """The expected observables for those arguments and that unit block."""
    want = outcome(case, got, mutation)
    return {key: want[key] for key in KEYS}


def differs(got, want):
    """A one-line report of the first observable that is not what the model expects."""
    for key, expected in want.items():
        found = got.get(key)
        if isinstance(expected, bytes):
            length = min(len(found or b""), len(expected))
            position = next((offset for offset in range(length) if found[offset] != expected[offset]), -1)
            if position < 0 and len(found or b"") != len(expected):
                position = length
            if position >= 0:
                return f"{key} differs at byte {position:#x}"
        elif found != expected:
            return f"{key}: got={found!r} want={expected!r}"
    return None


def fixed_cases():
    """The bit set on a unit whose flags lack it, the same with nothing in the flag word, an ECX one
    more than the guard, a null unit, and words that read as negative."""
    return (
        Case(GUARD_ECX, 0xFD, 0x11, 0x99),               # bit 1 set on a unit whose flags lack it
        Case(GUARD_ECX, 0xFF, 0, 0x99),                  # and cleared, its flag word nothing at all
        Case(GUARD_ECX + 1, 0xFD, 0x11, 0x99),           # ECX one more than the guard
        Case(0, 0xFF, 0x11, 0x99),                       # and an ECX that wraps below it
        Case(GUARD_ECX, 0xFD, 0x80000000, MASK32, null_unit=True),   # no unit at all
        Case(GUARD_ECX, 0xFD, 1, 0x5A5A00),              # the bit already set on a full flags word
        Case(GUARD_ECX, 0x7F, MASK32, 0, helper_answer=INCOMING_EAX),   # its answer as this came in
        Case(1, 0xFF, MASK32, 0),                        # off the guard, a word full of ones
    )


def random_case(rng):
    """An ECX that reads 2 nearly half the time and a flags word with its bit either way."""

    def word():
        return rng.choice((0, 1, 2, MASK32, 0x80000000, rng.getrandbits(32)))

    flags = rng.getrandbits(32) & ~FLAG_BIT if rng.random() < 0.5 else rng.getrandbits(32) | FLAG_BIT
    return Case(rng.choice((GUARD_ECX, GUARD_ECX, rng.getrandbits(32))), mask(flags), word(), word(),
                null_unit=rng.random() < 0.15, helper_answer=word())


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case)
        difference = differs(got, model(case, got, mutation))
        if difference:
            return f"case {number} FUN_{FUNC:08x} inputs={case!r} {difference}"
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
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} item_message")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()