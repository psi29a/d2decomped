#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004f97e0 (d2win_cursor_draw): the per-frame cursor draw of D2WinMain.

    cd tools/emu && .venv/bin/python d2win_cursor_draw.py \
        --exe /path/to/game.exe --mutation-check

The reading (Ghidra `Disasm 0x4f97e0 0x4f9870`, 2026-12-17) is: the cursor
draw `d2win-messages.md` "The cursor draw" names, called from the per-frame
draw `FUN_004f98e0` (`d2win_frame_draw`) at 0x4f9a5d — the one xref. With a
cursor cel (`0x7d5594`, set by `set_7d5594`: `FUN_004359d0` passes the
`ui\\CURSOR\\ohand` handle) and the mouse in the window (`0x72dc3c`) it keeps
the mouse position (`0x7d55a4` / `0x7d55a8`) in `0x7d5598` / `0x7d559c`,
zeroes a 0x48-byte draw record on the stack with the CRT memset
(`0x681ef0`), stores `0x7d55a0` at its `+0` and the cel at its `+0x34`, then
calls the cel descriptor draw `FUN_004f6480` (renderer slot `+0x84`,
cel-descriptor-draw.md) with the record, a clamped x, a clamped y − 1, -1, 5
and 0 — six stack words the callee removes with its own `RET 0x18` — and
answers whatever that answered. A null cel or a zero mouse flag skips to the
epilogue with the entry EAX. Re-check with

    "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project \
        D2Decomp -process game.exe -noanalysis -readOnly \
        -scriptPath tools/ghidra/scripts -postScript Disasm 0x4f97e0 0x4f9870 /tmp/d.txt

# gaps-runs: 004f97e0

The oracle hooks the CRT memset as a recorder that zeroes its span and the cel
descriptor draw as a recorder that answers the case's value; the stack under
the entry ESP is pre-filled with a pattern that has no zero byte, so a record
the memset missed shows. Each case checks the ordered events, the 0x48-byte
record as the slot sees it, the seven globals the body reads and writes, EAX,
the seven registers at the `RET` (the early paths keep the entry picture; the
full path leaves the record in ECX and the clamped y in EDX, EBX/ESI/EDI
restored), ESP and EIP == RET_MAGIC. Fixed cases cover a plain frame, a null
cel, a zero mouse flag, a negative x, both coordinates at 0x7fffffff, a
negative y, zeros, a one-by-one mouse, a signed-negative x and any-nonzero
mouse flag; random cases add other values. Twenty-nine planted bugs are
checked:
the cel and mouse-flag checks dropped, the kept x and y missing and swapped,
the memset dropped, its count and value wrong, the record's first word and
cel field missing, the cel written at +0 and at +0x30 and with the first
word, the slot call dropped, its x and y unclamped, its −1 missing, its
words swapped, its ECX zero, its mode and last word wrong, EAX zeroed on the
early paths and not the slot's answer, EBX/ESI/EDI left clobbered, ECX and
EDX at the `RET` wrong and the `RET` word off.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

CLAIMS = (
    "cel_check_dropped",
    "mouse_flag_dropped",
    "keep_x_missing",
    "keep_y_missing",
    "keep_swapped",
    "memset_dropped",
    "memset_count_wrong",
    "memset_value_ff",
    "first_word_missing",
    "first_word_is_cel",
    "field_offset_0x30",
    "field_is_first_word",
    "field_missing",
    "slot_dropped",
    "slot_x_unclamped",
    "slot_y_unclamped",
    "slot_y_minus_one_missing",
    "slot_words_swapped",
    "slot_ecx_zero",
    "slot_mode_is_six",
    "slot_last_word_is_one",
    "eax_early_zero",
    "eax_not_slot_answer",
    "ebx_not_restored",
    "esi_not_restored",
    "edi_not_restored",
    "ecx_at_ret_wrong",
    "edx_at_ret_wrong",
    "ret_word_wrong",
)

