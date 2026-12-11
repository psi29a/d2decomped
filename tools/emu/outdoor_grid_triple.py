# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x680950 outdoor grid triple of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python outdoor_grid_triple.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00680950

`FUN_00680950` (106 bytes, 0x680950..0x6809b9) is thiscall: `ESI` is a
9-dword struct, the two stack words are the grid `{cells, rows}` and a row
index, and it ends on `RET 0x8`. Straight-line code, no error arm.

    00680950  PUSH EBP
    00680951  MOV EBP,ESP
    00680953  MOV ECX,dword ptr [ESI + 0x8]
    00680956  MOV EAX,dword ptr [ESI + 0x4]
    00680959  MOV EDX,dword ptr [ESI + 0xc]
    0068095c  MOV dword ptr [ESI + 0x4],ECX
    0068095f  MOV ECX,dword ptr [ESI + 0x14]
    00680962  PUSH EDI
    00680963  MOV EDI,dword ptr [EBP + 0xc]
    00680966  MOV dword ptr [ESI],EAX
    00680968  MOV EAX,dword ptr [ESI + 0x10]
    0068096b  MOV dword ptr [ESI + 0x8],EDX
    0068096e  MOV EDX,dword ptr [ESI + 0x18]
    00680971  MOV dword ptr [ESI + 0x10],ECX
    00680974  MOV ECX,dword ptr [ESI + 0x20]
    00680977  MOV dword ptr [ESI + 0xc],EAX
    0068097a  MOV EAX,dword ptr [ESI + 0x1c]
    0068097d  MOV dword ptr [ESI + 0x14],EDX
    00680980  MOV dword ptr [ESI + 0x1c],ECX
    00680983  MOV ECX,dword ptr [EBP + 0x8]
    00680986  ADD EDI,-0x1
    00680989  PUSH EDI
    0068098a  LEA EDX,[EBX + -0x1]
    0068098d  MOV dword ptr [ESI + 0x18],EAX
    00680990  CALL 0x0067c570
    00680995  MOV ECX,dword ptr [EBP + 0x8]
    00680998  PUSH EDI
    00680999  MOV EDX,EBX
    0068099b  MOV dword ptr [ESI + 0x8],EAX
    0068099e  CALL 0x0067c570
    006809a3  MOV ECX,dword ptr [EBP + 0x8]
    006809a6  PUSH EDI
    006809a7  LEA EDX,[EBX + 0x1]
    006809aa  MOV dword ptr [ESI + 0x14],EAX
    006809ad  CALL 0x0067c570
    006809b2  MOV dword ptr [ESI + 0x20],EAX
    006809b5  POP EDI
    006809b6  POP EBP
    006809b7  RET 0x8

The prologue shifts the struct's nine dwords one slot toward the front
(the new `A[0..7]` are the old `A[1..8]`; `A[8]` keeps the old value until
the third store), then calls `FUN_0067c570` three times with the grid in
`ECX`, the offset `EDX = EBX - 1`, `EBX`, `EBX + 1` and the stack word
`arg2 - 1`, storing the three results at `+0x8`, `+0x14` and `+0x20` — the
third slot of each of the struct's three triples. `FUN_0067c570` is the grid
flags reader `tools/emu/drlg_small.py` traces: it returns
`cells[rows[index] + offset]` and leaves the cells pointer in `ECX`, so the
entry's `ECX` is not preserved. The callee runs for real here; its `PUSH EBP`
and `PUSH ESI` leave `FRAME_EBP` and `THIS` in the stack window.

`XrefsTo 0x680950` on 2026-12-10 lists no call and no data reference.

The observables are the seven registers, `ESP`, the `0x30` bytes at the
struct (nine dwords plus three guard dwords), the `0x20` bytes below the
entry `ESP`, the cells and rows arrays (read-only, so both stay as written)
and how the run ended. `--mutation-check` plants one defect at a time in the
model and requires each of them to be caught. Checks game.exe only.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_EIP, UC_X86_REG_ESP)

import emu

