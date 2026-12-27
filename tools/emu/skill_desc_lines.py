# SPDX-License-Identifier: GPL-3.0-or-later
"""The SkillDesc line formats (FUN_004edea0 and SkillDesc.cpp under it) on
made-up rows.

    uv run python skill_desc_lines.py --exe /path/to/Game.exe [--inc] [--mutation-check] > ../../tests/game/test_skill_desc_lines_cases.inc

FUN_004edea0 runs for real with FUN_004ec090, 004ec140, 004ec220, 004ec280,
004ec2e0, 004ec510, 004ec540, 004ec620, 004ec6f0, 004ec740, 004ec7e0,
004ec900, 004ecc80, 004eccf0, 004ecf50, 004ed150 and 004ed3f0 and the number
formatters they call. The records, strings and leaf values are made up: hooks
stand in for the SkillDesc row, the calcs, the string table, the skill's
damage / length / attack rating, the summon's and the missile's numbers, and
check the arguments game.exe passes them. tests/game/test_skill_desc_lines.cpp
gives d2d's desc_line the same rows. Formats 53..56 write their own box
(FUN_004ed3f0), compared through the queue's text.
"""
# gaps-runs: FUN_004edea0 FUN_004ec090 FUN_004ec140 FUN_004ec220 FUN_004ec280 FUN_004ec2e0 FUN_004ec510 FUN_004ec540
# gaps-runs: FUN_004ec620 FUN_004ec6f0 FUN_004ec740 FUN_004ec7e0 FUN_004ec900 FUN_004ecc80 FUN_004eccf0 FUN_004ecf50 FUN_004ed150 FUN_004ed3f0
import argparse
import random
import struct
import sys

from unicorn import UC_HOOK_CODE
from unicorn.x86_const import UC_X86_REG_ECX

import emu

SEED = 0x5511
PER_FORMAT = 24
SKILL, SUMMON, GOLEM, MISSILE, SUB = 40, 5, 0x124, 9, 11   # ids: the skill, its summon, firegolem, its missiles
NONE_TEXT = 0x1506
TEXT_A, TEXT_B, MANA_TEXT = 0x1801, 0x1802, 0x1803
# Every format d2d's desc_line has a case for; 44..46, 64, 65, 69, 74, 75 are
# unused by 1.14d's SkillDesc and d2d writes nothing for them.
FORMATS = tuple(f for f in (*range(1, 44), *range(47, 64), 66, 67, 68, 70, 71, 72, 73))
FIELDS = (
    "func level calc_a calc_b texts difficulty etype hitshift emin emax elen tohit mindam maxdam mana lvlmana "
    "manashift minmana summon hp_lo hp_hi a1_lo a1_hi aura_stat aura_value missile m_etype m_emin m_emax "
    "m_range m_levrange m_param1 divisor mastery"
).split()
STRINGS = {NONE_TEXT: "", 0xf9a: "\xffc", 0xf9b: " ", 0xf9d: ": ", 0xf9e: "\n", 0xfa0: "/", 0xfa1: "%"}


def text_for(func, which):
    """The made-up string of a line's text a / b: with the format letter the line prints it through."""
    if which == "a" and func in (40,):
        return "A%s:"
    if which == "a" and func in (51, 66):
        return "A<%d>"
    if which == "b" and func == 71:
        return "B<%d>"
    return "A." if which == "a" else "B."


