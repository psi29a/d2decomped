# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_006657c0 (class_row_lookup) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python class_row_lookup.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 006657c0

FUN_006657c0 picks one byte from the chartemplate rows d2d_chartemplate_txt_load
loads (the block pointer at [0x96d600], its count at 0x96d604; the row-base
table at 0x96d500 comes from FUN_00664b10). The type arrives in ECX and a slot
index in EDX (the call site is d2d_client_create: the record's class argument
byte is the type, and [game+0x1d28]+0xc via FUN_0053fea0 is the slot; this
returns into record +8; see net-join.md). Plain `ret`, EAX zero-extended.

The stock body reads a per-slot integer from [0x96d500 + 4*EDX], adds the
type minus one to get a row index, bounds-checks it (signed) against the
dword at [0x96d604] and returns the byte at [0x96d600] + idx * 0xf0 + 0x1e.
A type of zero or less aborts on assert id 0xf5; an index past the bound
aborts on id 0xf8, through the same reporter (string 0x6cc837, exit -1).
All three globals are zero at boot and filled by chartemplate.txt only when
it loads, so this test scripts them itself with a fake row array and data.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x6657C0
ROW_BASES = 0x96D500          # dword per slot: the starting row index
DATA_BASE = 0x96D600          # pointer to the byte rows
LIMIT_ADDR = 0x96D604         # signed bound on idx
ROW_STRIDE = 0xF0             # IMUL EAX,EAX,0xf0
CLASS_OFF = 0x1E              # the byte inside each row
SLOTS = 4                     # how many row-base dwords this test scripts
ROWS = 64                     # data rows scripted per case
FILL = 0x5A


class FatalAssertPath(Exception):
    pass


class CaseFailure(Exception):
    pass


def stock_index(case):
    """Row index the stock code computes before the bound check."""
    return case["row_bases"][case["slot"]] + case["type"] - 1


def predict(case):
    """What must happen, from inputs only."""
    if case["type"] <= 0:
        return ("abort", 0xF5)
    idx = stock_index(case)
    if idx >= case["limit"]:
        return ("abort", 0xF8)
    return ("byte", case["data"][idx * ROW_STRIDE + CLASS_OFF])


def mutated_predict(name, case):
    """What a bent model would expect; each bend must diverge somewhere."""
    idx = stock_index(case)
    if name == "bound_check_ignored":              # out-of-range rows are read anyway
        return ("byte", case["data"][min(idx * ROW_STRIDE + CLASS_OFF, len(case["data"]) - 1)])
    at = idx * ROW_STRIDE
    if name == "index_off_by_one":                 # the type minus one is forgotten
        at += ROW_STRIDE
    elif name == "stride_is_8":                    # rows step by 8 bytes instead
        at = idx * 8
    elif name == "class_offset_zeroed":            # the +0x1e inside the row is dropped
        at -= CLASS_OFF
    return ("byte", case["data"][at])


# Model defects; each must diverge from the real code on at least one fixed case.
MUTATIONS = {
    "bound_check_ignored": "the bound against 0x96d604 never fires",
    "index_off_by_one": "the type minus one is forgotten before indexing",
    "stride_is_8": "rows step by 8 bytes instead of 0xf0",
    "class_offset_zeroed": "the class byte sits at the row start, not +0x1e",
}


class Rig:
    """Hooks the assert path so a bound violation is observed as an event."""

    def __init__(self, machine):
        self.abort_id = None
        machine.hook(0x408090, self.on_assert_alloc, 0)
        machine.hook(0x408A60, self.noop, 0)       # both abort paths report via this pair
        machine.hook(0x681E09, self.on_exit, 0)

    def on_assert_alloc(self, e):
        self.abort_id = e.r32(e.mu.reg_read(__import__("unicorn.x86_const", fromlist=["UC_X86_REG_ESP"]).UC_X86_REG_ESP) + 4)
        return 0

    def noop(self, e):
        return 0

    def on_exit(self, e):
        raise FatalAssertPath()


def scenario(machine, case):
    """Script the three globals and the data region; returns nothing."""
    for slot in range(SLOTS):
        value = case["row_bases"][slot]
        machine.w32(ROW_BASES + 4 * slot, value)
    span = machine.alloc(ROWS * ROW_STRIDE)
    for i, byte in enumerate(case["data"]):
        machine.mu.mem_write(span + i, bytes([byte & 0xFF]))
    case["data_span"] = span
    machine.w32(DATA_BASE, span)
    machine.w32(LIMIT_ADDR, case["limit"])


