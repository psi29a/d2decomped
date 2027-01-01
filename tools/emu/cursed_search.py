# SPDX-License-Identifier: GPL-3.0-or-later
# gaps-runs: 005b1650 005b15d0 005de890 005de9d0
"""The AI driver's target search (FUN_005b1650) in stock game.exe 1.14d for a monster on a special AI: which search runs,
what a miss does and whether the think runs after it.

    export D2_MPQ_DIR=/path/to/data                                     # its bin/game.exe and the MPQs
    uv run python cursed_search.py gen 20000 1 > cases.txt              # `row name special other found nearest hit walk door`
    uv run python cursed_search.py game < cases.txt > game.txt          # each case and `| searched thinks target act`
    ../../build/tests/test_cursed_search --cursed-search < cases.txt > d2d.txt
    uv run python cursed_search.py compare game.txt d2d.txt             # `N cases, M differ`; exit 1 on a difference
    uv run python cursed_search.py inc 400 7 > ../../tests/cursed_search_cases.inc

A case is one monster: its MonAI row (MonStats +0x1e, below 0x94; `name` its MonAI.txt name, which d2d's AI is keyed by),
its AI control's special (ctrl[0]: 10 Dim Vision / Cloak, 11 Terror / Howl, 12 Taunt, any other special 1..17, or 0 on a
MonAI row of search type 1, 4 or 5), whether it is on its MonAI row's other think (`other`, ctrl[1]: game.exe's search
doesn't read it, d2d's does), then what the search meets: a target found or not (FUN_005dd7f0's answer), the nearest
player's distance it leaves (+0x14), whether it was hit (FUN_005dd2b0), has a WL mode (FUN_0046c140(class, 2)) and stands
on collision bit 0x40 (FUN_0064d910 under its own pattern).
Each line ends with: whether FUN_005dd7f0 ran, whether the think runs after the search (FUN_005b1650 returned 0), whether
the params' target (+8) is set, and the miss's act (`standN` FUN_005de080, `wander5` FUN_005de200, `drop+think20`
FUN_00540e60(2, 0) then FUN_005417d0 20 frames on; `-` none).
Real: FUN_005b1650 (its jump table 0x5b1720), FUN_005b15d0 (the exe's tables 0x73d358 / 0x73ca18), FUN_005de890 and
FUN_005de9d0. Hooked (inputs and acts): FUN_00623470 (passes: a SwitchAI walker, which every toggle to 10..12 required,
FUN_0056e2f0 -> FUN_005dd480), FUN_005dd7f0, FUN_005dd2b0, FUN_0046c140, FUN_00649180 / FUN_00648900 / FUN_006488c0 /
FUN_00620bb0 (the unit's pattern, spot and room: placeholders), FUN_0064d910, and the acts above.
d2d's side: game::search_type (the search `think` runs for the AI control) and rules::search_missed.
"""
import random
import sys

import emu

USAGE = "usage: cursed_search.py gen N SEED | game < CASES | compare GAME D2D | inc N SEED"
GLOBAL, SPECIALS, MONAI, ROWS, FRAME = 0x744304, 0x73D358, 0x73CA18, 0x94, 1000
OWN_TYPES = (1, 4, 5)   # special 0 on these rows only: d2d's own-row search for types 0 and 2 is not this claim


def names(e):
    """MonAI.txt's AI names by row (the MonStats AI column's index, MonStats +0x1e)."""
    text = e.mpq_file("data\\global\\excel\\MonAI.txt").decode("latin-1").splitlines()
    return [line.split("\t")[0] or "-" for line in text[1:]]


def own_rows(e):
    return [row for row in range(ROWS) if e.r32(MONAI + 16 * row) in OWN_TYPES]