def make_case(rng, func, number):
    """One made-up row of `func`; the first two say nothing and an equal pair."""
    pick = lambda *values: rng.choice(values)
    calc = lambda: pick(0, 0, 1, -1, 7, 24, 25, 26, 50, 75, -30, -95, 256, 300, 1000, 6401, rng.randrange(-200, 5000))
    case = dict(
        func=func, level=pick(1, 2, 20, 25), calc_a=calc(), calc_b=calc(), texts=pick(3, 3, 3, 1, 2, 0),
        difficulty=pick(0, 1, 2), etype=pick(0, 1, 2, 3, 4, 5), hitshift=pick(0, 4, 8), emin=pick(0, 1, 3, 40, 700),
        emax=pick(0, 1, 9, 40, 900), elen=pick(0, 1, 2, 25, 26, 60, 250), tohit=pick(0, 1, -5, 120),
        mindam=pick(0, 1, 5, 300), maxdam=pick(0, 1, 5, 450), mana=pick(0, 1, 2, 5, 40), lvlmana=pick(0, 0, 1, 2, -1),
        manashift=pick(4, 6, 7, 8), minmana=pick(0, 0, 1, 3), summon=pick(1, 1, 1, 0), hp_lo=pick(0, 1, 20, 500),
        hp_hi=pick(0, 3, 27, 900), a1_lo=pick(0, 1, 4, 80), a1_hi=pick(0, 2, 9, 130), aura_stat=pick(25, 111, 7),
        aura_value=pick(0, 10, 200, -50, -200), missile=pick(1, 1, 1, 0), m_etype=pick(1, 2, 3, 4, 5),
        m_emin=pick(0, 1, 2, 60), m_emax=pick(0, 1, 3, 90), m_range=pick(0, 1, 25, 77), m_levrange=pick(0, 1, 5),
        m_param1=pick(0, 1, 2, 3, 40), divisor=pick(0, 1, 2, 4), mastery=pick(0, 0, 15, 133),
    )
    case["m_emax"] = max(case["m_emin"], case["m_emax"])    # a missile row's max is never under its min
    # Format 40's %s is a skill's name in every 1.14d row. An empty one ends FUN_005269d0's
    # text there, which d2d's d2_format doesn't do.
    if func == 40:
        case["texts"] |= 2
    # A colour (formats 18, 25, 40, 46) is one digit in every 1.14d row.
    if func in (18, 25, 40):
        case["calc_a"] = pick(-1, 0, 1, 2, 4, 8)
    if number == 0:                                     # one line of each with nothing to say
        case.update(calc_a=0, calc_b=0, emin=0, emax=0, elen=0, tohit=0, mindam=0, maxdam=0, mana=0, lvlmana=0,
                    m_emin=0, m_emax=0, hp_lo=0, hp_hi=0, a1_lo=0, a1_hi=0)
    if number == 1:                                     # and one with an equal pair
        case.update(calc_b=case["calc_a"], emax=case["emin"], maxdam=case["mindam"], m_emax=case["m_emin"],
                    a1_hi=case["a1_lo"])
    if func in (18, 25, 40) and not case["texts"] & 1:    # a coloured block with no text: no 1.14d row
        case["texts"] |= 1
    return case


