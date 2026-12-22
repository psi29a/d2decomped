# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's level-up event FUN_0045d3b0 against a model written from
its disassembly.

Run: cd tools/emu && ./.venv/bin/python level_up_event.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 0045d3b0

    0045d3b0  PUSH EBP                       ; a record pointer arrives in EAX
    0045d3b1  MOV EBP,ESP
    0045d3b3  SUB ESP,0xc
    0045d3b6  TEST EAX,EAX                   ; a null record does nothing at all
    0045d3b8  JZ 0x0045d3d3
    0045d3ba  MOV ECX,dword ptr [EAX]        ; its first dword, low byte kept
    0045d3bc  MOV EAX,dword ptr [EAX + 0xc]  ; and the word at +0xc, an id
    0045d3bf  MOV byte ptr [EBP - 0xb],CL
    0045d3c2  XOR EDX,EDX                    ; cleared: it is not part of this call
    0045d3c4  LEA ECX,[EBP - 0xc]            ; the three words handed on
    0045d3c7  MOV byte ptr [EBP - 0xc],0x47  ; the event's own code first
    0045d3cb  MOV dword ptr [EBP - 0x9],EAX
    0045d3ce  CALL 0x004c1bc0
    0045d3d3  MOV ESP,EBP
    0045d3d5  POP EBP
    0045d3d6  RET

(`Disasm 0045D3B0..0045D3E0`, 39 bytes, read on 2026-12-21.) The record is a three-word
block plus a word: byte 0 becomes 0x47, byte 1 the low byte of `[record]`, byte 2 is
left as it was found on the stack and never written here, and the dword at +3 is
`[record + 0xc]`. Its callee reads only bytes 1 and 3 — `Disasm 004C1BC0..004C1D00`
has `MOVZX EDX,byte ptr [ECX + 1]`, `MOV ECX,dword ptr [ECX + 0x3]`, then a call to
FUN_00463990 and, when that answers non-zero, FUN_004C1350 — so byte 2 stays dead
stack. net-packets.md:434 and char-panel.md:361 cite this function as the stat-12
level-up event; own-player-level-up.md:173 shows one caller.

`XrefsTo 0045d3b0` lists two sites, both for a unit or record found in EAX: 0x45d4f2
in `FUN_0045d4b0` (the stat packet, own-player-level-up.md) and 0x45d599 in
`FUN_0045d540`.

