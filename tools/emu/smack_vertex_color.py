#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_006b9730 (smack_vertex_color) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python smack_vertex_color.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 006b9730

FUN_006b9730 builds a vertex's palette colour (video-drivers.md line for
FUN_006b9730, "as FUN_0050dbe0, at +0x10"; tile-shadow-perspective-blit.md: it
"writes the palette dword at slot+0x10"). Fastcall: ECX a vertex block and one
stack word (RET 4), the alpha; only EDX's low byte is read — the light row. The
three selector bytes at 0x97173a, 0x971738 and 0x971739 (the copies
FUN_006b9710 loads from the driver record) index columns of the 256-by-256 colour
table at 0x971740 — row = light row × 256 — and the merge puts the alpha in the top
byte, then the +0x97173a lookup over +8, +0x971738 over +8's lower half... precisely:
(alpha << 24) | (T[row][sel_3a] << 16) | (T[row][sel_38] << 8) | T[row][sel_39],
stored at the vertex's +0x10; EAX keeps the last looked-up byte. The oracle fills
the table with a deterministic pattern before each run and models the three
lookups, the merge order, the stride and the returned byte; fixed cases cover a
normal row, high bits of EDX that must be ignored, a zero alpha and equal selectors; each planted defect — the alpha merged low, two selector columns swapped,
a wrong row stride, the base off by one, a zeroed answer and the store aimed at
+0x0c — diverges on them. Checks game.exe only: d2d has no smack counterpart here.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ESI
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x6B9730
SELECTOR_BASE = 0x971738               # 38, 39 and 3a read the three columns
TABLE_BASE = 0x971740                  # 256-by-256 bytes, row stride 256
ROW_STRIDE = 0x100
STORE_FIELD = 0x10
STACK_BASE = emu.STACK + emu.STACK_SIZE - 0x1000
ESI_IN = 0xDEADBEEF


class CaseFailure(Exception):
    pass


def table_byte(index, seed):
    """The deterministic byte the test fills TABLE_BASE+index with; the row contributes."""
    row = index >> 8
    return (((index * 7 + row * 17 + seed) & 0x7F) | 0x80) & 0xFF


def selectors(seed):
    """Three distinct selector bytes for a case; each run writes them itself."""
    base = (seed * 13 + 41) & 0xFF
    return base, (base + 0x2B) & 0xFF, (base + 0x87) & 0xFF   # the offsets stay apart


def build(machine, case, seed):
    sel_38, sel_39, sel_3a = selectors(seed)
    machine.w32(SELECTOR_BASE, sel_38 | (sel_39 << 8) | (sel_3a << 16))
    # the table: one whole 64 KiB fill, so any row and column lands on a known byte
    block = bytearray(0x10000)
    for index in range(len(block)):
        block[index] = table_byte(index, seed)
    machine.mu.mem_write(TABLE_BASE, bytes(block))
    vertex = machine.alloc(0x30)
    machine.w32(vertex + STORE_FIELD, 0xD1D1E5A7 & 0xFFFFFFFF)   # a decoy in the slot itself
    machine.w32(vertex + 0xC, 0xF00DBEEF & 0xFFFFFFFF)
    case["_vertex"] = vertex
    case["_sel"] = (sel_38, sel_39, sel_3a)


def expected_colour(case, seed):
    """(the dword the model expects at +0x10, the byte EAX keeps)."""
    sel_38, sel_39, sel_3a = case["_sel"]
    row = case["row"] * ROW_STRIDE
    v3a = table_byte(row + sel_3a, seed)
    v38 = table_byte(row + sel_38, seed)
    v39 = table_byte(row + sel_39, seed)
    return (case["alpha"] & 0xFF) << 24 | v3a << 16 | v38 << 8 | v39, v39


