# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0056c700 (skill_charclass_match) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python skill_charclass_match.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0056c700

FUN_0056c700 is fastcall — ECX a unit, EDX a skill id — with a bare `ret`
and a 0/1 answer in EAX. It answers 0 unless the unit pointer is nonzero, the
unit's type word at +0 is 0 (the type the allocator FUN_00620290 stores,
units.md "Unit allocation"), the id is signed-nonnegative and below the
Skills count at [0x744304]+0xba0, and the row at [0x744304]+0xb98 +
id*0x23c is nonzero — the row shape skill_row (FUN_0045c4b0) and
skill_par1 (FUN_004c9460) share (skills.md "Skills.txt row readers"). On the
pass path it answers 1 when the row's signed charclass byte at +0xc — the
byte skill_charclass (FUN_00645080) stores — equals the unit's class dword
at +0x4 (collision.md: "the unit's own class, unit +0x4"), and 0 otherwise.
XrefsTo found one call site (measured 2026-12-17): skill_point_check
(FUN_00549490, PlrMsg.cpp) at 0x5494a5, which passes its unit (EDI) and the
skill id (ESI) and answers 3 at once when this returns 0; skills.md lists it
as the first of the server's three skill-point gates.

## The oracle

Each case presets the data-block pointer at 0x744304 to a scratch block whose
+0xb98/+0xba0 words aim at a scratch row area (six rows of 0x23c) and set the
count, presets a scratch unit (type at +0, class at +0x4) or null, fills the
rows' charclass bytes at +0xc with per-case values and a different byte at
+0x8, then calls the entry. It compares EAX against the model — the guard
chain then the signed byte vs the class dword — plus the kept EBX/ESI/EDI
sentinels, EIP and the stack pointer (a bare `ret` over a no-stack entry
leaves ESP at the stack top). The fixed cases cover a match, a mismatch, a
nonzero type word, a class the charclass byte misses, a negative charclass
(0xff vs -1), an id at the count (rejected by the signed JGE), a null unit
and a zero row base. Mutants `type_guard_dropped`, `class_from_plus0`,
`charclass_unsigned`, `count_off_by_one`, `byte_offset_wrong`,
`scale_wrong` and `inverted_result` plant model faults; each is caught at
the default count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EBX, UC_X86_REG_EDX, UC_X86_REG_EDI
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x56C700
BLOCK_PTR = 0x744304           # the sgptDataTable pointer (skills.md)
ROWS_OFF, COUNT_OFF = 0xB98, 0xBA0
ROW_SIZE = 0x23C
NROW = 6
CC_OFF = 0xC                   # the row's signed charclass byte
SENTINEL = 0x5A5A5A5A
CALL_LIMIT = 200
EBX_KEEP = 0xEB3EB3EB
ESI_KEEP = 0xE51E51E5
EDI_KEEP = 0xED1ED1ED
# (id, type, class, count, ccs per row, unit_null, row_base_zero)
FIXED = (
    (1, 0, 3, 3, (0, 3, 4, 5), False, False),      # a match: 1
    (2, 0, 5, 3, (1, 2, 4, 8), False, False),      # a mismatch: 0
    (1, 1, 3, 3, (0, 3, 4, 5), False, False),      # the type word is 1: 0
    (0, 0, 7, 3, (0, 3, 4, 5), False, False),      # class 7 vs charclass 0: 0
    (3, 0, -1, 4, (0, 3, 4, 0xFF), False, False),  # 0xff sign-extends to -1: 1
    (3, 0, 2, 3, (0, 3, 4, 2), False, False),      # the id at the count: 0
    (0, 0, 0, 1, (0, 0, 0, 0), True, False),       # a null unit: 0
    (0, 0, 0, 1, (0, 0, 0, 0), False, True),       # a zero row base: 0
)


class CaseFailure(Exception):
    pass


class Rig:
    def __init__(self, machine):
        self.m = machine
        self.rows = machine.alloc(ROW_SIZE * NROW)
        self.block = machine.alloc(0xC00)
        self.unit = machine.alloc(0x40)