def gen_case(rng, rows, owns, others):
    """One case: `row name special other found nearest hit walk door`."""
    pick = rng.random()
    if pick < 0.35:
        row = rng.choice(others)                  # the rows with an other think (SandMaggot and FrogDemon among them)
    else:
        row = rng.randrange(ROWS)
    special = rng.choice((10, 10, 11, 11, 12, 12, rng.randint(1, 17)))
    if rng.random() < 0.15 and row in owns:
        special = 0
    other = int(row in others and rng.random() < 0.3)
    found = int(rng.random() < 0.4)
    nearest = rng.choice((0x7FFFFFFF, rng.randint(0, 60), rng.randint(20, 40)))
    return row, rows[row], special, other, found, nearest, *(int(rng.random() < p) for p in (0.4, 0.85, 0.3))


def gen(count, seed):
    rig = Rig()
    rng = random.Random(seed)
    for _ in range(count):
        print(*gen_case(rng, rig.names, rig.owns, rig.others))


class Rig:
    """game.exe with the search's callees hooked once; one monster."""

    def __init__(self):
        self.e = e = emu.Emu()
        self.names, self.owns = names(e), own_rows(e)
        self.others = [row for row in range(ROWS) if e.r32(MONAI + 16 * row + 0xC)]
        self.game, self.unit, self.data, self.ctrl, self.monstats, self.params, self.target, self.path = (
            e.alloc(0x400) for _ in range(8))
        table = e.alloc(0x1000)
        e.w32(GLOBAL, table)
        e.w32(table + 0xA80, 1000)               # MonStats rows
        e.w32(self.game + 0xA8, FRAME)
        e.w32(self.unit, 1)                      # a monster, class 0
        e.w32(self.unit + 0x14, self.data)
        e.w32(self.unit + 0x2C, self.path)
        e.w32(self.data, self.monstats)
        e.w32(self.data + 0x28, self.ctrl)
        hooks = [(0x623470, lambda e: 1, 0), (0x5DD7F0, self.search, 3), (0x5DD2B0, self.hit, 0), (0x46C140, self.walk, 0),
                 (0x649180, lambda e: 0x1234, 1), (0x648900, lambda e: 100, 1), (0x6488C0, lambda e: 200, 1),
                 (0x620BB0, lambda e: self.path, 1), (0x64D910, self.door, 5), (0x5DE200, self.act("wander"), 1),
                 (0x5DE080, self.act("stand"), 1), (0x540E60, self.drop, 2), (0x5417D0, self.think_at, 4)]
        for addr, fn, nstack in hooks:
            e.hook(addr, fn, nstack)

    def reg(self, name):
        return self.e.mu.reg_read(getattr(emu, "UC_X86_REG_" + name))

    def search(self, e):
        """FUN_005dd7f0(ECX game, EDX unit; ctrl, &distance, &in melee): the case's answer."""
        assert (self.reg("ECX"), self.reg("EDX"), e.arg(0)) == (self.game, self.unit, self.ctrl)
        self.searched = 1
        e.w32(e.arg(1), self.case_nearest)
        e.w32(e.arg(2), 0)
        return self.target if self.case_found else 0

    def hit(self, e):
        assert self.reg("ECX") == self.unit
        return self.case_hit

    def walk(self, e):
        assert self.reg("EDX") == 2
        return self.case_walk

    def door(self, e):
        assert e.arg(0) == self.path and e.arg(4) == 0x40
        return self.case_door

    def act(self, name):
        def hook(e):
            assert (self.reg("ECX"), self.reg("EDX")) == (self.game, self.unit)
            self.acts.append(f"{name}{e.arg(0)}")
            return 0
        return hook

    def drop(self, e):
        assert (self.reg("ECX"), self.reg("EDX"), e.arg(0), e.arg(1)) == (self.game, self.unit, 2, 0)
        self.acts.append("drop")
        return 0

    def think_at(self, e):
        assert (self.reg("ECX"), self.reg("EDX"), e.arg(0), e.arg(2), e.arg(3)) == (self.game, self.unit, 2, 0, 0)
        self.acts.append(f"think{e.arg(1) - FRAME}")
        return 0

    def run(self, case):
        """FUN_005b1650 on one case: (searched, thinks, target, act)."""
        e = self.e
        row, _, special, _other, found, nearest, hit, walk, door = case
        self.case_found, self.case_nearest, self.case_hit, self.case_walk, self.case_door = found, nearest, hit, walk, door
        self.searched, self.acts = 0, []
        e.mu.mem_write(self.monstats + 0x1E, row.to_bytes(2, "little"))
        e.w32(self.ctrl, special)
        for k in range(9):
            e.w32(self.params + 4 * k, 0)        # the driver's zeroed block (0x5b1746..0x5b1768)
        e.w32(self.params, self.ctrl)
        skip = e.call(0x5B1650, self.params, ecx=self.game, edx=self.unit, limit=200000)
        return self.searched, int(skip == 0), int(e.r32(self.params + 8) != 0), "+".join(self.acts) or "-"


