# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004f04f0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python skill_cltst49_missile_count.py --exe
/path/to/game.exe --mutation-check (no shebang; the sha256 of the exe is
checked)

# gaps-runs: FUN_004f04f0

`skill_cltst49_missile_count` (the gap map's 151 bytes at 0x4f04f0, last
instruction RET at 0x4f0587; EAX the unit, EDI the count, and three stack words
row, skill, level - skill-functions.md:150 names it the callee of cltst 49
(Vine Attack, CorpseCycler, VineCycler) and :152 its caller passes EDI as
cltcalc1's count):

    a 0x5c-byte block at [EBP-0x5c], zeroed through the CRT memset FUN_00681ef0
    (the caller cleans its three words)
    unit_target_point(ECX the unit, EDX the x out slot at +0x14, a pushed y
        out slot at +0x18); a zero answer returns it unchanged   ; another claim
    otherwise, for i = 0 .. count-1 (EDI signed; none when it is not above):
        block +0x1c := the dword at 0x6dbf50 + 4*(i & 7)         ; the offsets
        block +0x20 := the dword at 0x6dbf70 + 4*(i & 7)
        block +0x58 := i
        make_missile(ECX the block)                              ; another claim
    then answer 1; on the zero target answer, answer that zero

The block keeps, across all of it: +0 a kind of 3 and +4 the unit (set before
the point call), +0x10 row, +0x2c skill, +0x30 level (the stack words) and
+0x54 the callback FUN_004e2ed0. collision.md:3075 lists `+0x54` as the
function pointer 0x4e2ed0 for this family's blocks, and
client-missile-spawn-generic.md documents both callees: FUN_004c52e0 is
`unit_target_point` (names.tsv, "fastcall ECX unit, EDX the x-out pointer and
one stack word the y-out pointer (RET 4)") and FUN_004cd540 the missile maker
it calls with ECX the zeroed block; FUN_00681ef0 is the CRT memset that
document names. The two offset tables are read from the exe image once per
rig, so a case can carry the values it expects.

Hook rationale: all three callees belong to other claims - unit_target_point
logs its unit and writes a planted x/y pair into the block's out slots, then
answers a planted value; the maker logs the eleven block fields above and
answers zero; the memset is replaced by a plain zero answer (the caller cleans
its words). Observables: the event log and the answer. Fixed cases cover the
zero target answer, a zero count, one missile, all eight table slots, a ninth
missile wrapping the tables and a high target answer; random cases vary every
planted value. Every mutant is caught by a fixed case, so `--count 1` proves
the same as the full run. The mutants: target_answer_ignored, kind_wrong,
unit_dropped, row_field_gets_skill, skill_level_swapped, offset_tables_swapped,
index_off_one, callback_dropped, loop_bound_inclusive, success_returns_zero.

Re-check: Ghidra headless `Disasm 0x4f04f0 0x4f0590`, `XrefsTo 0x4f04f0`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP, \
    UC_X86_REG_ESP

import emu

MASK = 0xFFFFFFFF
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4F04F0                  # skill_cltst49_missile_count
MEMSET = 0x681EF0                # the CRT zeroing, replaced by a plain answer
TARGET_POINT = 0x4C52E0          # unit_target_point, another claim's code
MAKE_MISSILE = 0x4CD540          # the missile maker, another claim's code
TABLE_X = 0x6DBF50               # the per-slot x offsets it copies in
TABLE_Y = 0x6DBF70               # the per-slot y offsets it copies in
CALLBACK = 0x4E2ED0              # the block's +0x54 callback constant
KIND = 3                         # the block's +0 word
BLOCK_FIELDS = (0x0, 0x4, 0x10, 0x14, 0x18, 0x1C, 0x20, 0x2C, 0x30, 0x54,
                0x58)            # the block words a make event shows
CALL_LIMIT = 20000

MUTATIONS = ("target_answer_ignored", "kind_wrong", "unit_dropped",
             "row_field_gets_skill", "skill_level_swapped",
             "offset_tables_swapped", "index_off_one", "callback_dropped",
             "loop_bound_inclusive", "success_returns_zero")

OBSERVABLES = ("events", "ret")


def s32(value):
    value &= MASK
    return value - 0x1_0000_0000 if value >= 0x8000_0000 else value


def model(case, mutation=None):
    """The observables from the case and the disassembly alone."""
    events = []
    unit = case["unit"] & MASK
    answer = case["target_answer"] & MASK
    events.append(("point", (unit,)))
    count = s32(case["count"])
    failed = answer == 0 and mutation != "target_answer_ignored"
    if not failed:
        tables = case["tables"]
        bound = count + 1 if mutation == "loop_bound_inclusive" else count
        for index in range(bound):
            slot = index & 7
            offset_x, offset_y = tables[slot]
            if mutation == "offset_tables_swapped":
                offset_x, offset_y = offset_y, offset_x
            kind = KIND + 1 if mutation == "kind_wrong" else KIND
            block_unit = 0 if mutation == "unit_dropped" else unit
            row = case["skill"] & MASK if mutation == "row_field_gets_skill" \
                else case["row"] & MASK
            skill, level = case["skill"] & MASK, case["level"] & MASK
            if mutation == "skill_level_swapped":
                skill, level = level, skill
            callback = 0 if mutation == "callback_dropped" else CALLBACK
            shown_index = index + 1 if mutation == "index_off_one" else index
            events.append(("make", (kind, block_unit, row,
                                    case["point_x"] & MASK,
                                    case["point_y"] & MASK,
                                    offset_x & MASK, offset_y & MASK,
                                    skill, level, callback,
                                    shown_index & MASK)))
        ret = 0 if mutation == "success_returns_zero" else 1
    else:
        ret = answer
    return {"events": tuple(events), "ret": ret}


def plan(base, unit, count, row, skill, level, target_answer, point_x,
         point_y, tables):
    """Plant one shape and return the case."""
    return {"record": base, "unit": unit & MASK, "count": count & MASK,
            "row": row & MASK, "skill": skill & MASK, "level": level & MASK,
            "target_answer": target_answer & MASK,
            "point_x": point_x & MASK, "point_y": point_y & MASK,
            "tables": list(tables)}


def fixed_cases(base, tables):
    """The covering configurations; see the module docstring."""
    return [
        plan(base, 0x2000_0000, 3, 41, 7, 5, 0, 0x1111, 0x2222, tables),
        # a zero target answer: nothing but the point call
        plan(base, 0x2000_0004, 0, 42, 8, 6, 0x55, 0x3333, 0x4444, tables),
        # a zero count: the point call and the answer alone
        plan(base, 0x2000_0008, 1, 43, 9, 7, 0x55, 0x5555, 0x6666, tables),
        # one missile; row, skill and level all differ
        plan(base, 0x2000_000C, 8, 44, 10, 8, 0x55, 0x7777, 0x8888, tables),
        # all eight table slots
        plan(base, 0x2000_0010, 9, 45, 11, 9, 0x55, 0x9999, 0xAAAA, tables),
        # a ninth missile wrapping the tables
        plan(base, 0x2000_0014, 2, 46, 12, 10, MASK, 0xBBBB, 0xCCCC, tables),
        # a high target answer
    ]


def random_case(rng, base, tables):
    """A random shape within the bounds the fixed cases cover."""
    target_answer = 0 if rng.random() < 0.2 else rng.getrandbits(32)
    return plan(base, 0x2000_0000 | rng.randrange(0, 0x40),
                rng.randrange(-2, 13), rng.getrandbits(32),
                rng.getrandbits(32), rng.getrandbits(32), target_answer,
                rng.getrandbits(32), rng.getrandbits(32), tables)


def brief(value, limit=240):
    """A bounded repr, so a long value still fits in one message."""
    text = repr(value)
    return text if len(text) <= limit else text[:limit] + "...)"


class Rig:
    """One emulator; each case plants its unit, count and answers. The memset
    is replaced by a plain zero answer, unit_target_point logs its unit and
    writes the planted x/y pair into the block's out slots, and the missile
    maker logs the eleven block fields a make event shows."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.base = self.machine.alloc(0x100) & MASK
        self.events = []
        self.script = {}
        machine = self.machine
        self.tables = [(machine.r32(TABLE_X + 4 * slot) & MASK,
                        machine.r32(TABLE_Y + 4 * slot) & MASK)
                       for slot in range(8)]
        machine.hook(MEMSET, self.on_memset, 0)
        machine.hook(TARGET_POINT, self.on_point, 1)
        machine.hook(MAKE_MISSILE, self.on_make, 0)

    def on_memset(self, c):
        """The CRT memset: answer zero; the caller cleans its three words."""
        return 0

    def on_point(self, c):
        """unit_target_point: log the unit, write the planted pair into the
        two out slots and answer the plant."""
        self.events.append(("point", (c.mu.reg_read(UC_X86_REG_ECX) & MASK,)))
        c.mu.mem_write(c.mu.reg_read(UC_X86_REG_EDX) & MASK,
                       (self.script["point_x"] & MASK).to_bytes(4, "little"))
        c.mu.mem_write(c.arg(0) & MASK,
                       (self.script["point_y"] & MASK).to_bytes(4, "little"))
        return self.script["target_answer"]

    def on_make(self, c):
        """The missile maker: log the block's eleven fields; answer zero."""
        block = c.mu.reg_read(UC_X86_REG_ECX) & MASK
        words = tuple(c.r32(block + offset) for offset in BLOCK_FIELDS)
        self.events.append(("make", tuple(word & MASK for word in words)))
        return 0

    def setup(self, case):
        """Remember this case's script."""
        self.events = []
        self.script = case

    def run(self, case):
        """Call FUN_004f04f0 with the unit in EAX, the count in EDI and the
        three stack words; report how it ended."""
        machine = self.machine
        eax = machine.call(FUNC, case["row"], case["skill"], case["level"],
                           regs={"eax": case["unit"], "edi": case["count"]},
                           limit=CALL_LIMIT)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise RuntimeError("did not return")
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        expected = emu.STACK + emu.STACK_SIZE - 0x1000
        if esp != expected:
            raise RuntimeError(f"FUN_{FUNC:08X} left ESP at 0x{esp:08x}")
        return {"events": tuple(self.events), "ended": "return",
                "ret": eax & MASK}


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases(rig.base, rig.tables)
    while len(cases) < count:
        cases.append(random_case(rng, rig.base, rig.tables))
    rig.cases_run = len(cases)                      # what the ok line reports
    for number, case in enumerate(cases):
        try:
            rig.setup(case)
            got = rig.run(case)
        except RuntimeError as err:
            return f"case {number} FUN_{FUNC:08X}: {err}"
        want = model(case, mutation)
        for name in OBSERVABLES:
            if got[name] != want[name]:
                return (f"case {number} FUN_{FUNC:08X} {name}: "
                        f"got={brief(got[name])} want={brief(want[name])} "
                        f"spec={brief(case)}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08X} "
          f"skill_cltst49_missile_count")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08X}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()