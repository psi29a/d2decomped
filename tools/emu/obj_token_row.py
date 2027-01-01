# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_0065b570 (obj_token_row) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python obj_token_row.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0065b570

FUN_0065b570(class, kind) - two stack words, `ret 8` - is the object
counterpart of `plr_token_row` (FUN_0065b480) and `monmode_row`
(FUN_0065b500): it picks a row of the merged objtype/objmode token tables
that TXT_AllocTxt_objtype_objmode stores (tok_merge.py: ObjTypeMode
0x96d4d0, ObjMode 0x96d4d4, count 0x96d4c8; compcode.md "Object", gfx.md
the type-token cache). Its four callers are FUN_0064f5b0 (twice), the
token-cache init FUN_004da790 at `0x4da863` and cof_base_token
(FUN_004daa00) at `0x4daa17`, XrefsTo measured 2026-12-26. It:

- answers 0 when class is at or above the count (an unsigned compare, so
  a huge class answers 0);
- kind 0 computes class * 0x34 + [0x96d4d0], kind 1 the same over
  [0x96d4d4], and answers the row pointer; any other kind answers 0 with
  nothing else run;
- a computed address of zero is fatal - line 0x139 (kind 0) or 0x13c
  (kind 1) through FUN_00408090, then FUN_00408a60 with the empty string
  at 0x6cc837 and the line hook's answer pushed to it, then FUN_00681e09
  with -1. Stock exit does not return; under a hook that answers, the code
  falls through into the kind-0 block, so the answer becomes
  (exit hook's answer) * 0x34 + [0x96d4d0].

The oracle hooks only the diagnostic trio; the function itself and its two
table reads run as game.exe wrote them. Every case pre-plants the count and
both table bases into sentinel-filled blocks, then compares the answer in
EAX, the ordered diagnostic log, EBP / ESP and both blocks byte for byte
(the function reads no row content and writes nothing). Fixed cases cover
the two kinds' happy paths, an unsigned out-of-range class, kind 2, and a
zero-row fatal for each kind including its fall-through answer; random
cases re-roll them. Every mutation must be caught by a fixed case, so
`--count 1` proves the same thing as the default run.

No MPQs are read.
"""
import argparse
import hashlib
import os
import random
from collections import namedtuple
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EBP, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x65B570                # the object token row getter itself
COUNT = 0x96D4C8               # the merged table's row count
TYPE_BASE = 0x96D4D0           # ObjTypeMode: kind 0's table base
MODE_BASE = 0x96D4D4           # ObjMode: kind 1's table base
STRIDE = 0x34                  # the record size (compcode.md)
DIAG_LINES = {0: 0x139, 1: 0x13C}     # the assert line per kind
REPORT_STRING = 0x6CC837       # the empty string, then "Diablo 2.EXE"
ASSERT_RETURN = 0xCAFEBABE     # what the FUN_00408090 hook hands back
FATAL_RETURN = 0x20000000      # what the FUN_00681E09 hook answers; the fall-through multiplies it
FATAL_STATUS = (-1) & 0xFFFFFFFF
MASK = 0xFFFFFFFF
TABLE_SIZE = 0x200             # sentinel-filled room for ten rows per table
LIMIT = 100_000

MUTATIONS = (
    "the_count_gate_is_signed",            # a huge class walks the table instead of answering 0
    "the_kind_bases_are_swapped",          # kind 0 reads ObjMode and kind 1 ObjTypeMode
    "the_row_stride_moves",                # rows are 0x30 bytes, not 0x34
    "the_zero_row_is_not_fatal",           # a zero row address answers 0 with no diagnostics
    "the_kind_1_line_moves",               # kind 1's miss cites line 0x139
    "the_kind_gate_accepts_anything",      # a kind above 1 reads the mode table too
)

Case = namedtuple("Case", "cls kind count type_base mode_base")


class Budget(Exception):
    """The guest ran out of instruction budget before its return stub."""


def sentinel(seed, size):
    """Non-zero filler, so a write anywhere in a table shows up."""
    return bytes((((i * 2654435761 + seed * 40503) >> 16) & 0xFF) or 0x5B
                 for i in range(size))


def model(case, mutation):
    """The (answer, diagnostic log) under a mutation; the real flow is the
    no-mutation path. `base` follows the kind the mutant reads."""
    calls = []
    kind = case.kind
    # the defect lets any kind read a table; kind 2 then reads the mode one
    gate_defect = mutation == "the_kind_gate_accepts_anything" and kind not in (0, 1)
    if kind not in (0, 1) and not gate_defect:
        return 0, calls
    in_range = case.cls < case.count
    if not in_range and mutation != "the_count_gate_is_signed":
        return 0, calls
    base = case.type_base if kind == 0 else case.mode_base
    if mutation == "the_kind_bases_are_swapped" and kind in (0, 1):
        base = case.mode_base if kind == 0 else case.type_base
    stride = 0x30 if mutation == "the_row_stride_moves" else STRIDE
    row = (case.cls * stride + base) & MASK
    if row != 0:
        return row, calls
    if mutation == "the_zero_row_is_not_fatal":
        return 0, calls
    line = DIAG_LINES[kind] if kind in DIAG_LINES else DIAG_LINES[1]
    if kind == 1 and mutation == "the_kind_1_line_moves":
        line = DIAG_LINES[0]
    calls.append(("line", line))
    calls.append(("report", REPORT_STRING, ASSERT_RETURN))
    calls.append(("fatal", FATAL_STATUS))
    # stock exit does not return; under the hook the code falls through
    # into the kind-0 block and answers that computed address
    return ((FATAL_RETURN * stride + case.type_base) & MASK), calls


class Rig:
    """One emulated game.exe with the diagnostic trio hooked."""

    def __init__(self, machine):
        self.machine = machine
        self.calls = []
        self.type_block = machine.alloc(TABLE_SIZE)
        self.mode_block = machine.alloc(TABLE_SIZE)
        self.type_pre = sentinel(17, TABLE_SIZE)
        self.mode_pre = sentinel(29, TABLE_SIZE)
        mu = machine.mu
        mu.mem_write(self.type_block, self.type_pre)
        mu.mem_write(self.mode_block, self.mode_pre)
        machine.hook(0x408090, self.on_line, 0)
        machine.hook(0x408A60, self.on_report, 0)
        machine.hook(0x681E09, self.on_fatal, 1)

    def on_line(self, emu_obj):
        self.calls.append(("line", emu_obj.arg(0)))
        return ASSERT_RETURN

    def on_report(self, emu_obj):
        self.calls.append(("report", emu_obj.arg(0), emu_obj.arg(1)))
        return 0

    def on_fatal(self, emu_obj):
        self.calls.append(("fatal", emu_obj.arg(0)))
        return FATAL_RETURN

    def run(self, case):
        """One call against the real code. Returns every observation."""
        machine = self.machine
        machine.w32(COUNT, case.count)
        machine.w32(TYPE_BASE, self.type_block if case.type_base else 0)
        machine.w32(MODE_BASE, self.mode_block if case.mode_base else 0)
        self.calls.clear()
        try:
            ret = machine.call(ADDR, case.cls, case.kind, limit=LIMIT)
        except RuntimeError as err:
            raise Budget(str(err)) from None
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise Budget("the call did not stop at the return stub")
        mu = machine.mu
        return {
            "log": list(self.calls),
            "ret": ret,
            "ebp": mu.reg_read(UC_X86_REG_EBP),
            "esp_ok": mu.reg_read(UC_X86_REG_ESP) == emu.STACK + emu.STACK_SIZE - 0x1000,
            "type_block": machine.read(self.type_block, TABLE_SIZE),
            "mode_block": machine.read(self.mode_block, TABLE_SIZE),
        }


def compare(number, case, got, mutation):
    """The answer, the diagnostic log, EBP / ESP and both tables against the
    model's. Raises on the first difference."""
    want_ret, want_calls = model(case, mutation)
    if got["ret"] != want_ret & MASK:
        raise SystemExit(f"case {number}: answer {got['ret']:#x}, model {want_ret & MASK:#x}")
    if tuple(got["log"]) != tuple(want_calls):
        raise SystemExit(f"case {number}: call log differs:\n  got  {got['log']}\n  want {list(want_calls)}")
    if got["ebp"] != 0:
        raise SystemExit(f"case {number}: clobbered EBP: {got['ebp']:#x}")
    if not got["esp_ok"]:
        raise SystemExit(f"case {number}: the stack pointer did not come back")
    for name, pre in (("type_block", 17), ("mode_block", 29)):
        if got[name] != sentinel(pre, TABLE_SIZE):
            idx = next(k for k in range(TABLE_SIZE) if got[name][k] != sentinel(pre, TABLE_SIZE)[k])
            raise SystemExit(f"case {number}: {name} differs at offset {idx:#x}")


def fixed_cases(rig):
    tb, mb = rig.type_block, rig.mode_block
    return [
        # both kinds' happy paths over sentinel-filled tables
        Case(2, 0, 4, tb, mb),
        Case(1, 1, 4, tb, mb),
        # an unsigned class above the count answers 0 before any table read
        Case(MASK, 0, 4, tb, mb),
        # a kind above 1 answers 0 with nothing run
        Case(0, 2, 4, tb, mb),
        # kind 0 over a zero table base and class 0: fatal at line 0x139,
        # then the fall-through answer
        Case(0, 0, 4, 0, mb),
        # kind 1 over a zero ObjMode: fatal at line 0x13c, then the same
        # fall-through (it adds the real ObjTypeMode base)
        Case(0, 1, 4, tb, 0),
    ]


def random_case(rng, rig):
    """Random shapes: any class including out-of-range ones, any kind byte,
    and either table base present or null."""
    cls = rng.choice([rng.randrange(0, 8), rng.randrange(1 << 32), MASK])
    kind = rng.choice([0, 0, 1, 1, rng.randrange(1 << 32)])
    count = rng.choice([0, 1, 4, 8, rng.randrange(1 << 32)])
    type_base = rig.type_block if rng.random() < 0.8 else 0
    mode_base = rig.mode_block if rng.random() < 0.8 else 0
    return Case(cls, kind, count, type_base, mode_base)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261226)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0 (the fixed cases always run)")

    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    fixed = fixed_cases(rig)
    rng = random.Random(args.seed)
    cases = list(fixed) + [random_case(rng, rig) for _ in range(max(args.count - len(fixed), 0))]

    def check(number, case, mutation):
        compare(number, case, rig.run(case), mutation)

    for number, case in enumerate(cases):
        check(number, case, None)
    print(f"ok: {len(cases)} cases for FUN_{ADDR:08x} (obj_token_row)")

    if args.mutation_check:
        caught = 0
        for mutation in MUTATIONS:
            bad = None
            for number, case in enumerate(cases):
                try:
                    check(number, case, mutation)
                except Budget as err:
                    raise SystemExit(f"FAIL {err}") from None
                except SystemExit as err:
                    bad = str(err)
                    break
            if bad is None:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            caught += 1
            print(f"caught FUN_{ADDR:08x}.{mutation}: {bad}")
        print(f"ok: {caught} mutations caught for FUN_{ADDR:08x}")


if __name__ == "__main__":
    main()