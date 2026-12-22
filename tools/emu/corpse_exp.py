# SPDX-License-Identifier: GPL-3.0-or-later
# gaps-runs: FUN_0057fb70 FUN_0057eab0
"""Taking one's corpse gives its experience back as an award (FUN_0057fb70 -> FUN_0057eab0 -> FUN_0057e510) as the oracle.

    set -o pipefail   # a failed step stops the chain: no compare of partial outputs
    uv run python corpse_exp.py gen 100000 1 > cases.txt &&       # `exp corpse`
    uv run python corpse_exp.py game < cases.txt > game.txt &&     # each case and `| exp lastexp levelup`
    ../../build/tests/test_corpse_exp --corpse-exp < cases.txt | grep ' | ' > d2d.txt &&
    uv run python corpse_exp.py compare game.txt d2d.txt           # `N cases, M differ`; exit 1 on a difference or a bad input
    inc=../../tests/corpse_exp_cases.inc     # the tracked file replaced only on success
    uv run python corpse_exp.py inc 2000 1 > "$inc.tmp" && mv "$inc.tmp" "$inc" || rm -f "$inc.tmp"

A case: the taker's experience (stat 13, 0 .. CAP) and the corpse's (its stat 13, what the death left on it: 0 ..
2^32 - 1 - CAP, so the sum never wraps past 32 bits; a death leaves at most 75 % of a tenth of one level's span). The taker is a Sorceress (class 1) whose level (stat 12) is the one its experience reaches in TABLE, a made-up
Experience table (no game data): row 0 MaxLvl 99, row L + 1 (FUN_00611800's level L, the experience that ends level L)
L * L * L * 3700 up to L = 97, the cap 3520485254 from L = 98 (MaxLvl - 1) on, every class alike, at the dword pointer
0x96c8a8. Level L is experience TABLE[L] .. TABLE[L + 1] - 1.
FUN_0057fb70 (ECX the game, EDX the taker, the stack the corpse) runs for real from its start: the corpse's state 7
(FUN_00639df0, hooked: on) and FUN_0057faf0 (hooked: passes); its owner (FUN_0063d450, hooked) is the taker's id, so
at 0x57fbb6 its stat 13 (FUN_00625480, hooked) when nonzero is set to 0 (FUN_00627260, hooked, recorded) and handed
to FUN_0057eab0 (real) -> FUN_0057e510 (real) with the taker's base level (FUN_006253b0, hooked: stat 12 and 13):
stat 29 (lastexp) takes the gain and stat 13 the sum, capped at row MaxLvl - 1 (the Experience readers FUN_00611830,
FUN_00611800, FUN_00611860 real), and a level other than the one before runs the level-up FUN_00570880 and event
0xc FUN_005c0c30 (both hooked, recorded). The items' pass FUN_00562f30 (hooked: 0, items left) and the unit event
FUN_00553380 (hooked) end it. A line prints the taker's stat 13 and 29 after (LASTEXP when not set) and 1 when the
level-up ran, else 0.
d2d's side: World::take_corpse_items on a Corpse with that exp and no items (tests/game/test_corpse_exp.cpp).
"""
import random
import re
import sys

USAGE = "usage: corpse_exp.py gen N SEED | game < CASES | compare GAME D2D | inc N SEED"
FIELDS, OUT = 2, 3
CAP, MAX_LEVEL, CLASS = 3520485254, 99, 1
EXP, CORPSE = (0, CAP), (0, 0xFFFFFFFF - CAP)   # exp + corpse stays in 32 bits: no wrap (Limits)
LASTEXP = 12345                                # the taker's stat 29 before: left as it is when nothing is set
TAKE, STATE, PERMIT, OWNER, STAT, BASE_STAT, SET_STAT = 0x57FB70, 0x639DF0, 0x57FAF0, 0x63D450, 0x625480, 0x6253B0, 0x627260
LEVEL_UP, EVENT, ITEMS, UNIT_EVENT, EXPERIENCE = 0x570880, 0x5C0C30, 0x562F30, 0x553380, 0x96C8A8
TAKER_ID = 7


def table():
    """Experience rows 0 .. 101 for one class: row 0 MaxLvl, row L + 1 level L's experience."""
    rows = [MAX_LEVEL]
    for level in range(101):
        rows.append(level ** 3 * 3700 if level < MAX_LEVEL - 1 else CAP)
    return rows


TABLE = table()


def level_of(exp):
    """The level `exp` reaches (FUN_00611860's walk: from level 0, one for each row at or under it, at most MaxLvl)."""
    level = 0
    while level < MAX_LEVEL and exp >= TABLE[level + 1]:
        level += 1
    return level