A case fills the frame region below SP_TOP with a pattern of its own so byte 2 has a
known value to keep, lays out a record block, and calls with that record in EAX. The
observables are what FUN_004c1bc0 saw (its ECX's first eight bytes and EDX), whether
it ran, EAX at this function's `RET`, ECX/EDX after it, EBX/ESI/EDI, EBP restored to
the caller's, ESP, EIP == emu.RET_MAGIC, every byte of the record and the 0x20 bytes
of the frame it used. `--mutation-check` plants one defect at a time in the model:
`guard_on_the_id_word`, `struct_byte_zeroed`, `event_code_wrong`, `byte_one_from_high`,
`unit_word_from_the_wrong_offset`, `edx_left_alone` and `ebp_not_popped`.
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
FUNC = 0x45D3B0
CALLEE = 0x4C1BC0                   # the level-up event's own work
RECORD_SIZE = 0x20                  # what a case lays out
FRAME_VIEW = 0x20                   # the bytes read back after the call
EVENT_CODE = 0x47                   # the byte this function writes at struct +0
STRUCT_OFF = 0x14                   # SP_TOP - STRUCT_OFF: where [EBP - 0xc] lands
RETURN_ADDRESS = 0x45D3D3           # what the CALL at 0x45d3ce pushes for the callee
CALLEE_RETURN = 0xBEEFCAFE          # what the hooked callee answers; EAX keeps it

MASK32 = 0xFFFFFFFF
SP_TOP = emu.STACK + emu.STACK_SIZE - 0x1000   # where emu.Emu.call starts
INCOMING_EDX = 0x99                 # what a case puts in EDX; the function clears it


def frame_bytes(seed):
    """The frame region before the call: a pattern that follows the seed, so a byte the
    function leaves alone still has a value of its own."""
    return bytes(((seed * 0x1F) + 0xA0 + offset) & 0xFF for offset in range(FRAME_VIEW))


class Case:
    """One record block; `None` stands for no record at all, EAX null."""

    def __init__(self, first, ident):
        self.first = None if first is None else first & MASK32
        self.ident = 0 if ident is None else ident & MASK32

    @property
    def has_record(self):
        return self.first is not None

    def __repr__(self):
        if not self.has_record:
            return "record=None"
        return f"[rec]={self.first:#x}, [rec+0xc]={self.ident:#x}"


class Rig:
    """One emulator; FUN_004c1bc0 is hooked and reports the block it was handed."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.seen = []                     # what the callee saw, this case only
        self.machine.hook(CALLEE, self.on_callee, 0)

    def on_callee(self, machine):
        """FUN_004c1bc0: record its ECX block's first eight bytes and EDX."""
        address = machine.mu.reg_read(UC_X86_REG_ECX)
        self.seen.append((bytes(machine.read(address, 8)),
                          machine.mu.reg_read(UC_X86_REG_EDX)))
        return CALLEE_RETURN

    def run(self, case, seed):
        """Lay out the frame and the record, call FUN_0045d3b0 and report what ran."""
        machine = self.machine
        pattern = frame_bytes(seed)
        machine.mu.mem_write(SP_TOP - FRAME_VIEW, pattern)
        block = machine.alloc(RECORD_SIZE + 16)
        machine.mu.mem_write(block, bytes((seed + 0x37 * offset) & 0xFF for offset in range(RECORD_SIZE)))
        if case.first is not None:
            machine.w32(block, case.first)
            machine.w32(block + 0xC, case.ident)

        before = bytes(machine.read(block, RECORD_SIZE))
        self.seen.clear()
        eax = block if case.first is not None else 0
        returned = machine.call(FUNC, regs={"eax": eax, "edx": INCOMING_EDX}, limit=1000)
        read = machine.mu.reg_read
        return {
            "calls": tuple(self.seen),
            "pattern": pattern,
            "record_before": before,
            "record": bytes(machine.read(block, RECORD_SIZE)),
            "frame": bytes(machine.read(SP_TOP - FRAME_VIEW, FRAME_VIEW)),
            "eax": returned,
            "ecx": read(UC_X86_REG_ECX),
            "edx": read(UC_X86_REG_EDX),
            "ebx": read(UC_X86_REG_EBX),
            "esi": read(UC_X86_REG_ESI),
            "edi": read(UC_X86_REG_EDI),
            "ebp": read(UC_X86_REG_EBP),
            "esp": read(UC_X86_REG_ESP),
            "eip": read(UC_X86_REG_EIP),
        }


def model(case, got, mutation=None):
    """What the event does: a null record reaches no callee; otherwise FUN_004c1bc0 is
    called once with 0x47, the record's low byte, the dead byte between them and the
    word at +0xc, EDX cleared."""
    has_record = case.first is not None
    if mutation == "guard_on_the_id_word":               # a port that guards on [rec + 0xc]
        runs = has_record and case.ident != 0
    else:
        runs = has_record

    before = got["record_before"]
    frame = bytearray(got["pattern"])
    start = FRAME_VIEW - STRUCT_OFF                     # where [EBP - 0xc] sits in that view
    frame[FRAME_VIEW - 8:] = (0).to_bytes(4, "little") + emu.RET_MAGIC.to_bytes(4, "little")
    if runs:                                            # the CALL leaves its return address
        frame[FRAME_VIEW - 0x18:FRAME_VIEW - 0x14] = RETURN_ADDRESS.to_bytes(4, "little")
        code = 0x12 if mutation == "event_code_wrong" else EVENT_CODE
        low_byte = (case.first >> 8) & 0xFF if mutation == "byte_one_from_high" else case.first & 0xFF
        word = case.ident
        if mutation == "unit_word_from_the_wrong_offset":  # +8 instead of +0xc
            word = int.from_bytes(before[8:12], "little")
        frame[start] = code
        frame[start + 1] = low_byte
        # frame[start + 2] keeps whatever the stack held; only a port that clears the
        # block first would write it, and the callee never reads it.
        if mutation == "struct_byte_zeroed":
            frame[start + 2] = 0
        frame[start + 3:start + 7] = word.to_bytes(4, "little")

    calls = ((bytes(frame[start:start + 8]),
              INCOMING_EDX if mutation == "edx_left_alone" else 0),) if runs else ()

    return {
        "calls": calls,
        "pattern": got["pattern"],
        "record": before,
        "frame": bytes(frame),
        "eax": CALLEE_RETURN & MASK32 if runs else eax_of(case, mutation),
        # ECX keeps the block's address and EDX is cleared only when the call runs.
        "ecx": SP_TOP - STRUCT_OFF if runs else 0,
        "edx": 0 if runs else INCOMING_EDX,
        "ebx": 0,
        "esi": 0,
        "edi": 0,
        "ebp": SP_TOP - 8 if mutation == "ebp_not_popped" else 0,
        "esp": SP_TOP,
        "eip": emu.RET_MAGIC,
    }


def eax_of(case, mutation):
    """EAX after the call when no callee ran: it keeps what came in."""
    return case.first if case.first is not None else 0


MUTATIONS = (
    "guard_on_the_id_word", "struct_byte_zeroed", "event_code_wrong", "byte_one_from_high",
    "unit_word_from_the_wrong_offset", "edx_left_alone", "ebp_not_popped",
)

KEYS = ("calls", "record", "frame", "eax", "ecx", "edx", "ebx", "esi", "edi", "ebp",
        "esp", "eip")


def fixed_cases():
    """The event's own code in the record's low byte, a record whose id word is null, a
    type byte that differs from its id's low byte, an all-null record and no record."""
    return (
        Case(0x47, 0x11223344),
        Case(0x00005600, 0),                            # a null id word behind a live record
        Case(0xAB, 0x80000000),
        Case(MASK32, MASK32),
        Case(0x0102FF00, 0xDEADBEEF),                   # low byte 0x00, high byte 0xFF
        Case(None, None),                               # no record at all
    )


def random_case(rng):
    if rng.random() < 0.15:
        return Case(None, None)
    first = rng.choice((0x47, 0x00005600, 0xAB, MASK32, rng.getrandbits(8),
                        rng.getrandbits(32)))
    ident = rng.choice((0, 1, 0x80000000, 0xDEADBEEF, rng.getrandbits(32)))
    return Case(first, ident)


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case, seed + number)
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
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} level_up_event")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()