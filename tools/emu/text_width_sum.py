#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005017d0 (text_width_sum) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python text_width_sum.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005017d0

FUN_005017d0 measures a wide string by its glyph widths (frontend-text-box.md:
"measures text by summing glyph-record byte +3; ignores linefeed"; the editbox
display build reads the same loop). ECX the text and EDX a count of units to walk,
plain RET: a zero first word answers 0 at once; otherwise each unit before the NUL
and before the count runs through the glyph finder installed at DAT_0x841da0 (the
code in it calls through the data word), a linefeed unit consumes its slot without
measuring, and each remaining unit adds byte +3 of the record the finder returned.
The sum comes back in EAX; ECX, EDX, EBX, ESI and EDI survive. The oracle
points 0x841da0 at a stub it writes itself that hands back one fake glyph record,
so each measured unit contributes that record's +3 byte; fixed cases cover a text
with a linefeed, a count cutting mid-text, a zero count, an empty text and a
linefeed-only text; each planted defect — the linefeed measured or stopping the
scan, the count compared one too late, the width read from +2, the linefeed not
consuming its slot and the entry NUL gate dropped — diverges on them. Checks
game.exe only: d2d has no D2Win counterpart here.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EDI
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5017D0
FINDER_SLOT = 0x841DA0                   # the data word the code calls through
STUB_CODE = emu.STUB + 0x4000           # past the import-slot region of the stub page
RECORD_CELL = emu.STUB + 0x4010         # data cell holding this case's record pointer
FAKE_RECORD_SIZE = 0x10
LINEFEED = 0xA
STACK_BASE = emu.STACK + emu.STACK_SIZE - 0x1000
EBX_IN, ECX_SENT, EDI_IN = 0x0BADC0DE, 0xF1F2F3F4, 0xFEEDFACE


class CaseFailure(Exception):
    pass


def pattern(size, seed):
    """A block with no zero byte, so any write shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def build(machine, case, seed):
    text = "".join(chr(u) for u in case["units"]).encode("utf-16-le") + b"\0\0"
    text_block = machine.alloc(len(text) + 16)
    machine.mu.mem_write(text_block, text)
    machine.w32(text_block + len(text), 0xFFFFF00D & 0xFFFFFFFF)  # a word past the NUL
    record = machine.alloc(FAKE_RECORD_SIZE)
    machine.mu.mem_write(record, pattern(FAKE_RECORD_SIZE, seed))
    width_byte = case["width_byte"]
    machine.mu.mem_write(record + 3, bytes([width_byte]))         # +3 carries the width
    # The trampoline's immediate stays fixed; the pointer it loads comes from
    # RECORD_CELL at run time, so a cached translation block cannot go stale.
    machine.w32(RECORD_CELL, record)
    machine.mu.mem_write(STUB_CODE, b"\xA1" + struct.pack("<I", RECORD_CELL) + b"\xC3")
    machine.w32(FINDER_SLOT, STUB_CODE)
    case["_text"] = text_block
    return text_block


def predict(case, mutation=None):
    """The width sum the model expects; a bent defect only changes the model."""
    units = case["units"]
    limit = case["limit"]
    width = case["width_byte"]
    per_unit = ((case["width_byte"] + 0x5B) & 0xFF) if mutation == "width_offset_wrong" else width
    gate = limit + 1 if mutation == "count_off_by_one" else limit
    measure_lf = mutation == "lf_measured"
    stop_on_lf = mutation == "stop_on_lf"
    lf_free = mutation == "lf_slot_free"
    total = 0
    used = 0
    index = 0
    while used < gate:
        if index < len(units):
            unit = units[index]
        elif index == len(units) and mutation == "entry_gate_dropped":
            unit = 0xFFFFF00D & 0xFFFFFFFF      # the word past a NUL, measured by the bent model
        else:
            break                                # the real loop stops at the NUL
        if stop_on_lf and unit == LINEFEED:
            break
        if unit != LINEFEED or measure_lf:
            total += per_unit
        index += 1
        if not (lf_free and unit == LINEFEED):
            used += 1
    return total


class World:
    """Stateless by design; the finder stub's record is per-case memory."""

    def __init__(self, machine):
        self.machine = machine