FUNC = 0x680950
NAME = "outdoor_grid_triple"
GRID_RETURN = 0x6809B2                        # the address the last CALL left
THIS_AT = emu.HEAP + 0x10000                  # the 9-dword struct (thiscall's this)
GRID_AT = emu.HEAP + 0x20000                  # the grid struct {cells, rows}
CELLS_AT = emu.HEAP + 0x30000                 # the flag cells
ROWS_AT = emu.HEAP + 0x40000                  # the row offsets
CELLS_COUNT = 128
ROWS_COUNT = 16
ROW_BASE = 0x40                               # rows[i] = ROW_BASE + ROW_STEP * i
ROW_STEP = 3
CELL_BASE = 0x50000000                        # cells[j] = CELL_BASE + CELL_STEP * j
CELL_STEP = 0x11
STRUCT_SIZE = 0x24                            # nine dwords
GUARD_SIZE = 0x0C                             # three dwords past the struct
STACK_WINDOW = 0x20
PUSHED_ESI = 0x08                             # ENTRY_ESP - 0x18: the callee's PUSH ESI
PUSHED_EBP = 0x0C                             # ENTRY_ESP - 0x14: the callee's PUSH EBP
GRID_RETURN_WORD = 0x10                       # ENTRY_ESP - 0x10: the last CALL's return
INDEX_WORD = 0x14                             # ENTRY_ESP - 0xc: the pushed arg2 - 1
SAVED_EDI = 0x18                              # ENTRY_ESP - 0x8: PUSH EDI
SAVED_EBP = 0x1C                              # ENTRY_ESP - 0x4: PUSH EBP
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 12                      # machine.call reserves 3 words
FRAME_EBP = ENTRY_ESP - 4                     # PUSH EBP; MOV EBP,ESP
ESP_AFTER_RET = ENTRY_ESP + 12                # RET 0x8 over the ret and 2 words
CALL_LIMIT = 20000
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"


MASK = 0xFFFFFFFF


def pattern(size, seed):
    """A block with no byte below 0x80, so a written zero shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return (value & MASK).to_bytes(4, "little")


def struct_of(seed):
    """The nine dwords the struct holds at entry, a0..a8."""
    return tuple((0x70000000 + ((seed * 31 + i * 977) & 0xFFFFF)) for i in range(9))


def guards_of(seed):
    """The three dwords past the struct, written as sentinels."""
    return tuple((0x6B000000 + (seed & 0xFFFF) + i) for i in range(3))


def incoming_of(case):
    """The registers the entry sees: `ESI` is the struct, `EBX` the offset
    coordinate, the rest sentinels the function never reads."""
    (seed, ebx, _) = case
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": ebx, "ecx": 0x3C000000 + low,
            "edx": 0x4D000000 + low, "esi": THIS_AT, "edi": 0x5E000000 + low,
            "ebp": 0x2A2A0000 + low}


def cell_at(index):
    """The dword the cells array holds at index `index`."""
    return (CELL_BASE + CELL_STEP * index) & MASK


def reads_of(case, mutation):
    """(r1, r2, r3): the three grid reads, cells[rows[index] + offset]."""
    (_, ebx, arg2) = case
    index = arg2 - 1
    if mutation == "index_not_decremented":
        index = arg2
    step = 4 if mutation == "row_step_wrong" else ROW_STEP
    row = ROW_BASE + step * index
    offsets = (ebx - 1, ebx, ebx + 1)
    if mutation == "grid_offsets_reversed":
        offsets = (ebx + 1, ebx, ebx - 1)
    if mutation == "first_offset_not_minus_one":
        offsets = (ebx, ebx, ebx + 1)
    return tuple(cell_at(row + offset) for offset in offsets)


def struct_after(case, mutation):
    """The nine dwords the struct holds after the run."""
    (seed, _, _) = case
    initial = struct_of(seed)
    (r1, r2, r3) = reads_of(case, mutation)
    out = [0] * 9
    if mutation == "rotation_missing":
        out[0], out[1] = initial[0], initial[1]
        out[3], out[4] = initial[3], initial[4]
        out[6], out[7] = initial[6], initial[7]
    else:
        out[0], out[1] = initial[1], initial[2]
        out[3], out[4] = initial[4], initial[5]
        out[6], out[7] = initial[7], initial[8]
    out[2], out[5], out[8] = r1, r2, r3
    if mutation == "first_store_missing":
        out[2] = initial[3]        # the shifted value stays in +0x8
    if mutation == "second_store_missing":
        out[5] = initial[6]        # the shifted value stays in +0x14
    if mutation == "third_store_missing":
        out[8] = initial[8]        # the shifted value stays in +0x20
    if mutation == "stores_one_slot_early":
        out[2], out[5], out[8] = initial[3], initial[6], initial[8]
        out[1], out[4], out[7] = r1, r2, r3
    return out


def struct_region(case, mutation):
    """The 0x30 bytes at the struct: the nine dwords plus the guards."""
    (seed, _, _) = case
    out = bytearray()
    for value in struct_after(case, mutation):
        out += dword(value)
    guards = guards_of(seed)
    if mutation == "guard_written":
        guards = tuple(value + 1 for value in guards)
    for value in guards:
        out += dword(value)
    return bytes(out)


def cells_region(case, mutation):
    """The cells array: read-only during the run, so it stays as written."""
    (seed, _, _) = case
    out = bytearray()
    for index in range(CELLS_COUNT):
        value = cell_at(index)
        if mutation == "cells_written":
            value = (value + 0x100) & MASK
        out += dword(value)
    return bytes(out)


def rows_region(case, mutation):
    """The rows array: read-only during the run, so it stays as written."""
    (seed, _, _) = case
    out = bytearray()
    for index in range(ROWS_COUNT):
        value = ROW_BASE + ROW_STEP * index
        if mutation == "rows_written":
            value = (value + 0x100) & MASK
        out += dword(value)
    return bytes(out)


def window_of(case, mutation):
    """The 0x20 bytes below the entry ESP: the pattern, the callee's two
    pushes, the last CALL's return, the pushed index, the saved EDI and EBP."""
    (seed, _, arg2) = case
    incoming = incoming_of(case)
    below = bytearray(pattern(STACK_WINDOW, seed))
    if mutation != "pushed_esi_missing":
        below[PUSHED_ESI:PUSHED_ESI + 4] = dword(THIS_AT)
    if mutation != "pushed_ebp_missing":
        below[PUSHED_EBP:PUSHED_EBP + 4] = dword(FRAME_EBP)
    if mutation != "grid_return_missing":
        below[GRID_RETURN_WORD:GRID_RETURN_WORD + 4] = dword(GRID_RETURN)
    if mutation != "index_word_missing":
        below[INDEX_WORD:INDEX_WORD + 4] = dword((arg2 - 1) & MASK)
    if mutation != "saved_edi_missing":
        below[SAVED_EDI:SAVED_EDI + 4] = dword(incoming["edi"])
    if mutation != "saved_ebp_missing":
        below[SAVED_EBP:SAVED_EBP + 4] = dword(incoming["ebp"])
    return bytes(below)


