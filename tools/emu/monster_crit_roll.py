# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_005a5560 (monster_crit_roll) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python monster_crit_roll.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005a5560

A monster's critical-strike draw, read from the disassembly (232 bytes,
`0x5a5560..0x5a5645`, `RET 0x4`: one stack word the callee takes). Three call
sites, XrefsTo measured 2026-12-26: `FUN_0056b9c0` at `0x56ba5f`,
`FUN_0057b7d0` at `0x57bd7a` and `FUN_005ad730` at `0x5ad884`.

    005a5560  PUSH EBP ; MOV EBP,ESP ; PUSH ECX
    005a5564  TEST ECX,ECX ; MOV [EBP-0x4],EDX ; JZ 0x5a5642
    005a556f  CMP dword ptr [ECX],0x1 ; JNZ 0x5a5642
    005a5578  MOV EAX,[ECX+0x4] ; TEST EAX,EAX ; JL 0x5a5642
    005a5583  MOV EDX,[0x744304] ; CMP EAX,[EDX+0xa80] ; JGE 0x5a5642
    005a5595  IMUL EAX,EAX,0x1a8 ; ADD EAX,[EDX+0xa78] ; PUSH ESI ; MOV ESI,EAX
    005a55a4  JZ 0x5a5641
    005a55aa  CMP byte ptr [ESI+0xa6],0x0 ; JZ 0x5a5641
    005a55b7  MOV EAX,[ECX+0x20] ; MOV EDX,0x6ac690c5 ; MUL EDX ; PUSH EBX
    005a55c2  MOV EBX,EAX ; MOV EAX,[ECX+0x24] ; PUSH EDI ; XOR EDI,EDI
    005a55ca  ADD EBX,EAX ; ADC EDX,EDI ; MOV [ECX+0x24],EDX
    005a55d1  MOV EAX,0x51eb851f ; MUL EBX ; MOV [ECX+0x20],EBX
    005a55db  MOV EAX,EDX ; SHR EAX,0x5 ; MOV CL,0x64 ; IMUL CL ; SUB BL,AL
    005a55e6  CMP BL,byte ptr [ESI+0xa6] ; POP EDI ; POP EBX ; JNC 0x5a5641
    005a55f0  MOV ECX,[EBP+0x8] ; MOV EDX,[ECX+0x8] ; MOV EAX,[ECX+0x10]
    005a55f9  MOV ESI,[EBP-0x4] ; ADD EDX,EDX ; ADD EAX,EAX
    005a5600  MOV [ECX+0x8],EDX ; MOV EDX,[ECX+0x1c] ; MOV [ECX+0x10],EAX
    005a5609  MOV EAX,[ECX+0x20] ; ADD EDX,EDX ; ADD EAX,EAX
    005a5610  MOV [ECX+0x1c],EDX ; MOV EDX,[ECX+0x24] ; MOV [ECX+0x20],EAX
    005a5619  MOV EAX,[ECX+0x28] ; ADD EDX,EDX ; ADD EAX,EAX
    005a5620  TEST ESI,ESI ; MOV [ECX+0x24],EDX ; MOV [ECX+0x28],EAX
    005a5628  JZ 0x5a5641
    005a562a  MOV EDX,0x10 ; CALL 0x554650 ; TEST EAX,EAX ; JNZ 0x5a5641
    005a5638  PUSH EAX ; PUSH 0x36 ; PUSH ESI ; CALL 0x621e40
    005a5641  POP ESI ; MOV ESP,EBP ; POP EBP ; RET 0x4

ECX is the unit whose MonStats row decides, the stack word its damage record
and EDX a skill index. The row is `[[0x744304]+0xa78] + class * 0x1a8` with
the class read from the first unit's `+0x4`, guarded signed below zero and
against the row count at `+0xa80`. The row's byte `+0xa6` is MonStats.txt's
Crit column (components/txtbin/bin_columns.inc); a zero one ends the function.

