# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's renderer_rect_alpha thunk FUN_004f6340 against a model written from its
disassembly.

Run: cd tools/emu && ./.venv/bin/python renderer_rect_alpha.py --exe /path/to/game.exe
--mutation-check (no shebang; the sha256 of the exe is checked)

# gaps-runs: 004f6340

    004f6340  PUSH EBP
    004f6341  MOV EBP,ESP
    004f6343  MOV ECX,dword ptr [EBP + 0x8]  ; x0, and the driver's own ECX
    004f6346  PUSH ESI
    004f6347  MOV ESI,dword ptr [EBP + 0x10] ; x1
    004f634a  CMP ESI,ECX
    004f634c  JL 0x004f6371                  ; an inverted rectangle draws nothing
    004f634e  MOV EAX,dword ptr [EBP + 0x14] ; y1
    004f6351  MOV EDX,dword ptr [EBP + 0xc]  ; y0, and the driver's own EDX
    004f6354  CMP EAX,EDX
    004f6356  JL 0x004f6371
    004f6358  PUSH EDI
    004f6359  MOV EDI,dword ptr [EBP + 0x1c] ; the alpha byte
    004f635c  PUSH EDI
    004f635d  MOV EDI,dword ptr [EBP + 0x18] ; the fifth word
    004f6360  PUSH EDI
    004f6361  PUSH EAX                       ; y1
    004f6362  MOV EAX,[0x007c8cc0]           ; the driver table
    004f6367  MOV EAX,dword ptr [EAX + 0xbc] ; slot +0xbc, the alpha rectangle
    004f636d  PUSH ESI                       ; x1
    004f636e  CALL EAX
    004f6370  POP EDI                        ; only on that path
    004f6371  POP ESI
    004f6372  POP EBP
    004f6373  RET 0x18

(`Disasm 004F6340..004F63E0`, 160 bytes, read on 2026-12-21; the entry ends at the `RET 0x18` of
0x4f6373 and FUN_004f6380 starts at 0x4f6380.) Six stack words taken by its own `RET 0x18`: a
rectangle's near corner, its far corner, a fifth word and the alpha byte. ECX takes x0 and EDX y0, so
the driver reads the near corner in registers; when x1 < x0 or y1 < y0 signed the thunk returns with
nothing happening, which leaves EAX and EDX holding whatever came in on the first test and y1 and y0 on
the second. Otherwise it calls driver slot +0xbc — `DumpBytes 0x5128b0` reads that implementation as a
four-word callee ending `RET 0x10`, which turns the alpha byte into a draw mode (0xc0 and up solid, 0x80
mode 2, 0x40 mode 1, above 0 mode 0, 0 nothing) and forwards x1, y1 and the fifth word to slot +0xb8 at
0x512710, which clamps the pair (ECX, x1) against the screen width and (EDX, y1) against its height.
Only EBP and ESI are saved and both come back, EDI with them on the drawing path; EAX at the end is
what the slot left there.

`XrefsTo 004f6340` lists two sites. The frame draw `FUN_004f98e0` washes the whole buffer over it when
`DAT_007d55e8` is set, with (0, 0, its own width, its own height, 0, 0x7f) at 0x4f9a2b; the warp fade
`FUN_004dc000` covers the world with a colour-0 rectangle up to `DAT_00711470 − 0x2f` at 0x4dc092, its
alpha from `DAT_007c89cc` and x0 or x1 halved by the panel view state. names.tsv:1620 names this
`renderer_rect_alpha`, video-drivers.md:219 lists it as slot +0xbc.

The oracle plants a driver table whose +0xbc points at a stub that logs ECX, EDX and its four words,
then calls with the two callers' shapes, one inverted each way and both together, equal corners, a pair
of negative coordinates and a spare word that is not nothing. The observables are that record, EAX at
the end, ECX and EDX (the near corner in registers), EBX/ESI/EDI/EBP/ESP/EIP. `--mutation-check` plants
one defect at a time in the model: `x_guard_dropped`, `y_guard_dropped`, `guard_reads_unsigned`,
`guard_reversed`, `coordinate_registers_not_set`, `first_word_is_x0`, `words_swapped`,
`spare_word_dropped`, `alpha_not_passed`, `answer_not_returned`, `esi_clobbered`, `edi_clobbered`,
`ebp_not_restored` and `stack_imbalanced`.