def run_one(machine, world, case):
    seed = case["_seed"]
    build(machine, case, seed)
    mutation = case.get("mutation")
    colour, ret_byte = expected_colour(case, seed)
    if mutation == "alpha_merged_low":
        sel_38, sel_39, sel_3a = case["_sel"]
        row = case["row"] * ROW_STRIDE
        v3a = table_byte(row + sel_3a, seed)
        v38 = table_byte(row + sel_38, seed)
        v39 = table_byte(row + sel_39, seed)
        colour = (v3a << 24) | (case["alpha"] << 16) | (v38 << 8) | v39
    elif mutation == "selector_columns_swapped":
        row = case["row"] * ROW_STRIDE
        sel_38, sel_39, sel_3a = case["_sel"]
        colour = ((case["alpha"] & 0xFF) << 24) | (table_byte(row + sel_38, seed) << 16) \
            | (table_byte(row + sel_3a, seed) << 8) | table_byte(row + sel_39, seed)
    elif mutation == "row_stride_wrong":
        row = case["row"]          # the row's own number instead of row × 256
        sel_38, sel_39, sel_3a = case["_sel"]
        colour = ((case["alpha"] & 0xFF) << 24) | (table_byte(row + sel_3a, seed) << 16) \
            | (table_byte(row + sel_38, seed) << 8) | table_byte(row + sel_39, seed)
    elif mutation == "base_off_by_one":
        row = case["row"] * ROW_STRIDE
        sel_38, sel_39, sel_3a = case["_sel"]
        colour = ((case["alpha"] & 0xFF) << 24) | (table_byte(row + 1 + sel_3a, seed) << 16) \
            | (table_byte(row + sel_38, seed) << 8) | table_byte(row + sel_39, seed)
    elif mutation == "row_ignored":
        sel_38, sel_39, sel_3a = case["_sel"]
        colour = ((case["alpha"] & 0xFF) << 24) | (table_byte(sel_3a, seed) << 16) \
            | (table_byte(sel_38, seed) << 8) | table_byte(sel_39, seed)
    vertex = case["_vertex"]
    machine.call(FUNC, case["alpha"], ecx=vertex,
                 edx=case["row"] | case["edx_high_bits"], limit=200,
                 regs={"esi": ESI_IN})
    diffs = []
    got = int.from_bytes(machine.read(vertex + STORE_FIELD, 4), "little")
    if got != (colour & 0xFFFFFFFF):
        diffs.append(f"+0x10 {got:#010x} != model {colour & 0xFFFFFFFF:#010x}")
    eax = machine.mu.reg_read(UC_X86_REG_EAX) & 0xFFFFFFFF
    want_ret = 0 if mutation == "answer_zeroed" else ret_byte
    if eax != want_ret:
        diffs.append(f"EAX {eax:#x} != model {want_ret:#x}")
    if int.from_bytes(machine.read(vertex + 0xC, 4), "little") != (0xF00DBEEF & 0xFFFFFFFF):
        diffs.append("the word at +0x0c moved")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != STACK_BASE:
        diffs.append(f"ESP {esp:#x} != the entry stack {STACK_BASE:#x}")
    if machine.mu.reg_read(UC_X86_REG_ESI) != ESI_IN:
        diffs.append("esi changed")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append("EIP is not the return magic")
    if diffs:
        raise CaseFailure(f"{mutation or 'model'} ({case['tag']}): " + "; ".join(diffs))


MUTATIONS = [
    ("alpha_merged_low", "the alpha byte merges at +16 instead of the top byte"),
    ("selector_columns_swapped", "the +0x97173a and +0x971738 columns trade places"),
    ("row_stride_wrong", "the row index lands without the ×256 stride"),
    ("base_off_by_one", "the column lookup reads one byte further on"),
    ("answer_zeroed", "a success answers 0 instead of the last looked-up byte"),
    ("row_ignored", "the light row is ignored, always reading row 0"),
]


def fixed_cases():
    """Each case names the bend it pins; each defect diverges on one of them."""
    return [
        {"tag": "normal row", "row": 0x40, "alpha": 0x7F, "edx_high_bits": 0},
        {"tag": "high bits ignored", "row": 0x11, "alpha": 0xFF, "edx_high_bits": 0xABCD0000 & 0xFFFFFFFF},
        {"tag": "zero alpha", "row": 3, "alpha": 0, "edx_high_bits": 0},
        {"tag": "row 255", "row": 0xFF, "alpha": 0x12, "edx_high_bits": 0x00FF0000 & 0xFFFFFFFF},
    ]


def random_case(rng):
    return {"tag": "random",
            "row": rng.randint(0, 255),
            "alpha": rng.randint(0, 0xFF),
            "edx_high_bits": rng.choice([0, rng.getrandbits(32)]) & 0xFFFFFF00}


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
    rng = random.Random(args.seed)
    cases = list(fixed_cases())
    while len(cases) < args.count:
        cases.append(random_case(rng))

    for case_index, case in enumerate(cases):
        case["_seed"] = 0x1000 + 31 * (case_index + 1)
        try:
            run_one(machine, None, case)
        except CaseFailure as err:
            raise SystemExit(f"case {case_index} ({case['tag']}): FAIL: {err}") from None
    print(f"{len(cases)} cases ok for FUN_006b9730 smack_vertex_color")

    if not args.mutation_check:
        return

    uncaught = []
    for name, _ in MUTATIONS:
        caught_at = None
        for case_index, case in enumerate(fixed_cases()):
            bent = dict(case)
            bent["mutation"] = name
            bent["_seed"] = 0x1000 + 31 * (case_index + 1)
            try:
                run_one(machine, None, bent)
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