def run_one(machine, world, case):
    seed = case["_seed"]
    build(machine, case, seed)
    mutation = case.get("mutation")
    machine.call(FUNC, ecx=case["_text"], edx=case["limit"], limit=400,
                 regs={"ebx": EBX_IN, "edi": EDI_IN})
    want = predict(case, mutation)
    diffs = []
    eax = machine.mu.reg_read(UC_X86_REG_EAX) & 0xFFFFFFFF
    if eax != (want & 0xFFFFFFFF):
        diffs.append(f"EAX {eax:#x} != model {want & 0xFFFFFFFF:#x}")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != STACK_BASE:
        diffs.append(f"ESP {esp:#x} != the entry stack {STACK_BASE:#x}")
    for name, reg, sent in (("ebx", UC_X86_REG_EBX, EBX_IN), ("edi", UC_X86_REG_EDI, EDI_IN)):
        got = machine.mu.reg_read(reg)
        if got != sent:
            diffs.append(f"{name} changed: {got:#x}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append("EIP is not the return magic")
    if diffs:
        raise CaseFailure(f"{mutation or 'model'} ({case['tag']}): " + "; ".join(diffs))


MUTATIONS = [
    ("lf_measured", "a linefeed unit contributes a width like any other"),
    ("stop_on_lf", "the first linefeed ends the scan"),
    ("count_off_by_one", "the count gate lets one unit past it"),
    ("width_offset_wrong", "the width is read from record +2 instead of +3"),
    ("lf_slot_free", "a linefeed does not consume its count slot"),
    ("entry_gate_dropped", "an empty text still measures a word past the NUL"),
]


def fixed_cases():
    """Each case names the bend it pins; each defect diverges on one of them."""
    return [
        {"tag": "linefeed mid-text", "units": [0x41, LINEFEED, 0x42], "limit": 3, "width_byte": 0x3C},
        {"tag": "count cuts after a linefeed", "units": [LINEFEED, 0x43], "limit": 1, "width_byte": 0x1E},
        {"tag": "zero count", "units": [0x41, 0x42], "limit": 0, "width_byte": 0x7F},
        {"tag": "empty text", "units": [], "limit": 5, "width_byte": 0x2A},
        {"tag": "linefeed-only text", "units": [LINEFEED, LINEFEED], "limit": 4, "width_byte": 0x64},
    ]


def random_case(rng):
    length = rng.randint(1, 8)
    units = [LINEFEED if rng.random() < 0.3 else rng.randint(0x20, 0x7E) for _ in range(length)]
    return {"tag": "random", "units": units,
            "limit": rng.choice([length, max(length - 1, 0), rng.randint(0, length + 2)]),
            "width_byte": rng.randint(1, 0xFE)}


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
    world = World(machine)
    rng = random.Random(args.seed)
    cases = list(fixed_cases())
    while len(cases) < args.count:
        cases.append(random_case(rng))

    for case_index, case in enumerate(cases):
        case["_seed"] = 0x1000 * (case_index + 1)
        try:
            run_one(machine, world, case)
        except CaseFailure as err:
            raise SystemExit(f"case {case_index} ({case['tag']}): FAIL: {err}") from None
    print(f"{len(cases)} cases ok for FUN_005017d0 text_width_sum")

    if not args.mutation_check:
        return

    uncaught = []
    for name, _ in MUTATIONS:
        caught_at = None
        for case_index, case in enumerate(fixed_cases()):
            bent = dict(case)
            bent["mutation"] = name
            bent["_seed"] = 0x1000 * (case_index + 1)
            try:
                run_one(machine, world, bent)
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