class Oracle:
    """FUN_004edea0 over made-up records, with hooks for what it reads."""
    def __init__(self, exe):
        """Lay out the records and tables and hook the leaves."""
        self.game = game = emu.Emu(exe)
        self.skill_row = game.alloc(0x240)
        self.desc_row = game.alloc(0x120)
        self.tables = game.alloc(0x1000)
        self.monsters = game.alloc(0x1a8 * 0x130)
        self.missiles = {MISSILE: game.alloc(0x1a4), SUB: game.alloc(0x1a4)}
        self.difficulty_row = game.alloc(0x40)
        self.unit = game.alloc(0x100)
        self.buffer = game.alloc(0x2000)
        self.wides = {}
        self.queued = []
        game.w32(0x744304, self.tables)
        game.w32(0x7a04f4, 1)                       # an expansion game (FUN_0044dcc0)
        game.w32(self.tables + 0xa78, self.monsters)
        game.w32(self.tables + 0xa80, 0x130)
        hooks = {
            0x4a89d0: (self.desc, 0), 0x646d00: (self.calc, 4), 0x646ca0: (self.aura_calc, 4), 0x524a30: (self.string, 0),
            0x644d50: (self.elem(False), 4), 0x644e40: (self.elem(True), 4), 0x647bc0: (self.phys(False), 4),
            0x647d00: (self.phys(True), 4), 0x6449f0: (self.to_hit, 3), 0x644f20: (self.length, 4),
            0x6538a0: (self.ranges, 6), 0x46ace0: (self.missile_row, 0), 0x64b100: (self.missile_damage(False), 4),
            0x64b1d0: (self.missile_damage(True), 4), 0x64b0c0: (self.missile_etype, 1), 0x625480: (self.stat, 3),
            0x463dd0: (lambda e: self.unit, 0), 0x611d30: (self.difficulty_record, 1),
        }
        for address, (function, nstack) in hooks.items():
            game.hook(address, function, nstack)
        game.mu.hook_add(UC_HOOK_CODE, self.queue, begin=0x502280, end=0x502280)
        game.stub(0, {0x502280: 3})

    def expect(self, what, got, want):
        """Stop when a hooked call was given something else than this case's."""
        if got != want:
            sys.exit(f"{what}: game.exe passed {got}, expected {want}; case {self.case}")

    def queue(self, mu, address, size, data):
        """Keep the text of a box given to FUN_00502280."""
        self.queued.append(self.wide(mu.reg_read(UC_X86_REG_ECX)))

    def wide(self, address):
        """The wide string at `address`."""
        out = []
        while (unit := self.game.r16(address + 2 * len(out))):
            out.append(chr(unit))
        return "".join(out)

    def text(self, string):
        """The made-up string of an id."""
        if string == TEXT_A:
            return text_for(self.case["func"], "a")
        if string == TEXT_B:
            return text_for(self.case["func"], "b")
        if string == MANA_TEXT:
            return "M."
        if string == 0x1058:
            return "Q%d"
        return STRINGS.get(string, "{%x}" % string)

    def string(self, e):
        """FUN_00524a30: the string of the id in ECX."""
        content = self.text(e.mu.reg_read(UC_X86_REG_ECX) & 0xffff)
        if content not in self.wides:
            self.wides[content] = e.put(content.encode("utf-16-le") + b"\0\0")
        return self.wides[content]

    def desc(self, e):
        """FUN_004a89d0: the made-up SkillDesc row."""
        self.expect("FUN_004a89d0 skill", e.mu.reg_read(UC_X86_REG_ECX), SKILL)
        return self.desc_row

    def calc(self, e):
        """FUN_00646d00: calc a or b."""
        self.expect("FUN_00646d00 unit, skill, level", (e.arg(0), e.arg(2), e.arg(3)), (self.unit, SKILL, self.case["level"]))
        return self.case[("calc_a", "calc_b")[e.arg(1) - 1]] & 0xffffffff

    def aura_calc(self, e):
        """FUN_00646ca0: the summon's stat calc."""
        self.expect("FUN_00646ca0 unit, calc, skill, level", tuple(e.arg(i) for i in range(4)), (self.unit, 7, SKILL, self.case["level"]))
        return self.case["aura_value"] & 0xffffffff

    def leaf(self, e, name):
        """Check a damage leaf's unit, skill and level."""
        self.expect(f"{name} unit, skill, level", (e.arg(0), e.arg(1), e.arg(2)), (self.unit, SKILL, self.case["level"]))

    def elem(self, high):
        """FUN_00644d50 / FUN_00644e40: the case's emin or emax in 256ths."""
        def value(e):
            self.leaf(e, "FUN_00644e40" if high else "FUN_00644d50")
            self.expect("elemental mastery flag", e.arg(3), 1)
            return self.case["emax" if high else "emin"] << self.case["hitshift"]
        return value

    def phys(self, high):
        """FUN_00647bc0 / FUN_00647d00: the case's mindam or maxdam in 256ths."""
        def value(e):
            self.leaf(e, "FUN_00647d00" if high else "FUN_00647bc0")
            self.expect("weapon share flag", e.arg(3), int(self.case["func"] == 49))
            return self.case["maxdam" if high else "mindam"] << self.case["hitshift"]
        return value

    def to_hit(self, e):
        """FUN_006449f0: the case's attack rating %."""
        self.leaf(e, "FUN_006449f0")
        return self.case["tohit"] & 0xffffffff

    def length(self, e):
        """FUN_00644f20: the case's length in frames."""
        self.leaf(e, "FUN_00644f20")
        return self.case["elen"]

    def ranges(self, e):
        """FUN_006538a0: the summon's life and A1 damage."""
        golem = self.case["func"] == 41
        self.expect("FUN_006538a0 monster, level", (e.arg(0), e.arg(3)), (GOLEM if golem else SUMMON, 10 + self.case["difficulty"]))
        self.expect("FUN_006538a0 difficulty", e.arg(2), self.case["difficulty"])
        out = e.arg(5)
        e.w32(out, self.case["hp_lo"])
        e.w32(out + 4, self.case["hp_hi"])
        e.w32(out + 0x14, self.case["a1_lo"])
        e.w32(out + 0x18, self.case["a1_hi"])
        return 1

    def missile_row(self, e):
        """FUN_0046ace0: a made-up Missiles.txt row, 0 for another id."""
        missile = e.mu.reg_read(UC_X86_REG_ECX)
        return self.missiles.get(missile, 0)

    def missile_damage(self, high):
        """FUN_0064b100 / FUN_0064b1d0: the missile's min or max in 256ths."""
        def value(e):
            missile = MISSILE if self.case["missile"] else 0xffffffff     # no descmissile1: -1, worth nothing
            self.expect("missile damage owner, unit, missile, level", (e.arg(0), e.arg(1), e.arg(2), e.arg(3)),
                        (0, self.unit, missile, self.case["level"]))
            return self.case["m_emax" if high else "m_emin"] << 8 if self.case["missile"] else 0
        return value

    def missile_etype(self, e):
        """FUN_0064b0c0: the missile's EType."""
        self.expect("FUN_0064b0c0 missile", e.arg(0), MISSILE if self.case["missile"] else 0xffffffff)
        return self.case["m_etype"] if self.case["missile"] else 0

    def stat(self, e):
        """FUN_00625480: the skill's mastery."""
        self.expect("FUN_00625480 unit, layer", (e.arg(0), e.arg(2)), (self.unit, 0))
        element = {0x149: 1, 0x14a: 2}.get(e.arg(1))
        self.expect("mastery stat of the skill's element", element, self.case["etype"])
        return self.case["mastery"]

    def difficulty_record(self, e):
        """FUN_00611d30: the DifficultyLevels row with its AiCurseDivisor."""
        self.expect("FUN_00611d30 difficulty", e.arg(0), self.case["difficulty"])
        e.w32(self.difficulty_row + 0x1c, self.case["divisor"])
        return self.difficulty_row

    def run(self, case):
        """Write the case's records and run FUN_004edea0: (written, the line, the corner box)."""
        self.case = case
        game, func = self.game, case["func"]
        write = lambda address, fmt, *values: game.mu.mem_write(address, struct.pack(fmt, *values))
        game.mu.mem_write(self.skill_row, bytes(0x240))
        game.mu.mem_write(self.desc_row, bytes(0x120))
        game.w32(0x7a060c, case["difficulty"])
        write(self.skill_row + 0x1dc, "<B", case["etype"])
        write(self.skill_row + 0x186, "<hhhh", case["minmana"], case["manashift"], case["mana"], case["lvlmana"])
        write(self.skill_row + 0xbc, "<h", SUMMON if case["summon"] else -1)
        write(self.skill_row + 0x98, "<h", case["aura_stat"])          # passivestat1 and its calc
        game.w32(self.skill_row + 0xa4, 7)
        write(self.desc_row + 0x42, "<B", func)
        write(self.desc_row + 0x54, "<H", TEXT_A if case["texts"] & 1 else NONE_TEXT)
        write(self.desc_row + 0x76, "<H", TEXT_B if case["texts"] & 2 else NONE_TEXT)
        write(self.desc_row + 0x10, "<H", MANA_TEXT)
        write(self.desc_row + 0x3c, "<hhh", MISSILE if case["missile"] else -1, -1, -1)
        game.w32(self.desc_row + 0x98, 1)
        game.w32(self.desc_row + 0xdc, 2)
        for monster in (SUMMON, GOLEM):
            write(self.monsters + monster * 0x1a8 + 0xaa, "<hhh", 10, 11, 12)
        for missile, row in self.missiles.items():
            game.mu.mem_write(row, bytes(0x1a4))
            write(row + 0x96, "<hh", case["m_range"] + (3 if missile == SUB else 0), case["m_levrange"])
            game.w32(row + 0x38, case["m_param1"])
            write(row + 0x18, "<h", SUB)
        game.mu.mem_write(self.buffer, bytes(0x2000))
        self.queued.clear()
        wrote = game.call(0x4edea0, self.skill_row, SKILL, case["level"], 0, 0, 0, ecx=self.unit, edx=self.buffer, limit=200_000)
        if game.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
            sys.exit(f"the call did not return: {case}")
        return wrote, self.wide(self.buffer), "".join(self.queued)


