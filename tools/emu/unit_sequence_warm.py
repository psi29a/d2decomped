# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004afb60 (unit_sequence_warm) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python unit_sequence_warm.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004afb60

FUN_004afb60 takes the unit in EDI (collision.md batch 14 confirms both call
sites in FUN_004aff60 load it from their own unit) and has no stack arguments,
plain RET: it reads the unit's sequence with FUN_006633b0 and its length with
FUN_006633d0 — units.md:40 has the length as rows << 8 — then, for each row of
the signed row count, calls the four-output sequence-row reader FUN_00663410
with (sequence, row << 8, row << 8, and four output pointers), keeps only the
first output in unit +0x10 (the frame-data field units.md:47 reads) and then
calls gfx_unit_mode_load (FUN_00470610) with the unit and zero. The net effect
is collision.md's description: it walks each row of the sequence once, caching its
mode's graphics; +0x10 ends on the last row's frame value, not restored. A row
count of 0 or less skips the loop with both reads done. The oracle hooks the
four callees, scripts the sequence pointer and length word per case, writes a
distinct first-output value per row from the reader stub, and compares the
tagged call log with a Python model, the +0x10 store afterwards (and the stray
write trap at +0x14), the returned EAX — the mode-load stub's answer along the
loop path, the length word when the guard skips it — and the post-call ESP.
Six planted defects — an unshifted row argument, a skipped first row, dropped
mode loads, a wrong store offset, an incremented "to" argument and one extra
iteration — each diverge on a fixed case. Checks game.exe only; d2d has no
counterpart yet.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4AFB60
SEQ_GET = 0x6633B0              # the unit's sequence pointer
ROWS_GET = 0x6633D0             # the length word; rows = signed (word >> 8)
ROW_READ = 0x663410             # stack (sequence, from << 8, to << 8, four output pointers)
MODE_LOAD = 0x470610            # gfx_unit_mode_load: ECX unit, EDX 0, no stack words
SENTINEL = 0xDEADBEEF           # the pre-set +0x10 value a warm run must replace
STRAY_OFFSET = 0x14             # one word past the store field; nothing may write it
ROW_BASE = 0x4000               # scripted first-output values: base + row * 0x100
MODE_RET = 0xB00B               # what the mode-load stub answers back
MASK32 = 0xFFFFFFFF
UNIT_SIZE = 0x20

MUTATIONS = ("shift_missing", "first_row_skipped", "mode_load_skipped",
             "out_offset_wrong", "row_to_incremented", "extra_iteration",
             "delayed_store")

mutation = None


class CaseFailure(Exception):
    pass


def signed(word):
    """A 32-bit word as a signed count, the way SAR does."""
    word &= MASK32
    return word - 0x100000000 if word >= 0x80000000 else word


def fixed_cases():
    """Three rows with distinct outputs, one row, a zero guard and a negative length."""
    return [
        {"seq": 0x12AB7C, "value": (3 << 8) | 0x77},
        {"seq": 0x5A5A5A5A, "value": 1 << 8},
        {"seq": 0x12345, "value": 0},
        {"seq": 0x777, "value": 0xFFFFFFE0},
    ]


def random_case(rnd):
    """A random small row count plus a low-word decoration, and rare negatives."""
    rows = rnd.randrange(-2, 6) if rnd.random() < 0.2 else rnd.randrange(7)
    low = rnd.randrange(0x100)
    return {"seq": rnd.choice([0x12AB7C, 0, 0xFFFFF0]), "value": ((rows << 8) | low) & MASK32}


def model(case, unit):
    """The call log and the (offset, value) store for one scripted case."""
    rows = signed(case["value"]) >> 8
    if mutation == "extra_iteration":
        rows += 1
    seq = case["seq"]
    log = []
    for row in range(max(rows, 0)):
        shift = row << 8
        if mutation == "shift_missing":
            from_arg = to_arg = row
        else:
            from_arg = to_arg = shift
        if mutation == "row_to_incremented":
            to_arg = (row + 1) << 8
        log.append(("row", seq, from_arg & MASK32, to_arg & MASK32))
        if not (mutation == "mode_load_skipped" and row == max(rows - 1, 0)):
            if mutation == "delayed_store":
                model_mode = SENTINEL if row == 0 else ROW_BASE + (row - 1) * 0x100
            else:
                model_mode = ROW_BASE + row * 0x100
            log.append(("mode_load", unit, 0, model_mode & MASK32))
    store = None
    if rows > 0:
        value = ROW_BASE + (rows - 1) * 0x100
        offset = 0x14 if mutation == "out_offset_wrong" else 0x10
        store = (offset, value)
    if mutation == "first_row_skipped" and log:
        del log[:2]
    return log, store