def model(case, mutation=None):
    """What the entry should leave."""
    incoming = incoming_of(case)
    (r1, r2, r3) = reads_of(case, mutation)
    registers = dict(incoming)
    registers["eax"] = r3
    registers["ebx"] = case[1]          # EBX is never written
    registers["ecx"] = CELLS_AT         # the last callee leaves the cells pointer
    registers["edx"] = (case[1] + 1) & MASK
    registers["esi"] = THIS_AT
    registers["edi"] = incoming["edi"]  # POP EDI restores it
    registers["ebp"] = incoming["ebp"]  # POP EBP restores it
    if mutation == "eax_is_not_the_third_result":
        registers["eax"] = 0
    if mutation == "ecx_is_not_the_cells_pointer":
        registers["ecx"] = GRID_AT      # the hook-semantics mistake
    if mutation == "edx_is_not_ebx_plus_one":
        registers["edx"] = case[1] & MASK
    if mutation == "ebx_not_preserved":
        registers["ebx"] = 0
    if mutation == "esi_not_this":
        registers["esi"] = 0
    if mutation == "edi_not_restored":
        registers["edi"] = (case[2] - 1) & MASK
    if mutation == "ebp_not_restored":
        registers["ebp"] = FRAME_EBP
    esp = ENTRY_ESP if mutation == "esp_is_not_after_ret" else ESP_AFTER_RET
    return {"registers": registers, "esp": esp,
            "struct": struct_region(case, mutation),
            "window": window_of(case, mutation),
            "cells": cells_region(case, mutation),
            "rows": rows_region(case, mutation)}


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key == "registers":
        for name in want:
            if got[name] != want[name]:
                return (f"{name}: got=0x{got[name]:08x} want=0x{want[name]:08x}")
        return "registers differ but no field does"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    if isinstance(got, bytes) and isinstance(want, bytes):
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return (f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                        f"want=0x{want[index]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator running the function with the real grid reader."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.case = None
        # FUN_0067C570 runs for real: it is the 25-byte leaf drlg_small.py
        # traces, and running it pins the ABI the three calls rely on.

    def run(self, case):
        """(the seed, EBX the offset coordinate, arg2 the row index)."""
        machine = self.machine
        mu = machine.mu
        self.case = case
        (seed, _, arg2) = case
        block = bytearray()
        for value in struct_of(seed):
            block += dword(value)
        for value in guards_of(seed):
            block += dword(value)
        mu.mem_write(THIS_AT, bytes(block))
        mu.mem_write(GRID_AT, dword(CELLS_AT) + dword(ROWS_AT))
        mu.mem_write(CELLS_AT, cells_region(case, None))
        mu.mem_write(ROWS_AT, rows_region(case, None))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        incoming = incoming_of(case)
        machine.call(FUNC, GRID_AT, arg2, limit=CALL_LIMIT,
                     regs=dict((name, incoming[name]) for name in REGISTERS))
        return {"registers": dict((name, mu.reg_read(REGISTER[name]))
                                  for name in REGISTERS),
                "esp": mu.reg_read(UC_X86_REG_ESP),
                "struct": bytes(mu.mem_read(THIS_AT, STRUCT_SIZE + GUARD_SIZE)),
                "window": bytes(mu.mem_read(ENTRY_ESP - STACK_WINDOW,
                                           STACK_WINDOW)),
                "cells": bytes(mu.mem_read(CELLS_AT, CELLS_COUNT * 4)),
                "rows": bytes(mu.mem_read(ROWS_AT, ROWS_COUNT * 4))}


REGISTER = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX, "ecx": UC_X86_REG_ECX,
            "edx": UC_X86_REG_EDX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
            "ebp": UC_X86_REG_EBP}