The draw is the unit seed at `+0x20` / `+0x24`, the 0x6ac690c5 LCG act1-end.md
and drops.md describe: the new low word is `lo * 0x6ac690c5 + hi` and the new
high word the carry, both stored back. The roll is that new low word mod 100
(the 0x51eb851f divide, `SHR 5`, `IMUL 0x64`, subtracted from the byte), and
the hit needs it strictly below Crit: `SUB BL,AL` / `CMP BL,[row+0xa6]` /
`JNC`, so a roll equal to Crit misses and the carry from the subtraction is
the test. The oracle measured the boundary against the run: with the seed
`{7, 9}` the new low word is `0xeb6df56c`, whose mod 100 is 12, and a Crit of
12 misses while 13 hits.

A hit doubles six words of the damage record, the ones at `+0x8`, `+0x10`,
`+0x1c` and `+0x20` through `+0x28`, each read then written back doubled.
`0x5a55f9` then reloads ESI with the saved EDX argument and `0x5a5628` tests
it, so a null skill index leaves the words doubled and skips both calls. With
one set, `FUN_00554650` (or_when_nibble_clear, names.tsv) runs on the record
with 0x10 and a zero answer leads to `FUN_00621e40` (the one-shot overlay,
skills.md) with the skill index, 0x36 and that answer.

## The oracle

The data tables are a fake block behind `0x744304`, as tools/emu/
srv_hit_24_calc_radius_blast.py builds one: no MPQ folder exists on this
machine, so a callee left to run for real would die in emu.data_path(). Both
callees are hooked and the row, the two units, the record and the seed are
planted per case. The six doubled words carry distinct values with the top bit
set, so a dropped or tripled word cannot pass for a doubled one. The oracle
compares the call log, the six doubled words, the new seed and the stack the
`RET 0x4` leaves.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5A5560
NAME = "monster_crit_roll"
TABLES = 0x744304                               # sgptDataTables; +0xa78 the rows, +0xa80 the count
ROW_BASE = 0xA78
ROW_COUNT = 0xA80
ROW_STRIDE = 0x1A8
CRIT_BYTE = 0xA6                                # MonStats.txt's Crit column
UNIT_TYPE = 0x0                                 # the first unit's word 0 must read 1
UNIT_CLASS = 0x4                                # its MonStats row index
SEED_LOW = 0x20
SEED_HIGH = 0x24
LCG_MULTIPLIER = 0x6AC690C5
DIVIDE_MAGIC = 0x51EB851F
OR_WHEN_NIBBLE_CLEAR = 0x554650                 # names.tsv: OR EDX into +96 when mask 0xf0 is clear
ONE_SHOT_OVERLAY = 0x621E40                     # the one-shot overlay, skills.md
OVERLAY_FLAG = 0x10
OVERLAY_STAT = 0x36
DOUBLED_WORDS = (0x8, 0x10, 0x1C, 0x20, 0x24, 0x28)
FAULT_EIP = 0x5A55F3                           # the first doubled-word read, where a null record faults
# the planted value of each doubled word, distinct and with the top bit set so a
# dropped or tripled word cannot be mistaken for a doubled one
WORD_SEED = 0x40000000
ROW_FILL = 0xC0                                 # the fake rows' filler byte
CALL_LIMIT = 20000
MASK = 0xFFFFFFFF

MUTATIONS = ("null_unit_runs", "type_test_dropped", "type_test_inverted",
             "class_sign_test_dropped", "class_count_test_dropped",
             "class_count_test_inverted", "row_stride_wrong",
             "row_base_wrong", "crit_byte_offset_wrong",
             "crit_test_dropped", "crit_test_inverted",
             "crit_compare_le", "lcg_high_dropped", "lcg_add_dropped",
             "roll_divisor_wrong", "roll_mod_wrong",
             "seed_not_stored", "doubled_word_dropped",
             "doubled_word_tripled", "overlay_flag_wrong",
             "overlay_stat_wrong", "overlay_dropped",
             "overlay_answer_ignored", "skill_test_dropped")

