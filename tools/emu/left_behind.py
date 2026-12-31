# SPDX-License-Identifier: GPL-3.0-or-later
"""What a put-away monster's record keeps of its AI, by game.exe 1.14d's own functions.

    uv run python left_behind.py                     # tests/monsters/left_behind_cases.inc is still game.exe's
    uv run python left_behind.py --mutation-check
    uv run python left_behind.py cases               # write it

A monster goes into a record (FUN_00541fe0) and one made anew out of it (FUN_00541e20), then the last lines of
FUN_005424f0 (0x542909..0x54291c), which take unit flag 0x20000 from the record's copy of the flags. A case: its MonStats
row, that row's BaseId, its AI control's three words (+0x14, +0x18, +0x1c, FUN_0058ec50 / FUN_0058ec00) and its unit flags
0x4000000 and 0x20000. The new unit's control is zeroed, as FUN_0058ebc0 allocates it.
tests/monsters/test_left_behind_record.cpp runs rules::back_from_record on them.

The rows are made up (a BaseId each, no flags). Not run: AI command 10 (a town's folk by +0xd, Diablo, Blood Raven and
the superunique of row 6), which d2d has none of, and a kept word that is itself the mark 0xdeaddead.
--mutation-check changes game.exe's code in turn: every change must show.
"""
# gaps-runs: 00541fe0, 00541e20
import argparse
import random
import struct
import sys
from pathlib import Path

import emu

SAVE, RESTORE, FLAGS_BACK, FLAGS_DONE = 0x541FE0, 0x541E20, 0x542909, 0x54291C
TABLES, ROWS, ROW_COUNT, ROW_SIZE = 0x744304, 0xA78, 0xA80, 0x1A8
NO_EXP, NO_DROP = 0x4000000, 0x20000
COUNT = 0x230
OUT = Path(__file__).resolve().parents[2] / "tests" / "monsters" / "left_behind_cases.inc"
BASES = (68, 543)                       # whose word is kept
CLASSES = (0x137, 0x138)                # whose part takes the record's word
# (address, bytes, what): one change of game.exe's own code each.
MUTATIONS = ((0x542115, b"\x83\xf9\x45", "BaseId 0x44 -> 0x45"), (0x54211A, b"\x8d\x51\xbe", "0x44's word 3 -> 2"),
             (0x542127, b"\xba\x02", "0x21f's word 1 -> 2"), (0x542017, b"\xc1\xe9\x1b", "no experience's bit saved"),
             (0x541F30, b"\x83\xf9\x45", "BaseId 0x44 -> 0x45 restored"), (0x541F4A, b"\xba\x03", "0x21f's word 1 -> 3 restored"),
             (0x541FB1, b"\x90" * 10, "no experience not restored"), (0x541FC6, b"\x90" * 10, "no drop not restored by the mark"),
             (0x54216C, b"\x90\x90", "every class's part saved"))


def signed(word):
    """A dword as the signed number it holds."""
    return (word ^ 0x80000000) - 0x80000000


class Rig:
    def __init__(self):
        self.e = e = emu.Emu()
        self.block, self.rows = e.alloc(0xC00), e.alloc(COUNT * ROW_SIZE)
        e.w32(TABLES, self.block)
        e.w32(self.block + ROWS, self.rows)
        e.w32(self.block + ROW_COUNT, COUNT)

    def unit(self, row, words, flags):
        e = self.e
        unit, data, control = e.alloc(0x100), e.alloc(0x60), e.alloc(0x40)
        view = e.view("unit", unit)
        view.type, view["class"], view.data, view.flags = 1, row, data, flags
        e.view("monster_data", data).ai_control = control
        held = e.view("ai_control", control)
        held.scratch_one, held.scratch_two, held.scratch_three = words
        return unit, control

    def run(self, case):
        row, base, *words, no_exp, no_drop = case
        e, kept = self.e, self.e.brk
        for at in range(COUNT):
            e.mu.mem_write(self.rows + at * ROW_SIZE + 2, struct.pack("<h", base if at == row else at))
        flags = no_exp * NO_EXP | no_drop * NO_DROP
        unit, _ = self.unit(row, words, flags)
        record = e.alloc(0x60)
        e.w32(record + 0x10, flags)                 # as FUN_005421a0 copies them (0x54249e)
        e.call(SAVE, regs={"eax": unit, "edi": record, "ebx": e.alloc(0x100)}, require_return=True)
        made, control = self.unit(row, (0, 0, 0), 0)
        e.call(RESTORE, e.alloc(0x100), regs={"esi": made, "ebx": record}, require_return=True)
        marked = e.view("unit", made).flags
        e.mu.reg_write(emu.unicorn.x86_const.UC_X86_REG_ESI, made)
        e.mu.reg_write(emu.unicorn.x86_const.UC_X86_REG_EBX, record)
        e.mu.emu_start(FLAGS_BACK, FLAGS_DONE)
        after = e.view("unit", made).flags
        held = e.view("ai_control", control)
        out = [signed(word) for word in (held.scratch_one, held.scratch_two, held.scratch_three)] + [int(after & NO_EXP > 0), int(after & NO_DROP > 0)]
        e.brk = kept
        return out, marked


def cases():
    rng = random.Random(541)
    out = [(row, base, 11, 22, 33, no_exp, no_drop) for row in (0, 67, 68, 69, 0x136, 0x137, 0x138, 0x139, 0x21E, 0x21F, COUNT - 1)
           for base in sorted({row, 67, 68, 69, 0x21E, 0x21F, 0x137}) for no_exp in (0, 1) for no_drop in (0, 1)]
    out += [(rng.randrange(COUNT), rng.choice((*BASES, 5, 0x138)), *(rng.choice((0, 1, -1, 0x7FFFFFFF, -0x80000000, rng.randrange(1000))) for _ in range(3)),
             rng.randrange(2), rng.randrange(2)) for _ in range(200)]
    return [case for case in out if case[0] not in (0x10B, 0xF3)]


def lines(rig):
    return [f"    {{ {', '.join(map(str, (*case, *rig.run(case)[0])))} }}," for case in cases()]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("what", nargs="?", choices=("check", "cases"), default="check")
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    found = lines(Rig())
    text = "\n".join(["// Generated by tools/emu/left_behind.py (game.exe 1.14d's FUN_00541fe0 and FUN_00541e20); don't edit, run it with `cases`.", *found, ""])
    if args.what == "cases":
        OUT.write_text(text, encoding="utf-8", newline="\n")
        print(f"{OUT}: {len(found)} cases")
        return
    if OUT.read_text(encoding="utf-8") != text:
        sys.exit(f"{OUT.name} isn't what game.exe says now")
    print(f"{len(found)} cases, as {OUT.name} has them")
    if args.mutation_check:
        missed = 0
        for address, code, what in MUTATIONS:
            rig = Rig()
            rig.e.mu.mem_write(address, code)
            # The mark's own answers too: FUN_005424f0 sets no drop again whatever the mark said.
            plain = Rig()
            if all(rig.run(case) == plain.run(case) for case in cases()):
                missed += 1
                print(f"  not seen: {what}")
        print(f"mutations: {len(MUTATIONS) - missed} of {len(MUTATIONS)} seen")
        if missed:
            sys.exit(1)
    print("ok")


if __name__ == "__main__":
    main()