def parse(line, rows=None):
    """A case line's fields, or None when malformed."""
    fields = line.split()
    if len(fields) != 9:
        return None
    try:
        v = [int(x) for x in fields[:1] + fields[2:]]
    except ValueError:
        return None
    row, special, other, found, nearest, hit, walk, door = v
    if not 0 <= row < ROWS or not 0 <= special <= 17 or not 0 <= nearest <= 0x7FFFFFFF:
        return None
    if not all(flag in (0, 1) for flag in (other, found, hit, walk, door)):
        return None
    if rows is not None and (fields[1] != rows[row] or (special == 0 and row not in rows.owns) or (other and row not in rows.others)):
        return None
    return (row, fields[1], *v[1:])


class Names(list):
    owns = others = ()


def game():
    """Each case of stdin with what game.exe does."""
    rig = Rig()
    rows = Names(rig.names)
    rows.owns, rows.others = rig.owns, rig.others
    for line in sys.stdin:
        if not line.strip():
            continue
        case = parse(line, rows)
        if case is None:
            sys.exit(f"bad case: {line.strip()}")
        print(line.strip(), "|", *rig.run(case))


def inc(count, seed):
    """tests/cursed_search_cases.inc: each case with game.exe's answer, as the test's initializers."""
    print("// Stock game.exe 1.14d, the AI driver's search FUN_005b1650 on a special AI; generated by tools/emu/cursed_search.py inc.\n"
          "// the MonAI name, special, other, found, nearest, hit, walk, door, then searched, thinks, target, the act")
    rig, rng = Rig(), random.Random(seed)
    for _ in range(count):
        case = gen_case(rng, rig.names, rig.owns, rig.others)
        searched, thinks, target, act = rig.run(case)
        print(f"    {{ {{ \"{case[1]}\", {', '.join(map(str, case[2:]))} }}, {{ {searched}, {thinks}, {target}, \"{act}\" }} }},")


def compare(game_path, d2d_path):
    """Line-for-line: `N cases, M differ`; exit 1 on a difference or a bad input."""
    def read(path):
        records = []
        for number, line in enumerate(open(path), 1):
            if not line.strip():
                continue
            case, sep, after = line.strip().partition(" | ")
            if not sep or parse(case) is None or len(after.split()) != 4:
                sys.exit(f"bad record, {path}:{number}: {line.strip()}")
            records.append(line.strip())
        return records
    ours, theirs = read(game_path), read(d2d_path)
    if not ours or len(ours) != len(theirs):
        sys.exit(f"bad input: {len(ours)} game lines, {len(theirs)} d2d lines")
    differ = [(a, b) for a, b in zip(ours, theirs) if a != b]
    for a, b in differ[:10]:
        print(f"game {a}\nd2d  {b}")
    print(f"{len(ours)} cases, {len(differ)} differ")
    sys.exit(1 if differ else 0)


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] in ("gen", "inc"):
        (gen if sys.argv[1] == "gen" else inc)(int(sys.argv[2]), int(sys.argv[3]))
    elif len(sys.argv) == 2 and sys.argv[1] == "game":
        game()
    elif len(sys.argv) == 4 and sys.argv[1] == "compare":
        compare(sys.argv[2], sys.argv[3])
    else:
        sys.exit(USAGE)