MUTATIONS = ("rotation_missing", "first_store_missing", "second_store_missing",
             "third_store_missing", "stores_one_slot_early",
             "grid_offsets_reversed", "first_offset_not_minus_one",
             "index_not_decremented", "row_step_wrong", "guard_written",
             "cells_written", "rows_written", "eax_is_not_the_third_result",
             "ecx_is_not_the_cells_pointer", "edx_is_not_ebx_plus_one",
             "ebx_not_preserved", "esi_not_this", "edi_not_restored",
             "ebp_not_restored", "esp_is_not_after_ret", "saved_ebp_missing",
             "saved_edi_missing", "index_word_missing", "grid_return_missing",
             "pushed_esi_missing", "pushed_ebp_missing")


def fixed_cases():
    """Five shapes: the smallest offset, the last row, offset zero, a wide
    offset and a different struct."""
    return [(101, 2, 1),
            (102, 8, 8),
            (103, 1, 4),
            (104, 16, 8),
            (105, 5, 5)]


def random_case(rng):
    """The seed, EBX and the row index. EBX stays at or below 16 so the
    reads stay inside the cells array; the row index keeps the decrement's
    result at or above 0."""
    return (rng.getrandbits(24), rng.randint(1, 16), rng.randint(1, 8))


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = list(fixed_cases())
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in want:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} ebx={case[1]} arg2={case[2]} "
                        f"{key}: {describe(key, got[key], want[key])}")
        eip = rig.machine.mu.reg_read(UC_X86_REG_EIP)
        if eip != emu.RET_MAGIC:
            return (f"case {number} FUN_{FUNC:08x} did not return: "
                    f"eip=0x{eip:08x}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    options = parser.parse_args()
    exe = options.exe or Path(os.environ.get("D2D_GAME_EXE", ""))
    if not exe or not Path(exe).is_file():
        raise SystemExit("pass --exe /path/to/game.exe (1.14d)")
    digest = hashlib.sha256(Path(exe).read_bytes()).hexdigest()
    if digest != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d (sha256 {digest})")
    message = check(exe, options.seed, options.count)
    if message:
        raise SystemExit(f"FAIL {message}")
    print(f"ok: {options.count} cases for FUN_{FUNC:08x} {NAME} "
          f"({len(fixed_cases())} of them fixed)")
    if options.mutation_check:
        for name in MUTATIONS:
            message = check(exe, options.seed, options.count, name)
            if message:
                print(f"caught FUN_{FUNC:08x}.{name}: {message}")
            else:
                print(f"MUTATION NOT CAUGHT: {name}")
                raise SystemExit(f"FUN_{FUNC:08x}.{name} is not caught")
        print(f"ok: {len(MUTATIONS)} mutations caught for FUN_{FUNC:08x}")


if __name__ == "__main__":
    raise SystemExit(main())