FUNC = 0x4F97E0
NAME = "d2win_cursor_draw"
MEMSET = 0x681EF0                       # the CRT memset the record is cleared with
CEL_SLOT = 0x4F6480                     # the cel descriptor draw, renderer slot +0x84
CEL = 0x7D5594                          # the cursor cel; 0 skips the draw
MOUSE = 0x72DC3C                        # the mouse-in-window flag; 0 skips the draw
POS_X = 0x7D55A4                        # the raw mouse x
POS_Y = 0x7D55A8                        # the raw mouse y
KEEP_X = 0x7D5598                       # where the body keeps the x
KEEP_Y = 0x7D559C                       # where the body keeps the y
SRC = 0x7D55A0                          # the record's +0 source (FUN_004f8f10 writes 0)
SENTINEL = 0x5A5A5A5A                   # what the kept words hold before the body
DESC_SIZE = 0x48
FIELD_OFFSET = 0x34                     # the cel in the record
X_OFFSET = 0xFFFFFFFF                   # the -1 the body pushes
MODE = 0x5
LAST = 0x0
SLOT_RETURN = 0x51510000                # what the slot answers in the fixed cases
FAKE_CEL = emu.HEAP + 0x700000          # a cel handle the hooked slot only records
FAKE_CEL2 = emu.HEAP + 0x710000
FILL_SIZE = 0x78                        # the stack pre-fill under the entry ESP
FILL_AT = emu.STACK + emu.STACK_SIZE - 0x1000 - FILL_SIZE
DESC_AT = emu.STACK + emu.STACK_SIZE - 0x1000 - 4 - 4 - DESC_SIZE  # EBP - 0x48
FILL_INDEX = DESC_AT - FILL_AT          # where the record starts in the fill
MASK = 0xFFFFFFFF
CALL_LIMIT = 20000


class CaseFailure(Exception):
    pass


def _u32(v):
    return v & MASK


def _pattern(size, seed):
    """Bytes with no zero in them, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def _s32(v):
    return v - 0x100000000 if v >= 0x80000000 else v


def entry_stack():
    """The ESP machine.call starts the function at (before its argument words)."""
    return emu.STACK + emu.STACK_SIZE - 0x1000


def incoming_of(seed):
    """The registers the entry sees, distinctive per seed."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "ecx": 0x3C000000 + low, "edx": 0x4D000000 + low,
            "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def simulate(world, case, claim=None):
    """The ordered events, the record bytes, the seven globals, EAX and the
    register picture a run should leave; a claim bends the model, the hooks
    keep recording reality."""
    reg = incoming_of(case.seed)
    events = []
    fill = _pattern(FILL_SIZE, case.seed)
    untouched = fill[FILL_INDEX:FILL_INDEX + DESC_SIZE]
    globals_want = {"cel": case.cel, "mouse": case.mouse, "keep_x": SENTINEL,
                    "keep_y": SENTINEL, "src": case.src, "x": case.x, "y": case.y}

    early = (case.cel == 0 and claim != "cel_check_dropped") or \
            (case.mouse == 0 and claim != "mouse_flag_dropped")
    if early:
        regs = dict(reg)
        if claim == "eax_early_zero":
            regs["eax"] = 0
        return events, untouched, globals_want, regs

    x, y = case.x, case.y
    # the code masks each at 0 first, then subtracts 1 from y only: a y of 0
    # or below reaches the slot as -1
    x_shown = x if _s32(x) > 0 else 0
    y_shown = _u32((_s32(y) if _s32(y) > 0 else 0) - 1)
    if claim == "slot_x_unclamped":
        x_shown = x
    if claim == "slot_y_unclamped":
        y_shown = y
    elif claim == "slot_y_minus_one_missing":
        y_shown = _u32(_s32(y) if _s32(y) > 0 else 0)

    if claim != "memset_dropped":
        count = 0x40 if claim == "memset_count_wrong" else DESC_SIZE
        value = 0xFF if claim == "memset_value_ff" else 0x0
        events.append(("memset", DESC_AT, value, count))
    if claim == "memset_dropped":
        record = bytearray(untouched)
    elif claim == "memset_count_wrong":
        record = bytearray(untouched)
        record[:0x40] = bytes(0x40)
    elif claim == "memset_value_ff":
        record = bytearray([0xFF] * DESC_SIZE)
    else:
        record = bytearray(DESC_SIZE)
    if claim == "first_word_missing":
        pass
    elif claim == "first_word_is_cel":
        record[0:4] = struct.pack("<I", case.cel)
    else:
        record[0:4] = struct.pack("<I", case.src)
    if claim == "field_offset_0x30":
        record[0x30:0x34] = struct.pack("<I", case.cel)
    elif claim == "field_is_first_word":
        record[FIELD_OFFSET:FIELD_OFFSET + 4] = struct.pack("<I", case.src)
    elif claim == "field_missing":
        pass
    else:
        record[FIELD_OFFSET:FIELD_OFFSET + 4] = struct.pack("<I", case.cel)

    words = [DESC_AT, x_shown, y_shown, X_OFFSET, MODE, LAST]
    if claim == "slot_ecx_zero":
        words[0] = 0
    elif claim == "slot_words_swapped":
        words[1], words[2] = words[2], words[1]
    if claim == "slot_mode_is_six":
        words[4] = 6
    if claim == "slot_last_word_is_one":
        words[5] = 1
    if claim != "slot_dropped":
        events.append(("slot", 0 if claim == "slot_ecx_zero" else DESC_AT, *words))

    globals_want["keep_x"], globals_want["keep_y"] = case.x, case.y
    if claim == "keep_x_missing":
        globals_want["keep_x"] = SENTINEL
    elif claim == "keep_y_missing":
        globals_want["keep_y"] = SENTINEL
    elif claim == "keep_swapped":
        globals_want["keep_x"], globals_want["keep_y"] = case.y, case.x

    regs = dict(reg)
    regs["eax"] = 0 if claim == "eax_not_slot_answer" else case.answer
    regs["ebx"] = 0 if claim == "ebx_not_restored" else reg["ebx"]
    regs["esi"] = 0 if claim == "esi_not_restored" else reg["esi"]
    regs["edi"] = 0 if claim == "edi_not_restored" else reg["edi"]
    regs["ecx"] = reg["ecx"] if claim == "ecx_at_ret_wrong" else DESC_AT
    regs["edx"] = reg["edx"] if claim == "edx_at_ret_wrong" else y_shown
    return events, bytes(record), globals_want, regs