mutation = None


class CaseFailure(Exception):
    pass


def s32(value):
    """Read a dword as a signed count, as the two guards do."""
    value &= MASK
    return value - 0x100000000 if value >= 0x80000000 else value


def lcg_step(low, high):
    """The 0x6ac690c5 step: (new low, new high), the high word the carry."""
    product = (low & MASK) * LCG_MULTIPLIER + (high & MASK)
    return product & MASK, (product >> 32) & MASK


def roll_of(low):
    """The low word mod 100 through the 0x51eb851f divide: MUL, SHR 5, IMUL 0x64, SUB."""
    quotient = ((low & MASK) * DIVIDE_MAGIC >> 32) >> 5
    return (low - quotient * 100) & 0xFF


def fixed_specs():
    """The cases that pin each gate and both sides of the comparison."""
    return [
        # a null first unit: TEST ECX,ECX / JZ bails out before the row read
        {"tag": "a null unit", "unit": 0, "struck": 1, "type": 1, "class": 3,
         "crit": 50, "low": 7, "high": 9, "count": 8, "answer": 0, "skill": 5},
        # the first unit's word 0 is not 1
        {"tag": "the wrong unit type", "unit": 1, "struck": 1, "type": 2,
         "class": 3, "crit": 50, "low": 7, "high": 9, "count": 8, "answer": 0, "skill": 5},
        # a negative class id: the signed guard bails
        {"tag": "a negative class", "unit": 1, "struck": 1, "type": 1,
         "class": -1, "crit": 50, "low": 7, "high": 9, "count": 8, "answer": 0, "skill": 5},
        # the class at or past the row count
        {"tag": "the class past the count", "unit": 1, "struck": 1, "type": 1,
         "class": 8, "crit": 50, "low": 7, "high": 9, "count": 8, "answer": 0, "skill": 5},
        # a row whose Crit byte is zero
        {"tag": "a row with no crit", "unit": 1, "struck": 1, "type": 1,
         "class": 3, "crit": 0, "low": 7, "high": 9, "count": 8, "answer": 0, "skill": 5},
        # the roll below Crit: the hit, the four doubled words and the overlay
        {"tag": "the critical hit", "unit": 1, "struck": 1, "type": 1,
         "class": 3, "crit": 50, "low": 7, "high": 9, "count": 8, "answer": 0, "skill": 5},
        # the roll equal to Crit: SUB / CMP / JNC leaves the carry clear, so a miss.
        # low 7 steps to 0xeb6df56c, whose mod 100 is 12, so crit 12 is the tie
        {"tag": "the roll equal to crit", "unit": 1, "struck": 1, "type": 1,
         "class": 3, "crit": 12, "low": 7, "high": 9, "count": 8, "answer": 0, "skill": 5},
        # the roll one below Crit: a hit, the other side of the same comparison
        {"tag": "the roll below crit", "unit": 1, "struck": 1, "type": 1,
         "class": 3, "crit": 13, "low": 7, "high": 9, "count": 8, "answer": 0, "skill": 5},
        # the roll one above Crit: a miss
        {"tag": "the roll above crit", "unit": 1, "struck": 1, "type": 1,
         "class": 3, "crit": 11, "low": 7, "high": 9, "count": 8, "answer": 0, "skill": 5},
        # Crit 255: any roll is below it
        {"tag": "crit at its maximum", "unit": 1, "struck": 1, "type": 1,
         "class": 3, "crit": 255, "low": 0xFFFFFF9C, "high": 0, "count": 8,
         "answer": 0, "skill": 5},
        # a seed whose high word carries into the new low
        {"tag": "the seed with a carry", "unit": 1, "struck": 1, "type": 1,
         "class": 3, "crit": 255, "low": 0xFFFFFFFF, "high": 1, "count": 8,
         "answer": 0, "skill": 5},
        # the overlay helper answers nonzero: the one-shot does not run
        {"tag": "the overlay already on", "unit": 1, "struck": 1, "type": 1,
         "class": 3, "crit": 255, "low": 7, "high": 9, "count": 8, "answer": 1, "skill": 5},
        # a null struck unit: the doubling reads address 0 and faults, as bugs.md
        # records for the table reads with no null check
        {"tag": "no struck unit", "unit": 1, "struck": 0, "type": 1,
         "class": 3, "crit": 255, "low": 7, "high": 9, "count": 8, "answer": 0, "skill": 5},
        # a hit with a null skill index: the words double and both calls are skipped
        {"tag": "the critical hit with no skill", "unit": 1, "struck": 1, "type": 1,
         "class": 3, "crit": 255, "low": 7, "high": 9, "count": 8, "answer": 0,
         "skill": 0},
    ]


