# SPDX-License-Identifier: GPL-3.0-or-later
"""The AI toggle (FUN_005b0e00) in stock game.exe 1.14d on a monster whose MonAI row has an other think, and that other
think's next pass: which think it ends on, its special AI and its AI words.

    export D2_MPQ_DIR=/path/to/data                                     # its bin/game.exe and the MPQs
    uv run python other_think_toggle.py gen 20000 1 > cases.txt         # `row name s0 other w1 w2 w3 s4 c skill1 st1 st2 st3`
    uv run python other_think_toggle.py game < cases.txt > game.txt     # each case and `| special think w1 w2 w3 c fulls acts`
    ../../build/tests/test_other_think_toggle --other-think-toggle < cases.txt > d2d.txt
    uv run python other_think_toggle.py compare game.txt d2d.txt        # `N cases, M differ`; exit 1 on a difference
    uv run python other_think_toggle.py inc 160 7 > ../../tests/other_think_toggle_cases.inc

A case is one monster: its MonAI row (0x73ca18 + 16 x row, below 0x94; `name` its MonAI.txt name, which d2d's AI is
keyed by), its AI control's special (+0) `s0` and think (+4: `other` 1 its MonAI row's other think, +0xc; 0 the think of
s0's row, FUN_005b15d0), its words (+0x14..+0x1c), whether it is in mode 11 (S4, unit +0x10), whether state 0xc is on
it (`c`, FUN_00639df0), whether its MonStats row has a Skill1 (+0x170), then up to three steps: a toggle to special N
(0..17, not 4: FUN_005b0e00(ctrl, N), as the curse puts, Howl, Cloak, the end callback and the other callers do), -1 its
next think when that is its other think (the other think runs; otherwise nothing), 99 none.
Each line ends with the AI control after the steps: its special, its think (`row`: its special's row's, `other`: its
MonAI row's other think), the words, state 0xc, how many full toggles freed its command list (FUN_0058ede0), and each
other think's act (`standN` FUN_005de080, `waitN` FUN_005de0f0, `eventN` FUN_005de130, `modeN` FUN_005ddf90, `dive`
FUN_005dead0 then FUN_005f2eb0; `-` not on its other think; `.` no such step; `x` only toggles).
Real: FUN_005b0e00, FUN_005b15d0 (the exe's tables 0x73d358 / 0x73ca18) and the other thinks (FUN_005f1750 SandMaggot,
FUN_005f4fd0 BatDemon, FUN_005e8480 Diablo, FUN_005f81d0 FrogDemon, FUN_005e5280 Hireable, FUN_005f9950 FetishShaman,
FUN_005fcf30 BaalCrab). Hooked (inputs and side effects): FUN_00639df0 (state 0x36 off, state 0xc the case's),
FUN_00639db0 (state 0xc off), FUN_00623470 (passes: the monster walks with SwitchAI, as the puts' FUN_0056e2f0 required),
FUN_0058ede0 (counted), FUN_00451f80 / FUN_00451fe0 (its MonStats rows), every row's init (+4, recorded, no writes),
the act helpers above (recorded), FUN_0058efa0 (the SandMaggot's command 14, its +0x18 0), FUN_00553540 (a unit),
FUN_0058eef0 (no kept point).
d2d's side: rules::ai_toggle and rules::other_think with its effects as game::think applies them (a toggle keeping the
third word when the effect says so, state 0xc off).
"""
# gaps-runs: 005b0e00 005b15d0 005f1750 005f4fd0 005e8480 005f81d0 005e5280 005f9950 005fcf30
import random
import sys

import emu

USAGE = "usage: other_think_toggle.py gen N SEED | game < CASES | compare GAME D2D | inc N SEED"
GLOBAL, SPECIALS, MONAI, ROWS = 0x744304, 0x73D358, 0x73CA18, 0x94
SPECIALS_USED = tuple(s for s in range(18) if s != 4)   # special 4's row has the Hireable's other think: no d2d caller
OTHER, NONE = -1, 99


def names(e):
    """MonAI.txt's AI names by row (the MonStats AI column's index, MonStats +0x1e)."""
    text = e.mpq_file("data\\global\\excel\\MonAI.txt").decode("latin-1").splitlines()
    out = [line.split("\t")[0] for line in text[1:]]
    return [name if name else "-" for name in out]


def other_rows(e):
    return [row for row in range(ROWS) if e.r32(MONAI + 16 * row + 0xC)]


def special_pick(rng):
    return rng.choice((0, 0, 0, 10, 10, 11, 11, 12, 12, 0xD, 0xF, 0x10, rng.choice(SPECIALS_USED)))