class World:
    """The rig: the CRT memset and the cel descriptor draw hooked as recorders;
    the globals and the stack pre-fill set per case."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = None
        machine.hook(MEMSET, self.on_memset, 0)
        machine.hook(CEL_SLOT, self.on_slot, 6)

    def reset(self, case):
        self.events = []
        self.case = case
        m = self.machine
        m.w32(CEL, case.cel)
        m.w32(MOUSE, case.mouse)
        m.w32(POS_X, case.x)
        m.w32(POS_Y, case.y)
        m.w32(SRC, case.src)
        m.w32(KEEP_X, SENTINEL)
        m.w32(KEEP_Y, SENTINEL)
        m.mu.mem_write(FILL_AT, _pattern(FILL_SIZE, case.seed))

    def on_memset(self, m):
        dst, value, count = _u32(m.arg(0)), _u32(m.arg(1)), _u32(m.arg(2))
        self.events.append(("memset", dst, value, count))
        m.mu.mem_write(dst, bytes([value & 0xFF]) * count)
        return 0

    def on_slot(self, m):
        cx = _u32(m.mu.reg_read(UC_X86_REG_ECX))
        words = tuple(_u32(m.arg(i)) for i in range(6))
        self.events.append(("slot", cx, *words))
        return self.case.answer


class Case:
    """One call: the cel, the mouse flag, the raw position, the record's +0
    source, the value the slot answers and the seed of the entry registers."""

    def __init__(self, cel, mouse, x, y, src, answer, seed):
        self.cel = cel
        self.mouse = mouse
        self.x = x
        self.y = y
        self.src = src
        self.answer = answer
        self.seed = seed


def show(events):
    return "[" + ", ".join("(" + ", ".join(v if isinstance(v, str) else f"{v:#x}"
                                           for v in event) + ")"
                           for event in events) + "]"


def verify(machine, world, case, claim=None):
    """One real call against the model, or against a bent model when claimed."""
    world.reset(case)
    want_events, want_record, want_globals, want_regs = simulate(world, case, claim)
    diffs = []
    reg = incoming_of(case.seed)
    answer = machine.call(FUNC, ecx=reg["ecx"], edx=reg["edx"],
                          regs={"eax": reg["eax"], "ebx": reg["ebx"],
                                "esi": reg["esi"], "edi": reg["edi"],
                                "ebp": reg["ebp"]},
                          limit=CALL_LIMIT)
    mu = machine.mu
    if world.events != want_events:
        diffs.append(f"the calls were {show(world.events)}, the model wants {show(want_events)}")
    got_record = machine.read(DESC_AT, DESC_SIZE)
    if got_record != want_record:
        bad = next(i for i in range(DESC_SIZE) if got_record[i] != want_record[i])
        diffs.append(f"the record differs at index {bad:#x}: it holds {got_record[bad]:#x}, "
                     f"the model wants {want_record[bad]:#x}")
    for name, address, key in (("the cel global", CEL, "cel"),
                               ("the mouse global", MOUSE, "mouse"),
                               ("the kept x", KEEP_X, "keep_x"),
                               ("the kept y", KEEP_Y, "keep_y"),
                               ("the +0 source", SRC, "src"),
                               ("the raw x", POS_X, "x"),
                               ("the raw y", POS_Y, "y")):
        got = machine.r32(address)
        want = _u32(want_globals[key])
        if got != want:
            diffs.append(f"{name} left at {got:#x}, the model wants {want:#x}")
    if answer != want_regs["eax"]:
        diffs.append(f"EAX left at {answer:#x}, the model wants {want_regs['eax']:#x}")
    for name, register in (("EBX", UC_X86_REG_EBX), ("ECX", UC_X86_REG_ECX),
                           ("EDX", UC_X86_REG_EDX), ("ESI", UC_X86_REG_ESI),
                           ("EDI", UC_X86_REG_EDI), ("EBP", UC_X86_REG_EBP)):
        got = mu.reg_read(register)
        want = _u32(want_regs[name.lower()])
        if got != want:
            diffs.append(f"{name} left at {got:#x}, the model wants {want:#x}")
    left = mu.reg_read(UC_X86_REG_ESP)
    want_esp = entry_stack() + (4 if claim == "ret_word_wrong" else 0)
    if left != want_esp:
        diffs.append(f"ESP left at {left:#x}, the model wants {want_esp:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {mu.reg_read(UC_X86_REG_EIP):#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def fixed_cases():
    """The cases that pin each part of the reading."""
    return [
        Case(FAKE_CEL, 1, 100, 200, 0x11223344, SLOT_RETURN, 11),
        Case(0, 1, 100, 200, 0x11223344, SLOT_RETURN, 12),
        Case(FAKE_CEL, 0, 1, 2, 0, 0x13579BDF, 13),
        Case(FAKE_CEL, 1, -5, 200, 0x80000000, SLOT_RETURN, 14),
        Case(FAKE_CEL, 1, 0x7FFFFFFF, 0x7FFFFFFF, 0xDEADBEEF, SLOT_RETURN, 15),
        Case(FAKE_CEL, 1, 3, -7, 0x1234, SLOT_RETURN, 16),
        Case(FAKE_CEL, 1, 0, 0, 0xFFFFFFFF, SLOT_RETURN, 17),
        Case(FAKE_CEL, 1, 1, 1, 0, SLOT_RETURN, 18),
        Case(FAKE_CEL, 1, 0x80000000, 5, 0x77, SLOT_RETURN, 19),
        Case(FAKE_CEL2, 0xFFFFFFFF, 0x123, 0x456, 0x5150, 0x2468, 20),
    ]


def random_cases(rng, count):
    """Other cels, flags, positions, sources and slot answers."""
    cases = []
    for _ in range(count):
        cases.append(Case(rng.choice((0, FAKE_CEL, FAKE_CEL2, rng.getrandbits(31) | 1)),
                          rng.choice((0, 1, rng.getrandbits(32))),
                          rng.choice((-0x100, -1, 0, 1, 0x7FFFFFFF, rng.getrandbits(32))),
                          rng.choice((-0x100, -1, 0, 1, 0x7FFFFFFF, rng.getrandbits(32))),
                          rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(24)))
    return cases[:count]


def describe(case):
    return (f"cel {case.cel:#x}, mouse {case.mouse:#x}, x {_s32(case.x)}, "
            f"y {_s32(case.y)}, src {case.src:#x}, answer {case.answer:#x}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261217)
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    world = World(machine)
    rng = random.Random(args.seed)
    cases = fixed_cases()
    cases += random_cases(rng, max(0, args.count - len(cases)))
    for index, case in enumerate(cases):
        try:
            verify(machine, world, case)
        except (CaseFailure, RuntimeError) as exc:
            raise SystemExit(f"case {index} failed: {describe(case)}: {exc}") from exc
        if args.count <= 20:
            print(f"case {index} ok")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} {NAME}")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = None
            for index, case in enumerate(cases):
                try:
                    verify(machine, world, case, claim)
                except (CaseFailure, RuntimeError) as exc:
                    caught = f"case {index}: {exc}"
                    break
            if caught is None:
                raise SystemExit(f"UNCATCHED FUN_{FUNC:08x}.{claim}")
            print(f"caught FUN_{FUNC:08x}.{claim} — {caught}"[:190])
        print("mutants ok")


if __name__ == "__main__":
    main()