Nothing is written to memory here, so there is no block to compare: the driver table's +0xbc entry and
the machine's registers are all this function touches. d2d has no counterpart of this thunk (not
compared).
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
FUNC = 0x4F6340                     # renderer_rect_alpha, RET 0x18
DRIVER_TABLE = 0x7C8CC0             # the driver table this thunk reads its slot from
SLOT_OFFSET = 0xBC                  # the alpha rectangle's entry
TABLE_WORDS = 0xD0 // 4             # up to the highest entry these thunks name
SLOT_ANSWER = 0xC0FFEE01            # what the stub leaves in EAX, which is all this returns

MASK32 = 0xFFFFFFFF
ARG_WORDS = 6                       # six stack words, taken by its own RET 0x18
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4 * ARG_WORDS  # those six words sit under the entry ESP
# Registers a caller leaves behind. EBP and ESI are saved and put back; EDI with them on one path.
INCOMING_EAX = 0xEA1BEE77
INCOMING_EBX = 0x0B1EBAAD
INCOMING_ECX = 0x3C0DDC0
INCOMING_EDX = 0x4D005ED0
INCOMING_ESI = 0x5E000A
INCOMING_EDI = 0x29A0BEEF
INCOMING_EBP = 0x7FFE0000
# The rectangles its two callers draw, and the rows the control panel covers.
SCREEN_WIDTH = 0x280
SCREEN_HEIGHT = 0x1E0
CONTROL_PANEL_ROWS = 0x2F


def mask(value):
    return value & MASK32


def signed(value):
    """A word read as a coordinate: this thunk's two tests are the signed ones."""
    return value - 0x1_0000_0000 if value & 0x8000_0000 else value


class Rect:
    """The six stack words: a rectangle's near corner, its far corner, a fifth word, the alpha byte."""

    def __init__(self, x0=0, y0=0, x1=SCREEN_WIDTH, y1=SCREEN_HEIGHT, spare=0, alpha=0x7F):
        self.x0 = mask(x0)
        self.y0 = mask(y0)
        self.x1 = mask(x1)
        self.y1 = mask(y1)
        self.spare = mask(spare)
        self.alpha = mask(alpha)

    def __repr__(self):
        return (f"x0={self.x0:#x} y0={self.y0:#x} x1={self.x1:#x} y1={self.y1:#x} "
                f"spare={self.spare:#x} alpha={self.alpha:#x}")


class Rig:
    """One emulator; driver slot +0xbc is a stub that logs what it was given."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.calls = ()
        table = self.machine.alloc(4 * TABLE_WORDS)
        slot = emu.STUB + 16 * (len(self.machine.slots) + 1)
        self.machine.slots[slot] = ("slot_bc", lambda current: (self.on_slot(current), 4))
        self.machine.w32(table + SLOT_OFFSET, slot)
        self.machine.w32(DRIVER_TABLE, table)

    def on_slot(self, machine):
        read = machine.mu.reg_read
        self.calls += (("slot_bc", read(UC_X86_REG_ECX), read(UC_X86_REG_EDX),
                        machine.arg(0), machine.arg(1), machine.arg(2), machine.arg(3)),)
        return SLOT_ANSWER

    def run(self, rect):
        """Call FUN_004f6340 with those six words."""
        machine = self.machine
        self.calls = ()
        eax = machine.call(FUNC, rect.x0, rect.y0, rect.x1, rect.y1, rect.spare, rect.alpha,
                           ecx=INCOMING_ECX, edx=INCOMING_EDX, limit=1000,
                           regs={"eax": INCOMING_EAX, "ebx": INCOMING_EBX, "esi": INCOMING_ESI,
                                 "edi": INCOMING_EDI, "ebp": INCOMING_EBP})
        read = machine.mu.reg_read
        return {
            "calls": self.calls,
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


def plan(rect, mutation=None):
    """The slot's record and the three registers this function changes, with one defect bent."""
    if mutation == "guard_reads_unsigned":
        inverted_x, inverted_y = rect.x1 < rect.x0, rect.y1 < rect.y0
    else:
        inverted_x, inverted_y = signed(rect.x1) < signed(rect.x0), signed(rect.y1) < signed(rect.y0)
    if mutation == "x_guard_dropped":
        inverted_x = False
    if mutation == "y_guard_dropped":
        inverted_y = False
    if mutation == "guard_reversed":                    # and one that skips the plain rectangles
        inverted_x, inverted_y = not inverted_x, not inverted_y

    if inverted_x:                                      # the first test jumps out
        return {"calls": (), "eax": INCOMING_EAX, "ecx": rect.x0, "edx": INCOMING_EDX}
    if inverted_y:
        return {"calls": (), "eax": rect.y1, "ecx": rect.x0, "edx": rect.y0}

    words = [rect.x1, rect.y1, rect.spare, rect.alpha]
    if mutation == "first_word_is_x0":                  # the model drops x1 for x0
        words[0] = rect.x0
    elif mutation == "words_swapped":                   # and one that passes them the other way round
        words[0], words[1] = words[1], words[0]
    if mutation == "spare_word_dropped":
        words[2] = 0
    if mutation == "alpha_not_passed":
        words[3] = 0
    slot_ecx, slot_edx = rect.x0, rect.y0
    if mutation == "coordinate_registers_not_set":      # and one that leaves them to the caller
        slot_ecx, slot_edx = INCOMING_ECX, INCOMING_EDX

    return {"calls": (("slot_bc", slot_ecx, slot_edx) + tuple(words),),
            "eax": rect.y1 if mutation == "answer_not_returned" else SLOT_ANSWER,
            "ecx": rect.x0, "edx": rect.y0}


