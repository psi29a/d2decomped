# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_006b9780 (light_colour_pack) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python light_colour_pack.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 006b9780

FUN_006b9780 packs a light colour. ECX the destination, EDX the light word, one stack word
whose low byte is the alpha (RET 0x4). The light word's low byte picks a 256-byte row of the
256 x 256 table at 0x971740 (the palette FUN_006b96c0 fills, video-drivers.md "Smack texture
tables"); the light word's bytes 1, 2 and 3 index columns inside that row. The packed dword is
alpha in the high byte, then the table byte at column (light >> 8) & 0xff, then the byte at
column (light >> 16) & 0xff, then the byte at column (light >> 24) & 0xff in the low byte; the
function stores it at [dst+0x10] and returns it (the same slot FUN_006b9730 lights a vertex
with). The light byte 0 acts only as the row selector, not as a column. Callers:
FUN_006b63f0 (0x6b6510), FUN_006b6730 (0x6b69db), FUN_006b87a0 (0x6b88db, 0x6b88e8, 0x6b88f5
and 0x6b8902, four sites) and FUN_006b8950 (0x6b8d51); XrefsTo 2026-12-17.

The rig writes a fixed pattern over the 64 KiB table and pre-fills the destination buffer with
junk dwords, so a wrong row, a wrong column, a swapped byte lane, a misplaced alpha or a store
at the wrong offset each diverge. Observations are the returned EAX, the dword at [dst+0x10],
the other 15 dwords of the buffer and the kept registers EBX/ESI/EDI. Seven fixed cases cover
distinct light bytes, alpha 0, an alpha word with high bits set and repeated light bytes; each
planted defect diverges on at least one of them.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (
    UC_X86_REG_EBX,
    UC_X86_REG_EIP,
    UC_X86_REG_ESI,
    UC_X86_REG_ESP,
)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x6B9780
PALETTE = 0x971740         # the 256 x 256 colour table (FUN_006b96c0 fills it in the game)
PAL_LEN = 0x10000
DST_FIELD = 0x10           # the packed colour lands at [dst+0x10]
DST_LEN = 0x40
JUNK = 0xDEADF00D
LIMIT = 2000
EBX_KEEP = 0xEB3EB3EB
ESI_KEEP = 0xE51E51E5
EDI_KEEP = 0xED1ED1ED

# The pattern the rig writes over the table; the model reads the same bytes.
PAL = bytes((((i * 167 + 53) ^ (i >> 8)) & 0xFF) for i in range(PAL_LEN))


class CaseFailure(Exception):
    pass


def fill_palette(machine):
    for off in range(0, PAL_LEN, 4):
        machine.w32(PALETTE + off, int.from_bytes(PAL[off:off + 4], "little"))


def build(machine, spec):
    """Script one case: a junk-filled destination buffer."""
    dst = machine.alloc(DST_LEN)
    for off in range(0, DST_LEN, 4):
        machine.w32(dst + off, JUNK)
    return {"dst": dst, "light": spec["light"] & 0xFFFFFFFF, "alpha": spec["alpha"] & 0xFFFFFFFF}


def predict(case, mutation):
    """What a model of this function produces for one case; `mutation` bends the logic and must
    diverge on some fixed case. Returns (eax, word_at_dst_0x10, other_dwords)."""
    light = case["light"]
    lo = light & 0xFF
    b1 = (light >> 8) & 0xFF
    b2 = (light >> 16) & 0xFF
    b3 = (light >> 24) & 0xFF
    alpha = case["alpha"] & 0xFF
    if mutation == "alpha_from_light_byte3":
        alpha = b3
    if mutation == "alpha_zero":
        alpha = 0
    row = lo << 8
    if mutation == "row_ignored":
        row = 0
    if mutation == "row_off_by_one":
        row = ((lo + 1) & 0xFF) << 8
    c1 = lo if mutation == "first_lookup_uses_row" else b1
    r0 = PAL[row + c1]
    r2 = PAL[row + b2]
    r3 = PAL[row + b3]
    if mutation == "byte_order_swap":
        r2, r3 = r3, r2
    if mutation == "alpha_shift_off":
        eax = (r0 << 16) | (r2 << 8) | r3 | (alpha << 8)
    elif mutation == "eax_stale":
        eax = (r0 << 16) | (alpha << 24) | (r2 << 8)
    else:
        eax = (r0 << 16) | (alpha << 24) | (r2 << 8) | r3
    store_off = 0x14 if mutation == "store_offset" else DST_FIELD
    if mutation == "no_store":
        store_off = None
    others = []
    for off in range(0, DST_LEN, 4):
        if off == DST_FIELD:
            continue
        val = JUNK
        if store_off is not None and off == store_off:
            val = eax
        others.append(val)
    word = JUNK if store_off != DST_FIELD else eax
    return (eax, word, others)


def check(machine, case, mutation=None):
    want = predict(case, mutation)
    eax = machine.call(ADDR, case["alpha"], ecx=case["dst"], edx=case["light"], limit=LIMIT,
                       regs={"ebx": EBX_KEEP, "esi": ESI_KEEP, "edi": EDI_KEEP})
    got = (eax & 0xFFFFFFFF, machine.r32(case["dst"] + DST_FIELD),
           [machine.r32(case["dst"] + off) for off in range(0, DST_LEN, 4) if off != DST_FIELD])
    diffs = []
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run did not return to its caller (eip {machine.mu.reg_read(UC_X86_REG_EIP):08x})")
    base = emu.STACK + emu.STACK_SIZE - 0x1000
    if machine.mu.reg_read(UC_X86_REG_ESP) != base:
        diffs.append(f"stack pointer after return: got {machine.mu.reg_read(UC_X86_REG_ESP):#010x}, want {base:#010x}")
    if got[0] != want[0]:
        diffs.append(f"eax: got {got[0]:#010x}, model says {want[0]:#010x}")
    if got[1] != want[1]:
        diffs.append(f"[dst+{DST_FIELD:#x}]: got {got[1]:#010x}, model says {want[1]:#010x}")
    if got[2] != want[2]:
        diffs.append(f"other dwords: got {got[2]}, model says {want[2]}")
    for register, keep in ((UC_X86_REG_EBX, EBX_KEEP), (UC_X86_REG_ESI, ESI_KEEP)):
        after = machine.mu.reg_read(register) & 0xFFFFFFFF
        if after != keep:
            diffs.append(f"register {register:#x}: got {after:#010x}, expected {keep:#010x}")
    if diffs:
        raise CaseFailure(f"{mutation or 'model'}: " + "; ".join(diffs))


# Fixed scenarios: distinct light bytes, repeated bytes, alpha 0, an alpha word with high bits
# set and the low byte 0xff.
FIXED_CASES = [
    {"light": 0x00112233, "alpha": 0xAB},
    {"light": 0xFF000000, "alpha": 0x00},
    {"light": 0x00000000, "alpha": 0x123456FF},
    {"light": 0xA5A5A5A5, "alpha": 0x01},
    {"light": 0x01020304, "alpha": 0x80},
    {"light": 0x00FFFFFF, "alpha": 0x0F},
    {"light": 0x7F804020, "alpha": 0xFFFFFFFF},
]

# Model defects; each must diverge from the real code on at least one fixed case.
MUTATIONS = [
    ("alpha_shift_off", "the alpha lands in bits 8-15 of the packed dword instead of the high byte"),
    ("alpha_from_light_byte3", "the alpha comes from the light word's byte 3 instead of the stack word"),
    ("alpha_zero", "the packed dword carries alpha 0"),
    ("row_ignored", "the row selector is 0 instead of the light word's low byte"),
    ("row_off_by_one", "the row selector is the light low byte plus one"),
    ("first_lookup_uses_row", "the first column lookup uses the row byte instead of light byte 1"),
    ("byte_order_swap", "the lanes of light bytes 2 and 3 are swapped in the packed dword"),
    ("eax_stale", "the low byte lane (light byte 3's table byte) is missing from the result"),
    ("store_offset", "the packed dword is stored at [dst+0x14] instead of [dst+0x10]"),
    ("no_store", "the function returns the packed dword but stores nothing"),
]


def random_case(rng):
    return {"light": rng.randrange(0, 0x1_0000_0000),
            "alpha": rng.choice((0, 1, 0xFF, 0x12345600 | rng.randrange(0, 0x100),
                                 rng.randrange(0, 0x1_0000_0000)))}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=20261217)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    fill_palette(machine)
    rng = random.Random(args.seed)
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        cases.append(random_case(rng))

    for case_index, spec in enumerate(cases):
        case = build(machine, spec)
        try:
            check(machine, case)
        except CaseFailure as e:
            raise SystemExit(f"case {case_index}: FAIL: {e}") from None
    print(f"{len(cases)} cases ok")

    if not args.mutation_check:
        return

    uncaught = []
    for name, _ in MUTATIONS:
        caught_at = None
        for case_index, spec in enumerate(FIXED_CASES):
            case = build(machine, spec)
            try:
                check(machine, case, mutation=name)
            except CaseFailure:
                caught_at = case_index
                break
        if caught_at is None:
            print(f"mutant {name}: NOT CAUGHT")
            uncaught.append(name)
        else:
            print(f"mutant {name}: caught by fixed case {caught_at}")

    if uncaught:
        raise SystemExit(f"mutants not caught: {', '.join(uncaught)}")


if __name__ == "__main__":
    main()