def model(machine, unit, skill_id, claim=None):
    """The 0/1 answer the entry must give; a claim plants a fault."""
    if skill_id >= 0x80000000:
        skill_id -= 0x100000000    # EDX is read signed (TEST/JL)
    if unit == 0:
        return 0
    if machine.r32(unit) != 0 and claim != "type_guard_dropped":
        return 0
    if skill_id < 0:
        return 0
    block = machine.r32(BLOCK_PTR)
    count = machine.s32(block + COUNT_OFF)
    if claim == "count_off_by_one":
        if skill_id > count:
            return 0
    elif skill_id >= count:
        return 0
    scale = 0x238 if claim == "scale_wrong" else ROW_SIZE
    row = machine.r32(block + ROWS_OFF) + skill_id * scale
    if row == 0:
        return 0
    off = 0x8 if claim == "byte_offset_wrong" else CC_OFF
    byte = machine.read(row + off, 1)[0]
    cc = byte if (claim == "charclass_unsigned" or byte < 0x80) else byte - 0x100
    cls_off = 0x0 if claim == "class_from_plus0" else 0x4
    matched = (cc & 0xFFFFFFFF) == machine.r32(unit + cls_off)
    if claim == "inverted_result":
        return 0 if matched else 1
    return 1 if matched else 0


def verify(machine, rig, skill_id, type_word, cls, count, ccs,
           unit_null, row_base_zero, claim=None):
    machine.w32(rig.unit, type_word & 0xFFFFFFFF)
    machine.w32(rig.unit + 0x4, cls & 0xFFFFFFFF)
    machine.w32(rig.block + ROWS_OFF, 0 if row_base_zero else rig.rows)
    machine.w32(rig.block + COUNT_OFF, count & 0xFFFFFFFF)
    machine.w32(BLOCK_PTR, rig.block)
    for k in range(NROW):
        cc = ccs[k] if k < len(ccs) else 0
        machine.w32(rig.rows + k * ROW_SIZE + CC_OFF, cc & 0xFF)
        machine.w32(rig.rows + k * ROW_SIZE + 0x8, (cc ^ 0x5A) & 0xFF)
    unit = 0 if unit_null else rig.unit
    got = machine.call(FUNC, ecx=unit, edx=skill_id & 0xFFFFFFFF, limit=CALL_LIMIT,
                       regs={"ebx": EBX_KEEP, "esi": ESI_KEEP, "edi": EDI_KEEP})
    want = model(machine, unit, skill_id, claim)
    if got != want:
        raise CaseFailure(f"eax={got} want {want} (id {skill_id})")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"eip=0x{machine.mu.reg_read(UC_X86_REG_EIP):08x} want RET_MAGIC")
    for reg, keep in ((UC_X86_REG_EBX, EBX_KEEP), (UC_X86_REG_ESI, ESI_KEEP),
                      (UC_X86_REG_EDI, EDI_KEEP)):
        if machine.mu.reg_read(reg) != keep:
            raise CaseFailure(f"reg 0x{reg:x} clobbered: 0x{machine.mu.reg_read(reg):08x}")
    base = emu.STACK + emu.STACK_SIZE - 0x1000
    if machine.mu.reg_read(UC_X86_REG_ESP) != base:
        raise CaseFailure("stack pointer moved")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261250)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)

    made = 0
    seed = args.seed
    while made < args.count:
        if made < len(FIXED):
            case = FIXED[made]
        else:
            rng = random.Random(seed + made)
            count = rng.randrange(1, NROW)
            skill_id = rng.choice((-2, -1, 0, 0, 1, 2, 3, 4, 5,
                                   0x7FFFFFFF, 0xFFFFFFFF))
            case = (
                skill_id,
                rng.choice((0, 0, 0, 1, 2, 0x7FFFFFFF)),
                rng.choice((-1, 0, 1, 2, 3, 6, 7, rng.randrange(-8, 8))),
                count,
                tuple(rng.choice((-128, -1, 0, 1, 3, 5, 7, 0x7F, 0x80, 0xFF,
                                 rng.randrange(256))) for _ in range(count + 1)),
                rng.random() < 0.1,
                # a zero row base with a positive id would fault the real read
                rng.random() < 0.1 and skill_id == 0,
            )
        skill_id, type_word, cls, count, ccs, unit_null, row_base_zero = case
        try:
            verify(machine, rig, skill_id, type_word, cls, count, ccs,
                   unit_null, row_base_zero)
        except CaseFailure as err:
            raise SystemExit(f"base case failed ({case}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_0056c700 skill_charclass_match")

    if args.mutation_check:
        claims = ("type_guard_dropped", "class_from_plus0", "charclass_unsigned",
                  "count_off_by_one", "byte_offset_wrong", "scale_wrong",
                  "inverted_result")
        for claim in claims:
            caught = False
            for case in FIXED:
                skill_id, type_word, cls, count, ccs, unit_null, row_base_zero = case
                try:
                    verify(machine, rig, skill_id, type_word, cls, count, ccs,
                           unit_null, row_base_zero, claim=claim)
                except CaseFailure:
                    caught = True
                    break
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_0056c700.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()