def random_spec(rng):
    """Random units, classes, crit bytes and seeds around each guard's edge."""
    return {
        "tag": "random",
        "unit": rng.choice([1, 1, 1, 0]),
        "struck": rng.choice([1, 1, 0]),
        "type": rng.choice([1, 1, 2, 0, rng.getrandbits(32)]),
        "class": rng.choice([3, 3, 7, -1, -2, 8, rng.randrange(-4, 12)]),
        "crit": rng.choice([0, 1, 7, 50, 255, rng.randrange(256)]),
        "low": rng.choice([0, 1, 7, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF,
                           rng.getrandbits(32)]),
        "high": rng.choice([0, 1, 9, rng.getrandbits(32)]),
        "count": rng.choice([8, 8, 4, 1]),
        "answer": rng.choice([0, 0, 1]),
        "skill": rng.choice([5, 5, 0x36, 0, rng.randrange(0x40)]),
    }


def plant(machine, spec):
    """The fake tables, the two units and the seed the case asks for."""
    machine.w32(TABLES, spec["_tables"])
    machine.w32(spec["_tables"] + ROW_BASE, spec["_rows"])
    machine.w32(spec["_tables"] + ROW_COUNT, spec["count"] & MASK)
    # the row index is read signed, so a negative one lands below the array
    offset = s32(spec["class"]) * ROW_STRIDE + CRIT_BYTE
    machine.mu.mem_write(spec["_rows"] + offset, bytes([spec["crit"] & 0xFF]))
    spec["_row_bytes"][offset] = spec["crit"] & 0xFF
    machine.w32(spec["_unit"] + UNIT_TYPE, spec["type"] & MASK)
    machine.w32(spec["_unit"] + UNIT_CLASS, spec["class"] & MASK)
    machine.w32(spec["_unit"] + SEED_LOW, spec["low"] & MASK)
    machine.w32(spec["_unit"] + SEED_HIGH, spec["high"] & MASK)
    # distinct words with the top bit set: a dropped or tripled word shows as a
    # value the model does not produce, and an overflow wraps like ADD EAX,EAX
    for index, offset in enumerate(DOUBLED_WORDS):
        machine.w32(spec["_struck"] + offset, WORD_SEED + index * 0x10000000)