def check_one(machine, state, case):
    """Script one case, run the function and compare with the model."""
    unit = state["unit"]
    machine.w32(unit + 0x10, SENTINEL)
    machine.w32(STRAY_OFFSET + unit, 0)
    state["seq"] = case["seq"]
    state["value"] = case["value"]
    state["log"].clear()
    state["row_count"] = 0
    got = machine.call(FUNC, limit=4000, regs={"edi": unit})
    log, store = model(case, unit)
    rows = signed(case["value"]) >> 8
    want_eax = (state["mode_ret"] if rows > 0 else case["value"]) & MASK32
    if state["log"] != log:
        raise CaseFailure(f"case {case!r}: call log {state['log']}, model {log}")
    if store is None:
        if machine.r32(unit + 0x10) != SENTINEL:
            raise CaseFailure(f"case {case!r}: +0x10 changed on the guard path")
    else:
        offset, value = store
        actual = machine.r32(unit + offset) & MASK32
        if actual != value:
            raise CaseFailure(f"case {case!r}: store at +{offset:#x} is {actual:#x}, expected {value:#x}")
    stray = machine.r32(unit + STRAY_OFFSET) & MASK32
    if stray and mutation != "out_offset_wrong":
        raise CaseFailure(f"case {case!r}: stray write at +{STRAY_OFFSET:#x}: {stray:#x}")
    if got != want_eax:
        raise CaseFailure(f"case {case!r}: returned {got:#x}, expected {want_eax:#x}")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
        raise CaseFailure(f"case {case!r}: post-call ESP {esp:#x}")


def check(machine, count):
    """Run the fixed cases and random padding up to count; returns the case count."""
    state = {"log": [], "unit": machine.alloc(UNIT_SIZE), "seq": 0, "value": 0,
             "row_count": 0, "mode_ret": MODE_RET}

    def seq_get(_emu):
        """The sequence getter: answers the scripted pointer."""
        return state["seq"]

    def rows_get(_emu):
        """The length getter: answers the scripted word."""
        return state["value"]

    def row_read(_emu):
        """The row reader: log its three value arguments, write the scripted outputs."""
        state["log"].append(("row", _emu.arg(0), _emu.arg(1), _emu.arg(2)))
        index = state["row_count"]
        state["row_count"] += 1
        first = (ROW_BASE + index * 0x100) & MASK32
        for slot, value in ((3, first), (4, 0xF1F1F1F1), (5, 0xE2E2E2E2), (6, 0xC3C3C3C3)):
            machine_ptr = _emu.arg(slot)
            if machine_ptr:
                _emu.w32(machine_ptr, value)
        return 0

    def mode_load(_emu):
        """gfx_unit_mode_load: log the pair and answer a fixed word."""
        state["log"].append(("mode_load", _emu.mu.reg_read(UC_X86_REG_ECX) & MASK32,
                             _emu.mu.reg_read(UC_X86_REG_EDX) & MASK32,
                             _emu.r32((_emu.mu.reg_read(UC_X86_REG_ECX) & MASK32) + 0x10) & MASK32))
        return state["mode_ret"]

    machine.hook(SEQ_GET, seq_get, 0)
    machine.hook(ROWS_GET, rows_get, 0)
    machine.hook(ROW_READ, row_read, 7)
    machine.hook(MODE_LOAD, mode_load, 0)
    rnd = random.Random(20261217)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rnd))
    for entry in cases:
        check_one(machine, state, entry)
    return len(cases)


def main():
    """Parse the arguments, verify the exe and run (with --mutation-check, then each defect)."""
    global mutation
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.exe is None:
        env = os.environ.get("D2_GAME_EXE")
        args.exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    count = max(args.count, len(fixed_cases()))
    if hashlib.sha256(args.exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit("requires stock game.exe 1.14d (1.14.3.71)")
    print(f"ok: {check(emu.Emu(str(args.exe)), count)} cases for FUN_004afb60 unit_sequence_warm")
    if args.mutation_check:
        for name in MUTATIONS:
            mutation = name
            try:
                check(emu.Emu(str(args.exe)), count)
            except CaseFailure as err:
                print(f"caught: {name} ({err})")
            else:
                print(f"NOT CAUGHT: {name}")
                raise SystemExit(1)


if __name__ == "__main__":
    main()