def gen_case(rng, rows, others):
    """One case: `row name s0 other w1 w2 w3 s4 c skill1 st1 st2 st3`."""
    row = rng.choice(others) if rng.random() < 0.8 else rng.randrange(ROWS)
    has_other = row in others
    s0 = rng.choice((0, 0, 0, special_pick(rng)))
    other = int(has_other and rng.random() < 0.3)
    words = [rng.choice((0, 0, 1, 2, 3, 4, rng.randint(0, 100))) for _ in range(3)]
    steps = [rng.choice((OTHER, OTHER, special_pick(rng), NONE)) for _ in range(3)]
    if rng.random() < 0.6:
        steps[0] = special_pick(rng)
    return row, rows[row], s0, other, *words, int(rng.random() < 0.3), int(rng.random() < 0.4), int(rng.random() < 0.7), *steps


def gen(count, seed):
    rig = Rig()
    rng = random.Random(seed)
    for _ in range(count):
        print(*gen_case(rng, rig.names, rig.others))


class Rig:
    """game.exe with the toggle's and the other thinks' callees hooked once; one monster."""

    def __init__(self):
        self.e = e = emu.Emu()
        self.names, self.others = names(e), other_rows(e)
        self.game, self.unit, self.data, self.ctrl, self.monstats, self.txt, self.target, self.cmd, self.params = (
            e.alloc(0x400) for _ in range(9))
        table = e.alloc(0x1000)
        e.w32(GLOBAL, table)
        e.w32(table + 0xA80, 1000)               # MonStats rows (FUN_005b0e00 0x5b0e62)
        e.w32(self.unit, 1)                      # a monster, class 0
        e.w32(self.unit + 0xC, 9)
        e.w32(self.unit + 0x14, self.data)
        e.w32(self.data, self.monstats)
        e.w32(self.data + 0x28, self.ctrl)
        e.w32(self.target, 0)
        e.w32(self.params, self.ctrl)
        e.w32(self.params + 8, self.target)
        e.w32(self.params + 0x1C, self.txt)
        self.inits = {e.r32(base + 16 * k + 4) for base, count in ((SPECIALS, 18), (MONAI, ROWS)) for k in range(count)} - {0}
        hooks = [(0x639DF0, self.state_on, 2), (0x639DB0, self.state_set, 3), (0x623470, lambda e: 1, 0),
                 (0x58EDE0, self.commands, 0), (0x451F80, lambda e: self.monstats, 0), (0x451FE0, lambda e: self.monstats, 0),
                 (0x5DE080, self.act("stand"), 1), (0x5DE0F0, self.act("wait"), 1), (0x5DE130, self.act("event"), 1),
                 (0x5DDF90, self.act("mode"), 2), (0x5DEAD0, self.act("skill"), 5), (0x5F2EB0, self.act("takeoff"), 0),
                 (0x58EFA0, lambda e: self.cmd, 2), (0x553540, lambda e: self.target, 4), (0x58EEF0, lambda e: 0, 1),
                 (0x58EF40, self.act("kept"), 1)]
        hooks += [(init, self.init, 1) for init in sorted(self.inits)]
        for addr, fn, nstack in hooks:
            e.hook(addr, fn, nstack)

    def reg(self, name):
        return self.e.mu.reg_read(getattr(emu, "UC_X86_REG_" + name))

    def state_on(self, e):
        """FUN_00639df0(unit, state): 0x36 (uninterruptable) never; 0xc the case's."""
        assert e.arg(0) == self.unit and e.arg(1) in (0x36, 0xC), hex(e.arg(1))
        return self.c if e.arg(1) == 0xC else 0

    def state_set(self, e):
        """FUN_00639db0(unit, state, on): only state 0xc off."""
        assert (e.arg(0), e.arg(1), e.arg(2)) == (self.unit, 0xC, 0)
        self.c = 0
        return 0

    def commands(self, e):
        """FUN_0058ede0(ECX game, EDX unit): its AI command list freed (a full toggle)."""
        assert self.reg("EDX") == self.unit
        self.fulls += 1
        return 0

    def init(self, e):
        """A row's init (+4; ECX game, EDX unit, the params): recorded, it writes nothing here."""
        assert self.reg("EDX") == self.unit and self.e.r32(e.arg(0)) == self.ctrl
        self.inited += 1
        return 0

    def act(self, name):
        def hook(e):
            assert self.reg("EDX") == self.unit
            first = {"stand": 0, "wait": 0, "event": 0, "mode": 0}.get(name)
            self.acts.append(name + (str(e.arg(first)) if first is not None else ""))
            return 0
        return hook

    def think_of(self, special):
        """The think FUN_005b0e00 sets for a special's row (0x5b0cd0 when its +8 is 0)."""
        base = MONAI + 16 * self.row if special == 0 else SPECIALS + 16 * special
        return self.e.r32(base + 8) or 0x5B0CD0

    def run(self, case):
        """The steps on one case: (special, think, w1, w2, w3, c, fulls, acts)."""
        e = self.e
        row, _, s0, other, *rest = case
        words, (s4, c, skill1), steps = rest[:3], rest[3:6], rest[6:]
        self.row, self.c, self.fulls, self.inited = row, c, 0, 0
        e.mu.mem_write(self.monstats + 0x1E, row.to_bytes(2, "little"))
        other_think = e.r32(MONAI + 16 * row + 0xC)
        e.w32(self.ctrl, s0)
        e.w32(self.ctrl + 4, other_think if other else self.think_of(s0))
        for k, word in enumerate(words):
            e.w32(self.ctrl + 0x14 + 4 * k, word)
        e.w32(self.unit + 0x10, 11 if s4 else 1)
        e.mu.mem_write(self.txt + 0x170, (0 if skill1 else 0xFFFF).to_bytes(2, "little"))
        e.w32(self.cmd + 0x18, 0)
        acts = []
        for step in steps:
            if step == NONE:
                acts.append(".")
            elif step == OTHER:
                if not other_think or e.r32(self.ctrl + 4) != other_think:
                    acts.append("-")
                    continue
                self.acts = []
                e.call(other_think, self.params, ecx=self.game, edx=self.unit, limit=200000)
                label = "dive" if self.acts[:2] == ["skill", "takeoff"] else "+".join(self.acts)
                acts.append(label)
            else:
                e.call(0x5B0E00, self.ctrl, step, ecx=self.game, edx=self.unit, limit=200000)
        special, think = e.r32(self.ctrl), e.r32(self.ctrl + 4)
        kind = "other" if other_think and think == other_think else "row" if think == self.think_of(special) else hex(think)
        return (special, kind, *(e.s32(self.ctrl + 0x14 + 4 * k) for k in range(3)), self.c, self.fulls, ",".join(acts) or "x")