def c_string(text):
    """`text` as a C string literal of UTF-8 bytes."""
    out = ""
    for byte in text.encode("utf-8"):
        out += chr(byte) if 32 <= byte < 127 and byte not in (34, 92) else "\\%03o" % byte
    return f'"{out}"'


def all_cases():
    """PER_FORMAT cases of each format, from a stream of its own."""
    cases = []
    for func in FORMATS:                                # a stream per format: adding one shifts no other
        rng = random.Random(SEED * 100 + func)
        cases += [make_case(rng, func, number) for number in range(PER_FORMAT)]
    return cases


def main():
    """Run every case; report, mutate, or emit the C++ rows."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe")
    parser.add_argument("--inc", action="store_true", help="emit the C++ cases")
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    oracle = Oracle(args.exe)
    cases = all_cases()
    answers = [oracle.run(case) for case in cases]
    if args.mutation_check:
        for name, field, change in (("calc a off by one", "calc_a", 1), ("calc b off by one", "calc_b", 1),
                                    ("level off by one", "level", 1), ("damage off by one", "emin", 1)):
            caught = 0
            for case, answer in zip(cases, answers):
                mutant = dict(case, **{field: case[field] + change})
                if case["func"] in (18, 25, 40) and field == "calc_a":
                    mutant[field] = (case[field] + change) % 9
                caught += oracle.run(mutant) != answer
            if not caught:
                sys.exit(f"mutation survived: {name}")
            print(f"mutation caught: {name} ({caught} lines differ)", file=sys.stderr)
    silent = sum(not wrote for wrote, _, _ in answers)
    print(f"{len(cases)} lines of {len(FORMATS)} formats ran; {silent} not counted as written", file=sys.stderr)
    if args.inc:
        print("// game.exe 1.14d's answers on made-up rows: tools/emu/skill_desc_lines.py --inc.")
        print("// { " + ", ".join(FIELDS) + ", wrote, line, corner box }")
        for case, (wrote, text, corner) in zip(cases, answers):
            values = ", ".join(str(case[name]) for name in FIELDS)
            print(f"{{ {{ {values} }}, {wrote}, {c_string(text)}, {c_string(corner)} }},")


if __name__ == "__main__":
    main()
