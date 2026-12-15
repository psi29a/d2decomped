# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004af400 (monster_mode_row) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python monster_mode_row.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004af400

The tracing agent chose the name; collision.md's write-up of the caller
FUN_004b13a0 (the monster's per-frame step) gates on this result, and
combat.md calls the returned row a "get-hit row" of the monster mode table.

FUN_004af400 takes a unit in EDI and returns the client's 12-byte mode row
for it: TAB_A + mode*12 from the table at 0x725220 normally, or TAB_B +
mode*12 from the table at 0x7252e0 when the unit's MonStats2 row (via
FUN_00451fe0(unit+4)) has its bit `mode` set in the eight-byte field at
+0x104, tested against the power-of-two masks at 0x6ce268. When mode is 0
and FUN_0063e8d0 (monster_base_is_78) says so it returns TAB_B as well.
Two class/mode pairs skip the lookup: classes 0xf3 and 0x14d in mode 0xb
get 0x725328; classes 0x21f, 0x220 and 0x23a in mode 0xa get 0x725334. A
null unit, a type other than 1 (monster) or a mode at or past 0x10 returns
0, as does a unit whose MonStats2 lookup fails.

The parallel for players is the unconditional `[0x711e00 + mode*12]` inside
FUN_00463390 (collision.md's command switch); its rows carry the same three
dword fields.

Hooks: FUN_0063e8d0 (RET 8; records unit and mode, returns a scripted flag)
only. MonStats/MonStats2 are fake tables behind game.exe's own pointer at
0x744304 (as act5_search.py does): stride 0x1a8 rows with the MonStats2
index at +0x18, and stride 0x134 rows with the mode-flag field written at
+0x104. Each case builds its tables immediately before the call, since the
global pointer is rewritten per case. --mutation-check plants one defect at
a time in the model; fixed cases must catch each mutant. --count defaults to
200 runs.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x4AF400
BASE78 = 0x63E8D0              # monster_base_is_78 (unit, flag), RET 8
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000   # ESP after the bare RET
TAB_A = 0x725220               # default per-mode rows, stride 12
TAB_B = 0x7252E0               # rows for MonStats2-flagged modes, stride 12
SPECIAL_A_ADDR = 0x725328      # the row for classes 0xf3/0x14d in mode 0xb
SPECIAL_B_ADDR = 0x725334      # the row for classes 0x21f/0x220/0x23a in mode 0xa
A_CLASSES = (0xF3, 0x14D)      # with mode 0xb
B_CLASSES = (0x21F, 0x220, 0x23A)   # with mode 0xa
MS_ROW_STRIDE = 0x1A8          # MonStats.txt row size; MonStats2 index at +0x18
MS2_ROW_STRIDE = 0x134         # MonStats2.txt row size; mode flags (8 bytes) at +0x104


class CaseFailure(Exception):
    pass


class Rig:
    """Hooks monster_base_is_78 and records what it was asked about."""

    def __init__(self):
        self.base78 = False
        self.calls = []

    def hook_up(self, machine):
        machine.hook(BASE78, self._base78, 2)

    def _base78(self, current):
        self.calls.append((current.arg(0), current.arg(1)))
        return int(self.base78)


def build_tables(machine, ids, ms2_flags, n_declared, m_declared):
    """Fake MonStats/MonStats2 tables behind the global pointer at 0x744304.

    `ids` and `ms2_flags` may hold more entries than the declared counts:
    game.exe stops at the bound, so a mutant that ignores it gets a
    deterministically wrong answer instead of reading past the tables.
    """
    mono = machine.alloc(len(ids) * MS_ROW_STRIDE)
    for i, row_id in enumerate(ids):
        machine.w32(mono + 0x18 + i * MS_ROW_STRIDE, row_id & 0xFFFF)
    ms2 = machine.alloc(len(ms2_flags) * MS2_ROW_STRIDE)
    for i, flags in enumerate(ms2_flags):
        machine.w32(ms2 + 0x104 + i * MS2_ROW_STRIDE, flags & 0xFFFF_FFFF)
        machine.w32(ms2 + 0x108 + i * MS2_ROW_STRIDE, (flags >> 32) & 0xFFFF_FFFF)
    tables = machine.alloc(0xC00)
    dt = machine.view("data_tables", tables)
    dt.monstats = mono
    dt.spawn_class_count = n_declared
    dt.monstats2 = ms2
    dt.monstats2_count = m_declared
    machine.w32(0x744304, tables)


def make_case(machine, spec):
    """Build the unit and the fake tables; return everything the model needs."""
    case = {"null": spec.get("kind") == "null",
            "type": spec.get("type", 1),
            "cls": spec.get("cls", 5),
            "mode": spec.get("mode", 3),
            "base78": bool(spec.get("base78", False))}
    unit = machine.alloc(0x100)
    case["unit"] = unit
    view_kind = machine.view("unit", unit)
    view_kind.type, view_kind["class"], view_kind.mode = case["type"], case["cls"], case["mode"]
    kind = spec.get("kind", "plain")
    ids = [7] * 8
    ms2_flags = [0] * 16
    for bit in spec.get("flags_bits", ()):          # the set mode bits of MonStats2 row 7
        ms2_flags[7] |= 1 << bit
    if kind == "cls_over":                          # class past the declared MonStats count
        case.update(kind=kind, n=4, m=16)
        ms2_flags = [0] * 16
        ms2_flags[7] = 1 << spec.get("mode", 2)
        build_tables(machine, ids, ms2_flags, case["n"], case["m"])
    elif kind == "id_over":                         # MonStats2 index past the declared count
        case.update(kind=kind, n=8, m=8)
        ids = list(ids)
        ids[case["cls"]] = 10                       # real memory there; the bound rejects it
        ms2_flags = [0] * 11
        ms2_flags[10] = 1 << spec.get("mode", 4)
        build_tables(machine, ids, ms2_flags, case["n"], case["m"])
    else:
        case.update(kind=kind, n=8, m=16)
        build_tables(machine, ids, ms2_flags, case["n"], case["m"])
    case["ids"], case["ms2_flags"] = ids, ms2_flags
    return case


def lookup_row(case):
    """The MonStats2 row FUN_00451fe0 answers for the unit's class, or None."""
    if not (0 <= case["cls"] < case["n"]):
        return None
    row_id = case["ids"][case["cls"]]
    if row_id < 0 or row_id >= case["m"]:
        return None
    return row_id


def bit_of(case, row, mutation=None):
    """The mode's flag bit in the MonStats2 row's +0x104 field."""
    flags = case["ms2_flags"][row]
    if mutation == "flag_bit_never":
        return 0
    if mutation == "flags_axes_swapped":
        # reads byte +0x104+(mode&7) and takes its bit (mode>>3), which in the
        # little-endian field is bit 8*(mode&7) + (mode>>3) instead of mode.
        return (flags >> (8 * (case["mode"] & 7) + (case["mode"] >> 3))) & 1
    return (flags >> case["mode"]) & 1


def expected(case, mutation=None):
    """The EAX FUN_004af400 must produce for this case."""
    if case["null"]:
        return 0
    if case["type"] != 1:
        return 0
    cls, mode = case["cls"], case["mode"]
    if mode >= 0x10:                       # CMP ESI,0x10 / JGE; cases keep modes non-negative
        return 0
    if mutation != "specials_skipped":
        if cls in A_CLASSES and mode == (0xC if mutation == "special_a_mode_wrong" else 0xB):
            return SPECIAL_A_ADDR
        b_classes = (0x21F, 0x220) if mutation == "b_class_dropped" else B_CLASSES
        if cls in b_classes and mode == 0xA:
            return SPECIAL_B_ADDR
    if mutation == "class_bound_ignored":       # skips FUN_00451fe0's class bound only
        row = case["ids"][cls] if 0 <= cls < len(case["ids"]) else None
    elif mutation == "monstats2_id_bound_ignored":   # its MonStats2-index bound only
        row = case["ids"][cls] if 0 <= cls < case["n"] else None
    else:
        row = lookup_row(case)
    ms2_in_range = mutation == "monstats2_id_bound_ignored" or (row is not None and 0 <= row < case["m"])
    if row is None or not ms2_in_range:
        return 0
    base_a, base_b = TAB_A, TAB_B
    if mutation == "tables_swapped":
        base_a, base_b = base_b, base_a
    if bit_of(case, row, mutation):
        return base_b + mode * 12
    if case["base78"] and (mutation == "zero_base_ignores_mode" or mode == 0):
        return base_b
    return base_a + mode * 12


MUTATIONS = [
    "specials_skipped",         # no class/mode pair gets its dedicated row
    "special_a_mode_wrong",     # the 0xf3/0x14d pair matches mode 0xc instead of 0xb
    "b_class_dropped",          # class 0x23a is missing from the 0x220-group check
    "flag_bit_never",           # the MonStats2 flag field reads as all clear
    "flags_axes_swapped",       # the byte and bit axes of the +0x104 field swap
    "zero_base_ignores_mode",   # monster_base_is_78 picks TAB_B whatever the mode
    "tables_swapped",           # the two row tables exchange their addresses
    "class_bound_ignored",      # a class past the MonStats count still resolves
    "monstats2_id_bound_ignored",   # a MonStats2 index past its count still resolves
]


FIXED_SPECS = [
    ("null_unit", {"kind": "null"}),
    ("wrong_type", {"type": 2, "mode": 3}),
    ("mode_over", {"mode": 0x12}),
    ("special_pair_a", {"cls": 0xF3, "mode": 0xB}),
    ("special_b_last_class", {"cls": 0x23A, "mode": 0xA}),
    ("flag_set_low_mode", {"mode": 3, "flags_bits": [3]}),
    ("flag_set_high_bit", {"mode": 13, "flags_bits": [13]}),
    ("base78_mode_zero", {"mode": 0, "base78": True}),
    ("base78_mid_mode", {"mode": 6, "base78": True}),
    ("cls_bound_ignored", {"kind": "cls_over", "cls": 6, "mode": 2}),
    ("id_bound_ignored", {"kind": "id_over", "cls": 5, "mode": 4}),
]


def run_case(machine, rig, case, mutation=None):
    want = expected(case, mutation)
    got_unit = 0 if case["null"] else case["unit"]
    eax = machine.call(ADDR, regs={"edi": got_unit}, limit=1000)
    mu = machine.mu
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"mode {case['mode']:#x} class {case['cls']:#x}: did not return, "
                          f"eip=0x{mu.reg_read(UC_X86_REG_EIP):08x}")
    if mu.reg_read(UC_X86_REG_ESP) != SP_INIT:
        raise CaseFailure(f"mode {case['mode']:#x} class {case['cls']:#x}: "
                          f"esp=0x{mu.reg_read(UC_X86_REG_ESP):08x} != 0x{SP_INIT:08x}")
    if eax != want:
        raise CaseFailure(f"mode {case['mode']:#x} class {case['cls']:#x}: "
                          f"eax {eax:#x} != {want:#x}")
    row = lookup_row(case)
    base78_asked = (not case["null"] and case["type"] == 1 and case["mode"] == 0
                    and row is not None and not bit_of(case, row))
    if len(rig.calls) != int(base78_asked):
        raise CaseFailure(f"monster_base_is_78 called {len(rig.calls)}x, expected "
                          f"{int(base78_asked)}")
    for asked_unit, asked_mode in rig.calls:
        if asked_unit != got_unit or asked_mode != case["mode"]:
            raise CaseFailure(f"monster_base_is_78 saw {(asked_unit, asked_mode)}")