def model(spec):
    """The calls the branches make, in order, and the words the run leaves."""
    calls = []
    if not spec["unit"]:
        # TEST ECX,ECX / JZ leaves through the epilogue; the mutant that drops
        # the test keeps going and reads the row through a null pointer
        return calls, {"null_read": mutation == "null_unit_runs"}
    type_ok = (spec["type"] & MASK) == 1
    if mutation == "type_test_dropped":
        type_ok = True
    elif mutation == "type_test_inverted":
        type_ok = not type_ok
    if not type_ok:
        return calls, {}
    klass = s32(spec["class"])
    count = spec["count"] & MASK
    if mutation == "class_count_test_inverted":
        count = 0 if klass < 0 else 0x100000000
    if klass < 0 and mutation != "class_sign_test_dropped":
        return calls, {}
    if klass >= count and mutation != "class_count_test_dropped":
        return calls, {}
    stride = ROW_STRIDE + 4 if mutation == "row_stride_wrong" else ROW_STRIDE
    shift = 4 if mutation == "row_base_wrong" else 0
    crit_offset = CRIT_BYTE + 1 if mutation == "crit_byte_offset_wrong" else CRIT_BYTE
    crit = spec["_row_bytes"][shift + klass * stride + crit_offset]
    if crit == 0 and mutation != "crit_test_dropped":
        return calls, {}
    low, high = lcg_step(spec["low"], spec["high"])
    if mutation == "lcg_high_dropped":
        high = 0
    elif mutation == "lcg_add_dropped":
        low = ((spec["low"] & MASK) * LCG_MULTIPLIER) & MASK
    roll = roll_of(low)
    if mutation == "roll_divisor_wrong":
        roll = ((low & MASK) * DIVIDE_MAGIC >> 32) & 0xFF
    elif mutation == "roll_mod_wrong":
        roll = (roll + 1) & 0xFF
    hit = roll < crit
    if mutation == "crit_test_dropped":
        hit = True
    elif mutation == "crit_test_inverted":
        hit = not hit
    elif mutation == "crit_compare_le":
        hit = roll <= crit
    left = {"seed_low": low, "seed_high": high}
    if mutation == "seed_not_stored":
        left["seed_low"] = spec["low"] & MASK
        left["seed_high"] = spec["high"] & MASK
    if not hit:
        return calls, left
    # the doubling block reads the struck unit's words with no null check, so a
    # case without one faults at the first word and the run ends there
    if not spec["struck"]:
        left["fault"] = True
        return calls, left
    for index, offset in enumerate(DOUBLED_WORDS):
        factor = 3 if mutation == "doubled_word_tripled" else 2
        # the mutant leaves the fourth word undoubled, which the run does double
        if mutation == "doubled_word_dropped" and index == 3:
            factor = 1
        left[f"word_{offset:x}"] = ((WORD_SEED + index * 0x10000000) * factor) & MASK
    # 0x5a55f9 reloads ESI with the saved EDX argument and 0x5a5628 tests it, so a
    # null skill index leaves the words doubled and skips both calls
    if not spec["skill"] and mutation != "skill_test_dropped":
        return calls, left
    flag = OVERLAY_FLAG + 1 if mutation == "overlay_flag_wrong" else OVERLAY_FLAG
    calls.append(("or", spec["_struck"], flag))
    if spec["answer"] or mutation == "overlay_answer_ignored":
        return calls, left
    stat = OVERLAY_STAT + 1 if mutation == "overlay_stat_wrong" else OVERLAY_STAT
    # PUSH EAX (the or_when_nibble_clear answer), PUSH 0x36, PUSH ESI (the skill
    # index): arg(0) is the skill, arg(1) the stat and arg(2) that answer
    answer = spec["answer"] & MASK
    if mutation != "overlay_dropped":
        calls.append(("overlay", spec["skill"], stat, answer))
    return calls, left