def fill_data(rng):
    return [rng.randrange(256) for _ in range(ROWS * ROW_STRIDE)]


def patch(case, idx, value):
    case["data"][idx * ROW_STRIDE + CLASS_OFF] = value


def make_case(rng):
    row_bases = [rng.randrange(0, 6) for _ in range(SLOTS)]
    slot = rng.randrange(SLOTS)
    type_ = rng.choice([rng.randrange(1, 40), rng.randrange(1, 256)])
    limit = rng.randrange(1, ROWS)
    idx = row_bases[slot] + type_ - 1
    if idx >= limit:                               # keep the read inside the scripted rows
        limit = min(limit + idx, ROWS - 1)
        idx = min(idx, limit - 1)
        type_ = idx - row_bases[slot] + 1
    data = fill_data(rng)
    case = {"row_bases": row_bases, "slot": slot, "type": type_, "limit": limit,
            "data": data}
    patch(case, stock_index(case), rng.randrange(256))
    return case


# Fixed scenarios: both bounds and one clean read per defect.
def fixed_case(row_bases, slot, type_, limit, patches):
    data = [FILL] * (ROWS * ROW_STRIDE)
    case = {"row_bases": row_bases, "slot": slot, "type": type_, "limit": limit,
            "data": data}
    for idx, value in patches:
        patch(case, idx, value)
    return case


FIXED_CASES = [
    fixed_case([2, 0, 0, 0], 0, 3, 10, [(4, 0xA7)]),      # clean read of cell (2+3-1)=4
    fixed_case([8, 0, 0, 0], 0, 30, 10, []),              # idx 37 >= limit: abort 0xF8
    fixed_case([0, 0, 0, 0], 0, 0, 10, []),               # type zero: abort 0xF5
    fixed_case([0, 5, 0, 0], 1, 2, 40, [(6, 0x3C)]),      # another slot; mutant strided reads differ
]


def check_case(machine, case, rig):
    scenario(machine, case)
    want = predict(case)                          # from inputs, before the call

    try:
        got = machine.call(ADDR, ecx=case["type"], edx=case["slot"]) & 0xFF
        raised = False
    except FatalAssertPath:
        got = None
        raised = True

    diffs = []
    if want[0] == "abort":
        if not (raised and rig.abort_id == want[1]):
            diffs.append(f"abort path ran={raised}, id={rig.abort_id:#x}; the model wants {want}")
    else:
        if raised or got != want[1]:
            diffs.append(f"returned {got:#02x}, the model says {want[1]:#02x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def mutated_check(machine, name, case):
    """One bent-expectation run against the real function; None when it matches."""
    scenario(machine, case)
    try:
        got = machine.call(ADDR, ecx=case["type"], edx=case["slot"]) & 0xFF
        raised = False
    except FatalAssertPath:
        got = None
        raised = True
    bent = mutated_predict(name, case)
    if not raised and got == bent[1]:
        return None                               # every index stays inside the scripted rows
    real = "abort" if raised else f"{got:#02x}"
    return f"the real run gave {real}, the bent model says {bent[1]:#02x}"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=50)
    parser.add_argument("--seed", type=int, default=20261213)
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
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    for index, case in enumerate(cases):
        rig = Rig(machine)
        try:
            check_case(machine, case, rig)
        except CaseFailure as e:
            raise SystemExit(f"case {index}: FAIL: {e}") from None
    print(f"ok: {len(cases)} calls of FUN_006657c0")

    if not args.mutation_check:
        return

    uncaught = []
    for name, reason in MUTATIONS.items():
        caught_at = None
        for index, case in enumerate(cases):
            problem = mutated_check(machine, name, case)
            if problem is not None:
                caught_at = f"case {index} ({reason}): {problem}"
                break
        if caught_at is None:
            uncaught.append(name)
            print(f"NOT caught {name}: {reason}")
        else:
            print(f"caught {name}: {caught_at}")

    if uncaught:
        raise SystemExit("mutations not caught: " + ", ".join(uncaught))


if __name__ == "__main__":
    main()