def random_spec(rng):
    kind = rng.choice(["plain"] * 10 + ["null", "wrong_type", "mode_over"])
    if kind == "null":
        return {"kind": "null"}
    if kind == "wrong_type":
        return {"type": rng.choice([0, 2, 3, 4]), "mode": rng.randrange(16)}
    if kind == "mode_over":
        return {"mode": rng.randrange(0x10, 0x2F)}
    spec = {"cls": rng.randrange(8), "mode": rng.randrange(16)}
    if rng.random() < 0.15:
        spec["cls"] = rng.choice(A_CLASSES + B_CLASSES)
    flags_bits = [spec["mode"]] if rng.random() < 0.5 else []
    flags_bits += [b for b in range(16) if b != spec["mode"] and rng.random() < 0.25]
    spec["flags_bits"] = sorted(set(flags_bits))
    spec["base78"] = rng.random() < 0.3
    return spec


def specs_for(count, seed):
    specs = [(label, dict(spec)) for label, spec in FIXED_SPECS]
    rng = random.Random(seed)
    while len(specs) < count:
        specs.append(("random", random_spec(rng)))
    return specs


def run_case_now(machine, rig, spec, mutation=None):
    """Build a case and check it; the tables must be built this close to the call."""
    case = make_case(machine, dict(spec))
    rig.calls.clear()
    rig.base78 = case["base78"]
    run_case(machine, rig, case, mutation=mutation)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=200)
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
    rig = Rig()
    rig.hook_up(machine)
    specs = specs_for(args.count, args.seed)

    failures = 0
    for index, (label, spec) in enumerate(specs):
        try:
            run_case_now(machine, rig, spec)
        except (CaseFailure, RuntimeError) as e:
            failures += 1
            print(f"case {index} ({label}): FAIL: {e}")
    if failures:
        raise SystemExit(f"{failures} of {len(specs)} cases failed")
    print(f"{len(specs)} cases ok")

    if args.mutation_check:
        uncaught = []
        for mutation in MUTATIONS:
            caught_at = None
            for index, (_, spec) in enumerate(specs):
                try:
                    run_case_now(machine, rig, spec, mutation=mutation)
                except (CaseFailure, RuntimeError):
                    caught_at = index
                    break
            if caught_at is None:
                uncaught.append(mutation)
                print(f"mutant {mutation}: NOT CAUGHT")
            elif caught_at >= len(FIXED_SPECS):
                uncaught.append(mutation)
                print(f"mutant {mutation}: only caught at case {caught_at}, not by a fixed case")
            else:
                print(f"mutant {mutation}: caught by case {caught_at}")
        if uncaught:
            raise SystemExit(f"uncaught mutants: {uncaught}")
        print(f"{len(MUTATIONS)} mutants caught")


if __name__ == "__main__":
    main()