def model(rect, got, mutation=None):
    """What it does: either nothing happens and the near corner stays in ECX, or the slot runs with
    that corner in the registers and the far corner, the fifth word and the alpha on the stack."""
    stepped = plan(rect, mutation)
    return {
        "calls": stepped["calls"],
        "eax": stepped["eax"],
        "ecx": stepped["ecx"],
        "edx": stepped["edx"],
        "ebx": INCOMING_EBX,
        "esi": rect.x1 if mutation == "esi_clobbered" else INCOMING_ESI,
        "edi": rect.alpha if mutation == "edi_clobbered" else INCOMING_EDI,
        "ebp": ENTRY_ESP if mutation == "ebp_not_restored" else INCOMING_EBP,
        "esp": SP_INIT + (4 if mutation == "stack_imbalanced" else 0),
        "eip": emu.RET_MAGIC,
    }


MUTATIONS = (
    "x_guard_dropped", "y_guard_dropped", "guard_reads_unsigned", "guard_reversed",
    "coordinate_registers_not_set", "first_word_is_x0", "words_swapped", "spare_word_dropped",
    "alpha_not_passed", "answer_not_returned", "esi_clobbered", "edi_clobbered", "ebp_not_restored",
    "stack_imbalanced",
)

KEYS = ("calls", "eax", "ecx", "edx", "ebx", "esi", "edi", "ebp", "esp", "eip")


def fixed_cases():
    """Both callers' rectangles, one inverted each way and both together, equal corners, and a pair
    of negative coordinates with a spare word that is not nothing."""
    return (
        Rect(0, 0, SCREEN_WIDTH, SCREEN_HEIGHT, 0, 0x7F),                 # FUN_004f98e0's whole buffer
        Rect(0, 0, SCREEN_WIDTH // 2, SCREEN_HEIGHT - CONTROL_PANEL_ROWS, 0, 0x3C),   # the warp fade
        Rect(SCREEN_WIDTH // 2, 0, SCREEN_WIDTH, SCREEN_HEIGHT - CONTROL_PANEL_ROWS, 0, 0x3C),
        Rect(SCREEN_WIDTH, 0, 0x64, SCREEN_HEIGHT - CONTROL_PANEL_ROWS, 0, 0x7F),     # x1 below x0
        Rect(0, SCREEN_HEIGHT - CONTROL_PANEL_ROWS, SCREEN_WIDTH, 0, 0, 0x7F),        # y1 below y0
        Rect(SCREEN_WIDTH, SCREEN_HEIGHT - CONTROL_PANEL_ROWS, 0, 0, 0, 0x7F),        # both inverted
        Rect(0x64, 0x32, 0x64, 0x32, 0x11, 0xC0),                     # a rectangle of no size at all
        Rect(0xFFFFFFF0, 0xFFFFFFF8, 1, 0x7FFFFFFF, 0x00FF8040, 0x40),   # negative corners
    )


def random_case(rng):
    def coordinate():
        return rng.choice((0, 1, SCREEN_WIDTH, SCREEN_HEIGHT, MASK32, rng.getrandbits(32)))

    return Rect(coordinate(), coordinate(), coordinate(), coordinate(),
                rng.choice((0, 0x7F, rng.getrandbits(32))),
                rng.choice((0, 0x40, 0x80, 0xC0, rng.getrandbits(8))))


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, rect in enumerate(cases):
        got = rig.run(rect)
        want = model(rect, got, mutation)
        for key in KEYS:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={rect!r} {key}: "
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
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} renderer_rect_alpha")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()