def parse(line, rows=None):
    """A case line's fields, or None when malformed."""
    fields = line.split()
    if len(fields) != 13:
        return None
    try:
        v = [int(x) for x in fields[:1] + fields[2:]]
    except ValueError:
        return None
    row, s0, other, w1, w2, w3, s4, c, skill1, *steps = v
    if not 0 <= row < ROWS or s0 not in SPECIALS_USED or other not in (0, 1) or not all(0 <= w <= 1000 for w in (w1, w2, w3)):
        return None
    if not all(flag in (0, 1) for flag in (s4, c, skill1)) or not all(st in SPECIALS_USED or st in (OTHER, NONE) for st in steps):
        return None
    if rows is not None and (fields[1] != rows[row] or (other and row not in rows.others)):
        return None
    return (row, fields[1], *v[1:])


class Names(list):
    others = ()


def game():
    """Each case of stdin with what game.exe leaves."""
    rig = Rig()
    rows = Names(rig.names)
    rows.others = rig.others
    for line in sys.stdin:
        if not line.strip():
            continue
        case = parse(line, rows)
        if case is None:
            sys.exit(f"bad case: {line.strip()}")
        print(line.strip(), "|", *rig.run(case))


def inc(count, seed):
    """tests/other_think_toggle_cases.inc: each case with game.exe's answer, as the test's initializers."""
    print("// Stock game.exe 1.14d, the AI toggle FUN_005b0e00 and the other thinks; generated by tools/emu/other_think_toggle.py inc.\n"
          "// the MonAI name, s0, other, the words, s4, state 0xc, Skill1, the steps (-1 the other think, 99 none),"
          " then the special, on the other think, the words, state 0xc, full toggles, the acts")
    rig, rng = Rig(), random.Random(seed)
    for _ in range(count):
        case = gen_case(rng, rig.names, rig.others)
        special, think, *words, c, fulls, acts = rig.run(case)
        print(f"    {{ {{ \"{case[1]}\", {', '.join(map(str, case[2:4]))}, {{ {', '.join(map(str, case[4:7]))} }},"
              f" {', '.join(map(str, case[7:10]))}, {{ {', '.join(map(str, case[10:]))} }} }},"
              f" {{ {special}, {int(think == 'other')}, {{ {', '.join(map(str, words))} }}, {c}, {fulls}, \"{acts}\" }} }},")


def compare(game_path, d2d_path):
    """Line-for-line: `N cases, M differ`; exit 1 on a difference or a bad input."""
    def read(path):
        records = []
        for number, line in enumerate(open(path), 1):
            if not line.strip():
                continue
            case, sep, after = line.strip().partition(" | ")
            if not sep or parse(case) is None or len(after.split()) != 8:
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