class Rig:
    """One emulator with the two callees hooked and the fake tables planted."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.spec = None
        self.answer = 0
        machine.hook(OR_WHEN_NIBBLE_CLEAR, self.on_or, 0)
        machine.hook(ONE_SHOT_OVERLAY, self.on_overlay, 3)

    def reset(self, spec):
        self.events = []
        self.spec = spec
        self.answer = spec["answer"] & MASK

    def on_or(self, machine):
        """FUN_00554650: fastcall ECX the unit, EDX the flag; a bare RET."""
        self.events.append(("or", machine.mu.reg_read(UC_X86_REG_ECX) & MASK,
                            machine.mu.reg_read(UC_X86_REG_EDX) & MASK))  # fastcall: ECX the unit
        return self.answer

    def on_overlay(self, machine):
        """FUN_00621e40: stdcall, three stack words (unit, stat, the first unit)."""
        self.events.append(("overlay", machine.arg(0), machine.arg(1), machine.arg(2)))
        return 0


def check_one(machine, rig, spec):
    """Run one case and compare the call log, the planted words and the stack."""
    plant(machine, spec)
    rig.reset(spec)
    faulted = False
    fault_error = ""
    try:
        machine.call(FUNC, spec["_struck"] if spec["struck"] else 0,
                     ecx=spec["_unit"] if spec["unit"] else 0,
                     edx=spec["skill"] & MASK, limit=CALL_LIMIT)
    except RuntimeError as err:
        faulted = True
        fault_error = str(err)
    want, left = model(spec)
    want_fault = left.pop("fault", False) or left.pop("null_read", False)
    if faulted != want_fault:
        raise CaseFailure(f"the run {'faulted' if faulted else 'returned'}, "
                          f"the model wants a {'fault' if want_fault else 'return'}")
    diffs = []
    if rig.events != want:
        diffs.append(f"the calls were {rig.events}, the model wants {want}")
    mu = machine.mu
    for key, value in left.items():
        if key == "seed_low":
            address = spec["_unit"] + SEED_LOW
        elif key == "seed_high":
            address = spec["_unit"] + SEED_HIGH
        else:
            address = spec["_struck"] + int(key.split("_")[1], 16)
        got = machine.r32(address)
        if got != value & MASK:
            diffs.append(f"the word at {address:#x} left at {got:#x}, the model wants {value & MASK:#x}")
    if faulted:
        # the fault the model predicts is the unmapped doubled-word read itself
        if not fault_error.startswith(f"emu fault at {FAULT_EIP:08x}:"):
            diffs.append(f"the run stopped without the expected fault: {fault_error[:90]}")
    else:
        esp = mu.reg_read(UC_X86_REG_ESP)
        if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
            diffs.append(f"ESP left at {esp:#x}, the model wants "
                         f"{emu.STACK + emu.STACK_SIZE - 0x1000:#x}")
        if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            diffs.append(f"the run stopped at {mu.reg_read(UC_X86_REG_EIP):#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))
    return len(rig.events)


def prepare(machine, spec):
    """Give one case its own fake tables, rows and the two units.

    The row bytes stay readable after the run so a mutant that reads a different
    offset sees the same filler the emulator does.
    """
    spec["_tables"] = machine.alloc(0x40, zero=True)
    spec["_rows"] = machine.alloc(ROW_STRIDE * 32, zero=True)
    spec["_unit"] = machine.alloc(0x40, zero=True)
    spec["_struck"] = machine.alloc(0x40, zero=True)
    spec["_row_bytes"] = bytearray(machine.read(spec["_rows"], ROW_STRIDE * 32))
    spec["_row_index"] = s32(spec["class"])
    return spec


def check(machine, count):
    """Run the fixed specs and random padding up to count on one rig."""
    global mutation
    rig = Rig(machine)
    specs = []
    rng = random.Random(20261226)
    for spec in fixed_specs():
        specs.append(prepare(machine, dict(spec)))
    while len(specs) < count:
        specs.append(prepare(machine, random_spec(rng)))
    for spec in specs:
        check_one(machine, rig, spec)
    return len(specs)


def mutants(count):
    """Run the planted defects one at a time; each must be caught."""
    global mutation
    for name in MUTATIONS:
        mutation = name
        try:
            check(emu.Emu(str(GAME_EXE)), count)
        except CaseFailure as err:
            print(f"caught: {name} ({err})"[:190])
        else:
            raise SystemExit(f"NOT CAUGHT: {name}")
    mutation = None
    print("mutants ok")


def main():
    """Parse the arguments, verify the exe and run (with --mutation-check, then each defect)."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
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
    count = max(args.count, len(fixed_specs()))
    global GAME_EXE
    GAME_EXE = exe
    print(f"ok: {check(emu.Emu(str(exe)), count)} cases for FUN_005a5560 {NAME}")
    if args.mutation_check:
        mutants(count)


if __name__ == "__main__":
    main()