def integer(field):
    """A decimal field as test_corpse_exp's `>>` reads it: an optional sign and digits (no `_`, no spaces)."""
    if not re.fullmatch(r"[+-]?[0-9]+", field):
        return False
    try:
        int(field)
    except ValueError:
        return False
    return True


class Rig:
    def __init__(self):
        import emu
        from unicorn.x86_const import UC_X86_REG_EIP
        self.emu, self.eip = emu, UC_X86_REG_EIP
        e = self.e = emu.Emu()
        self.game, self.taker, self.corpse, self.inventory = (e.alloc(0x100) for _ in range(4))
        rows = e.alloc(8 * 4 * len(TABLE))
        e.mu.mem_write(rows, b"".join(v.to_bytes(4, "little") for v in TABLE for _ in range(8)))
        e.w32(EXPERIENCE, rows)
        e.w32(self.taker, 0)                     # a player, class 1, id TAKER_ID
        e.w32(self.taker + 4, CLASS)
        e.w32(self.taker + 0xC, TAKER_ID)
        e.w32(self.corpse, 0)                    # the corpse is a player unit (mode 0x11), its inventory at +0x60
        e.w32(self.corpse + 0x60, self.inventory)
        self.exp = self.level = self.corpse_exp = 0
        self.sets, self.calls = [], []
        hooks = ((STATE, self.state, 2), (PERMIT, self.permit, 1), (OWNER, self.owner, 1), (STAT, self.stat, 3),
                 (BASE_STAT, self.base_stat, 3), (SET_STAT, self.set_stat, 4), (LEVEL_UP, self.level_up, 0),
                 (EVENT, self.event, 3), (ITEMS, self.items, 1), (UNIT_EVENT, self.unit_event, 1))
        for addr, fn, nstack in hooks:
            e.hook(addr, fn, nstack)

    def state(self, e):
        if (e.arg(0), e.arg(1)) != (self.corpse, 7):
            raise AssertionError(f"FUN_00639df0({e.arg(0):#x}, {e.arg(1)}) is not the corpse's state 7")
        return 1

    def permit(self, e):
        return 1

    def owner(self, e):
        if e.arg(0) != self.inventory:
            raise AssertionError(f"FUN_0063d450({e.arg(0):#x}) is not the corpse's inventory")
        return TAKER_ID

    def stat(self, e):
        if (e.arg(0), e.arg(1), e.arg(2)) != (self.corpse, 0xD, 0):
            raise AssertionError(f"FUN_00625480({e.arg(0):#x}, {e.arg(1):#x}, {e.arg(2)}) is not the corpse's stat 13")
        return self.corpse_exp

    def base_stat(self, e):
        unit, index = e.arg(0), e.arg(1)
        if unit == self.taker and index == 0xC and e.arg(2) == 0:
            return self.level
        if unit == self.taker and index == 0xD and e.arg(2) == 0:
            return self.exp
        raise AssertionError(f"FUN_006253b0({unit:#x}, {index:#x}, {e.arg(2)})")

    def set_stat(self, e):
        self.sets.append((e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
        return 0

    def level_up(self, e):
        self.calls.append("u")
        return 0

    def event(self, e):
        self.calls.append("e")
        return 0

    def items(self, e):
        if e.arg(0) != self.corpse:
            raise AssertionError("FUN_00562f30 not handed the corpse")
        self.calls.append("i")
        return 0

    def unit_event(self, e):
        self.calls.append("n")
        return 0

    def run(self, exp, corpse_exp):
        self.exp, self.level, self.corpse_exp = exp, level_of(exp), corpse_exp
        self.sets, self.calls = [], []
        self.e.call(TAKE, self.corpse, ecx=self.game, edx=self.taker, limit=500000)
        if self.e.mu.reg_read(self.eip) != self.emu.RET_MAGIC:   # a cut-off run must not pass for a result
            raise AssertionError(f"{TAKE:#x} did not return within its instruction limit")
        out = {0xD: exp, 0x1D: LASTEXP}
        expect = [(self.corpse, 0xD, 0, 0), (self.taker, 0x1D), (self.taker, 0xD)] if corpse_exp else []
        if [s[:len(x)] for s, x in zip(self.sets, expect, strict=False)] != expect or len(self.sets) != len(expect):
            raise AssertionError(f"stats set {self.sets}")
        for _unit, index, value, _ in self.sets[1:]:
            out[index] = value - (1 << 32) if index == 0x1D and value & 0x80000000 else value
        level_up = self.calls[:2] == ["u", "e"]
        if self.calls not in (["i", "n"], ["u", "e", "i", "n"]):
            raise AssertionError(f"calls {self.calls}")
        return out[0xD], out[0x1D], int(level_up)


def gen(count, seed):
    rng = random.Random(seed)
    for exp in (0, 1, 3699, 3700, TABLE[50] - 1, TABLE[98] - 1, TABLE[98], CAP):   # the edges: a level's ends, the cap
        for corpse in (0, 1, 1000, TABLE[51] - TABLE[50], CORPSE[1]):
            print(exp, corpse)
    for _ in range(count):
        level = rng.randint(1, 98)
        low, high = TABLE[level], TABLE[level + 1]
        exp = rng.choice((rng.randint(low, high - 1), max(high - 1 - rng.randint(0, (high - low) // 10), low), rng.randint(*EXP)))
        span = high - low
        corpse = rng.choice((0, 0, rng.randint(0, span * 75 // 1000), rng.randint(0, span), rng.randint(*CORPSE)))
        print(exp, corpse)


def parse(line):
    field = line.split()
    if len(field) != FIELDS or not all(integer(f) for f in field):
        sys.exit(f"bad case: {line.strip()!r}")
    exp, corpse = (int(f) for f in field)
    if not EXP[0] <= exp <= EXP[1] or not CORPSE[0] <= corpse <= CORPSE[1]:
        sys.exit(f"case out of range: {line.strip()!r}")
    return exp, corpse


def cases(lines):
    rig = Rig()
    for line in lines:
        if not line.strip():
            continue
        exp, corpse = parse(line)
        yield exp, corpse, rig.run(exp, corpse)


def rows(path):
    out = []
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            if line.count("|") != 1:
                sys.exit(f"malformed line in {path}: {line.strip()!r}")
            case, result = line.split("|")
            case, result = case.split(), result.split()
            if len(case) != FIELDS or len(result) != OUT or not all(integer(f) for f in case + result):
                sys.exit(f"malformed line in {path}: {line.strip()!r}")
            parse(" ".join(case))
            out.append((case, result))
    return out


def compare(game_path, d2d_path):
    game_rows, d2d_rows = rows(game_path), rows(d2d_path)
    if not game_rows or len(game_rows) != len(d2d_rows):
        sys.exit(f"empty or unequal: {len(game_rows)} game, {len(d2d_rows)} d2d (an empty file is not a pass)")
    differ = 0
    for (g_case, g_out), (d_case, d_out) in zip(game_rows, d2d_rows, strict=True):
        if g_case != d_case:
            sys.exit(f"cases out of step: game {' '.join(g_case)}, d2d {' '.join(d_case)}")
        if g_out != d_out:
            differ += 1
            if differ <= 20:
                print(f"DIFF {' '.join(g_case)}: game {' '.join(g_out)}, d2d {' '.join(d_out)}")
    print(f"{len(game_rows)} cases, {differ} differ")
    sys.exit(1 if differ else 0)


def inc(count, seed):
    rng = random.Random(f"corpse exp inc {seed}")
    lines = [f"{exp} {corpse}" for exp in (0, 3699, TABLE[50] - 1, TABLE[98] - 1, CAP) for corpse in (0, 1, TABLE[51] - TABLE[50], CORPSE[1])]
    while len(lines) < count:
        level = rng.randint(1, 97)
        low, high = TABLE[level], TABLE[level + 1]
        exp = rng.choice((rng.randint(low, high - 1), max(high - 1 - rng.randint(0, (high - low) // 10), low)))
        lines.append(f"{exp} {rng.choice((0, rng.randint(0, (high - low) * 75 // 1000), rng.randint(0, high - low)))}")
    print("// Stock game.exe 1.14d: a corpse's experience back to its owner (FUN_0057fb70 0x57fbb6 -> FUN_0057eab0 -> FUN_0057e510),")
    print(f"// on tools/emu/corpse_exp.py's made-up Experience table; generated by tools/emu/corpse_exp.py inc {count} {seed}.")
    print(f"// exp corpse | exp' lastexp' (stat 29, {LASTEXP} when not set) levelup")
    print("struct CorpseExpCase { unsigned exp; int corpse; unsigned after; int last; int level_up; };")
    print("constexpr CorpseExpCase kCorpseExpCases[] = {")
    for exp, corpse, (after, last, level_up) in cases(lines):
        print(f"    {{ {exp}u, {corpse}, {after}u, {last}, {level_up} }},")
    print("};")


def main():
    a = sys.argv[1:]
    if not a or (a[0], len(a)) not in {("gen", 3), ("game", 1), ("compare", 3), ("inc", 3)}:
        sys.exit(USAGE)
    if a[0] in ("gen", "inc") and not all(integer(f) for f in a[1:]):
        sys.exit(USAGE)
    if a[0] == "gen":
        gen(int(a[1]), int(a[2]))
    elif a[0] == "game":
        for exp, corpse, out in cases(sys.stdin):
            print(exp, corpse, "|", *out)
    elif a[0] == "inc":
        inc(int(a[1]), int(a[2]))
    else:
        compare(a[1], a[2])


if __name__ == "__main__":
    main()
