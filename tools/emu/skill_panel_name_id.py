# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004e6e30 (skill_panel_name_id) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python skill_panel_name_id.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004e6e30

FUN_004e6e30 takes EAX a Skills.txt row index and answers the string id of
the name the character panel draws for it (char-panel.md: "Name: SkillDesc
`str alt` (FUN_004e6e30: +0xe; 0x1506 \"an evil force\" if missing)"; its caller
is FUN_004ed570, which upper-cases and draws the result). The walk is the one
skills.md documents for the picker rows: with `tables` at [0x744304], an index
outside `[0, [tables+0xba0])` fails; the Skills row is
`[tables+0xb98] + index*0x23c` and a null row fails; its SkillDesc short at
`+0x194` sign-extended must sit in `[0, [tables+0xb94])`; the SkillDesc row is
`[tables+0xb8c] + desc*0x120`, a null one fails, and the word at its `+0xe` —
the "str alt" field — comes back in AX. Any failed step answers 0x1506 instead.
The oracle scripts those four table slots and both row arrays in memory, then
models each step; fixed cases cover a valid middle index, a negative index, an
index at the Skills count, a negative SkillDesc short whose unsigned reading
would fit, a SkillDesc at its own count, a null Skills base and a null SkillDesc base at index 0. Seven planted
defects — clamping a negative index, each of the two counts letting one past,
an unsigned read of the short, the wrong row stride and reading +0x10 instead
of +0xe — each diverge on a fixed case. Checks game.exe only: d2d has no
counterpart here.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EIP, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4E6E30
TABLES_SLOT = 0x744304           # the dword the walk loads as `tables`
DEFAULT_ID = 0x1506             # "an evil force", char-panel.md's Name row
SKILLS_STRIDE = 0x23C
DESC_STRIDE = 0x120
SKILLS_CAP = 12                    # reallocated storage, enough for the fixed/random counts
DESC_CAP = 33002                   # covers the 33000-entry signed/unsigned fixed case
STACK_BASE = emu.STACK + emu.STACK_SIZE - 0x1000


class CaseFailure(Exception):
    pass


def wrap32(value):
    return value & 0xFFFFFFFF


def s16(value):
    value &= 0xFFFF
    return value - 0x10000 if value & 0x8000 else value


def build(machine, case):
    """Script the table slots and both row arrays; return nothing."""
    n1 = case["skills_count"]                 # [tables+0xba0]
    n2 = case["desc_count"]                   # [tables+0xb94]
    storage = getattr(machine, "_skill_panel_storage", None)
    if storage is None:
        storage = {"tables": machine.alloc(0xBB0),
                   "skills": machine.alloc(SKILLS_CAP * SKILLS_STRIDE),
                   "desc": machine.alloc(DESC_CAP * DESC_STRIDE)}
        machine._skill_panel_storage = storage
    assert n1 + 2 <= SKILLS_CAP and n2 + 2 <= DESC_CAP
    tables = storage["tables"]
    skills_base = 0 if case.get("_null_skills") else storage["skills"]
    desc_base = 0 if (not n2 or case.get("_null_desc_base")) else storage["desc"]
    machine.w32(tables + 0xB8C, desc_base)
    machine.w32(tables + 0xB94, n2)
    machine.w32(tables + 0xB98, skills_base)
    machine.w32(tables + 0xBA0, n1)
    for i in range(n1 + 2 if skills_base else 0):   # extra rows serve the count bends
        desc = case["_row_descs"][i] if i < len(case["_row_descs"]) else -1
        machine.mu.mem_write(skills_base + i * SKILLS_STRIDE + 0x194, struct.pack("<H", desc & 0xFFFF))
    for i in range(n2 + 2 if desc_base else 0):       # each entry's name word is distinct
        word = 0x8000 | (i & 0x3FFF)
        machine.w32(desc_base + i * DESC_STRIDE + 0xE, word)
    machine.w32(TABLES_SLOT, tables)
    case["_tables"] = tables


def predict(machine, case, mutation=None):
    """The AX answer; a bent defect only changes the model."""
    tables = case["_tables"]
    n1 = machine.r32(tables + 0xBA0)
    n2 = machine.r32(tables + 0xB94)
    skills_base = machine.r32(tables + 0xB98)
    desc_base = machine.r32(tables + 0xB8C)
    idx = case["idx"]
    if mutation == "neg_index_clamped":       # a negative index walks row 0 instead
        idx = max(idx, 0)
    else:
        if idx < 0:
            return DEFAULT_ID
    if idx >= (n1 + 1 if mutation == "skills_count_off_by_one" else n1):
        return DEFAULT_ID                     # the Skills count gate
    row = wrap32(skills_base + idx * SKILLS_STRIDE)
    if row == 0 and mutation != "null_row_walked":
        return DEFAULT_ID                     # a null Skills row fails before the read
    if row == 0:
        desc = 1                               # the walked null row "finds" a SkillDesc
    elif mutation == "desc_unsigned_read":
        desc = int.from_bytes(machine.read(row + 0x194, 2), "little")
    else:
        desc = s16(int.from_bytes(machine.read(row + 0x194, 2), "little"))
        if desc < 0:
            return DEFAULT_ID                  # the sign gate before the count gate
    limit = n2 + 1 if mutation == "desc_count_off_by_one" else n2
    if desc >= limit:
        return DEFAULT_ID                     # the SkillDesc count gate
    stride = 0xE0 if mutation == "entry_stride_wrong" else DESC_STRIDE
    entry = wrap32(desc_base + desc * stride)
    if entry == 0:
        return DEFAULT_ID                     # the computed SkillDesc row is null
    off = 0x10 if mutation == "entry_word_offset_wrong" else 0xE
    value = int.from_bytes(machine.read(entry + off, 2), "little")
    return value


def run_one(machine, case):
    build(machine, case)
    mutation = case.get("mutation")
    want = predict(machine, case, mutation)
    machine.call(FUNC, limit=400, regs={"eax": case["idx"]})
    diffs = []
    eax = machine.mu.reg_read(UC_X86_REG_EAX) & 0xFFFF
    if eax != (want & 0xFFFF):
        diffs.append(f"AX {eax:#06x} != model {want & 0xFFFF:#06x}")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != STACK_BASE:
        diffs.append(f"ESP {esp:#x} != the entry stack {STACK_BASE:#x}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append("EIP is not the return magic")
    if diffs:
        raise CaseFailure(f"{mutation or 'model'} (idx {case['idx']}, {case['tag']}): " + "; ".join(diffs))


MUTATIONS = [
    ("neg_index_clamped", "a negative index walks row 0 instead of failing"),
    ("skills_count_off_by_one", "the Skills count gate lets one row past it"),
    ("null_row_walked", "a null Skills row is walked anyway"),
    ("desc_unsigned_read", "the SkillDesc short is read unsigned"),
    ("desc_count_off_by_one", "the SkillDesc count gate lets one row past it"),
    ("entry_stride_wrong", "SkillDesc rows advance by 0xe0 instead of 0x120"),
    ("entry_word_offset_wrong", "the name word is read at +0x10 instead of +0xe"),
]


def fixed_cases():
    """Each case names the bend it pins; each defect diverges on one of them."""
    return [
        {"tag": "valid middle index", "idx": 1, "skills_count": 4, "desc_count": 6,
         "_row_descs": [9, 2, 5, 3]},                       # row 1 -> desc 2 -> entry 2's word
        {"tag": "negative index", "idx": -3, "skills_count": 4, "desc_count": 6,
         "_row_descs": [1, 2, 3, 4]},                        # clamping would walk row 0
        {"tag": "index at the Skills count", "idx": 4, "skills_count": 4, "desc_count": 6,
         "_row_descs": [7, 8, 9, 10, 3]},                    # one past the gate finds row 4
        {"tag": "negative SkillDesc short", "idx": 0, "skills_count": 2, "desc_count": 33000,
         "_row_descs": [0x8005 & 0xFFFF]},                   # -32763 signed; 32773 unsigned fits
        {"tag": "SkillDesc at its own count", "idx": 1, "skills_count": 3, "desc_count": 5,
         "_row_descs": [0, 5, 1]},                            # desc 5 == the gate
        {"tag": "null Skills base", "idx": 0, "skills_count": 2, "desc_count": 4,
         "_row_descs": [1], "_null_skills": True},           # row 0 is the null pointer itself
        {"tag": "null SkillDesc base", "idx": 0, "skills_count": 2, "desc_count": 4,
         "_row_descs": [0], "_null_desc_base": True},        # computed SkillDesc row is null
    ]


def random_case(rng):
    n1 = rng.randrange(1, 6)
    n2 = rng.choice([rng.randrange(1, 8), 33000])
    descs = [rng.choice([rng.randrange(-4, n2 + 2), rng.randrange(0x8000, 0x10000)]) for _ in range(n1 + 2)]
    idx = rng.choice([rng.randrange(-2, n1 + 3), -1])
    return {"tag": "random", "idx": idx, "skills_count": n1, "desc_count": n2, "_row_descs": descs}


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
        try:
            run_one(machine, case)
        except CaseFailure as err:
            raise SystemExit(f"case {case_index} ({case['tag']}): FAIL: {err}") from None
    print(f"{len(cases)} cases ok for FUN_004e6e30 skill_panel_name_id")

    if not args.mutation_check:
        return

    uncaught = []
    for name, _ in MUTATIONS:
        caught_at = None
        for case_index, case in enumerate(fixed_cases()):
            bent = dict(case)
            bent["mutation"] = name
            try:
                run_one(machine, bent)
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